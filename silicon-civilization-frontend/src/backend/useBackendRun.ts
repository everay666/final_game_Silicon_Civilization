import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError, TransportError, controlRun, createRun, currentSnapshot, eventPage, requestId, socketUrl } from './client';
import type { ControlRequest } from './client';
import { acceptsCreateResponse, acceptsSnapshot, mergeEvents, parseSnapshot, record } from './dto';
import type { BackendEvent, BackendSnapshot, RunSettings } from './dto';

export function useBackendRun(initial: BackendSnapshot) {
  const [snapshot, setSnapshot] = useState(initial);
  const current = useRef<BackendSnapshot>(initial);
  const [events, setEvents] = useState<BackendEvent[]>([]);
  const [droppedEvents, setDroppedEvents] = useState<number | undefined>();
  const [connection, setConnection] = useState('正在连接');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const lock = useRef(false);
  const alive = useRef(true);
  const [retry, setRetry] = useState<{ run: string; body: ControlRequest } | null>(null);
  const accept = useCallback((next: BackendSnapshot, restartScope?: BackendSnapshot) => {
    const previous = current.current;
    // seq is transport order; control_version is ONLY for command concurrency.
    // A confirmed GET resample can also detect a restarted backend process.
    if (!acceptsSnapshot(previous, next, restartScope)) return;
    if (previous.run_id !== next.run_id) {
      setEvents([]); setDroppedEvents(undefined); setRetry(null);
    }
    current.current = next; setSnapshot(next);
  }, []);
  const loadEvents = useCallback(async (run: string) => {
    let cursor = 0;
    do {
      const page = await eventPage(run, cursor);
      if (!alive.current || current.current.run_id !== run || page.run_id !== run) return;
      setEvents(old => mergeEvents(old, page.events, run)); setDroppedEvents(page.dropped_events);
      if (page.next === null) return;
      if (page.next <= cursor) throw new Error('后端事件游标没有前进');
      cursor = page.next;
    } while (alive.current);
  }, []);
  const resample = useCallback(async () => {
    const before = current.current;
    const next = await currentSnapshot();
    if (!alive.current) return;
    // Do not let an in-flight GET restore an old run after a newer WS / command ack.
    accept(next, before); await loadEvents(current.current.run_id);
  }, [accept, loadEvents]);
  useEffect(() => {
    alive.current = true;
    let disposed = false; let socket: WebSocket | null = null; let timer: number | undefined; let attempt = 0;
    async function connect() {
      if (disposed) return;
      try { await resample(); } catch (cause) { if (!disposed) setError(`重采样失败：${String(cause)}`); }
      if (disposed) return;
      socket = new WebSocket(socketUrl());
      socket.onopen = () => { attempt = 0; setConnection('WebSocket 已连接 · 权威后端'); };
      socket.onmessage = event => {
        if (disposed) return;
        try {
          const message: unknown = JSON.parse(event.data);
          if (!record(message)) return;
          if (message.type === 'snapshot') accept(parseSnapshot(message.snapshot));
          if (message.type === 'events' && message.run_id === current.current.run_id && Array.isArray(message.events)) {
            const run = current.current.run_id;
            setEvents(old => mergeEvents(old, message.events as BackendEvent[], run));
            if (typeof message.dropped_events === 'number') setDroppedEvents(message.dropped_events);
          }
        } catch (cause) { setError(`实时消息错误：${String(cause)}（不会切回演示）`); }
      };
      socket.onerror = () => { if (!disposed) setConnection('连接异常；等待重连与重采样'); };
      socket.onclose = () => {
        if (disposed) return;
        setConnection('连接断开；画面为最后确认快照，控制仍以 HTTP 确认');
        timer = window.setTimeout(() => { void connect(); }, Math.min(1000 * 2 ** attempt++, 10000));
      };
    }
    void connect();
    return () => { disposed = true; alive.current = false; if (timer !== undefined) window.clearTimeout(timer); socket?.close(); };
  }, [accept, resample]);
  // Run changes from another viewer must clear and resample all local event history.
  useEffect(() => { void loadEvents(snapshot.run_id).catch(cause => { if (alive.current) setError(`事件读取失败：${String(cause)}`); }); }, [snapshot.run_id, loadEvents]);
  async function execute(run: string, body: ControlRequest) {
    if (lock.current) return;
    lock.current = true; setBusy(true); setError(''); setRetry(null);
    try {
      const next = await controlRun(run, body);
      if (alive.current && current.current.run_id === run && next.run_id === run) accept(next);
    } catch (cause) {
      if (!alive.current) return;
      setError(`${String(cause)}${cause instanceof ApiError && cause.status === 409 ? '；状态/版本冲突，已重读现场；请明确再次操作，不自动重发。' : ''}`);
      if (cause instanceof TransportError && current.current.run_id === run) setRetry({ run, body });
      try { await resample(); } catch { /* retain the original control error */ }
    } finally { lock.current = false; if (alive.current) setBusy(false); }
  }
  async function control(action: ControlRequest['action'], speed?: number) {
    const now = current.current;
    const body: ControlRequest = { command_id: requestId(), expected_version: now.control_version, action, ...(action === 'set_speed' ? { speed } : {}) };
    await execute(now.run_id, body);
  }
  async function newRun(settings: RunSettings) {
    if (lock.current) return;
    lock.current = true; setBusy(true); setError(''); setRetry(null);
    const requestedRunId = current.current.run_id;
    try { const next = await createRun(settings); if (alive.current && acceptsCreateResponse(current.current, requestedRunId, next)) accept(next); }
    catch (cause) { if (alive.current) setError(`新局创建失败：${String(cause)}；未自动重试。网络错误时请重读当前局确认是否已创建。`); }
    finally { lock.current = false; if (alive.current) setBusy(false); }
  }
  return { snapshot, events, droppedEvents, connection, error, busy, control, newRun, resample, accept,
    retry: retry?.run === snapshot.run_id ? () => execute(retry.run, retry.body) : null,
    reportError: (cause: unknown) => setError(String(cause)), clearError: () => setError('') };
}
