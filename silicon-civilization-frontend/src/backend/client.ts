import { parseSnapshot, record } from './dto.ts';
import type { BackendSnapshot, EventPage, IntegrationStatus, MockPayload, MockResult, Observation, RunSettings } from './dto.ts';
import { creationPayload } from './dto.ts';

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) { super(message); this.name = 'ApiError'; this.status = status; }
}
export class TransportError extends Error {
  constructor(cause: unknown) { super(`网络请求失败：${String(cause)}`); this.name = 'TransportError'; }
}
async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try { response = await fetch(path, { ...init, headers: { 'Content-Type': 'application/json', ...init?.headers }, cache: 'no-store' }); }
  catch (cause) { throw new TransportError(cause); }
  if (!response.ok) {
    const text = await response.text();
    let detail = text;
    try { const data = JSON.parse(text); detail = data.message ?? data.detail ?? data.code ?? text; if (typeof detail !== 'string') detail = JSON.stringify(detail); } catch { /* preserve HTTP text */ }
    throw new ApiError(response.status, `HTTP ${response.status}: ${detail}`);
  }
  return await response.json() as T;
}
const part = encodeURIComponent;
export const currentSnapshot = async () => parseSnapshot(await request<unknown>('/api/runs/current'));
export const createRun = async (settings: RunSettings) => parseSnapshot(await request<unknown>('/api/runs', { method: 'POST', body: JSON.stringify(creationPayload(settings)) }));
export interface ControlRequest { command_id: string; expected_version: number; action: 'start' | 'pause' | 'resume' | 'set_speed' | 'finish'; speed?: number }
export async function controlRun(run: string, body: ControlRequest): Promise<BackendSnapshot> {
  const ack = await request<unknown>(`/api/runs/${part(run)}/control`, { method: 'POST', body: JSON.stringify(body) });
  if (!record(ack) || ack.type !== 'control_ack') throw new Error('控制接口未返回 control_ack；没有伪造本地状态');
  return parseSnapshot(ack.snapshot);
}
export const eventPage = (run: string, after = 0) => request<EventPage>(`/api/runs/${part(run)}/events?after=${after}&limit=600`);
export const observation = (run: string, agent: string, signal?: AbortSignal) => request<Observation>(`/api/runs/${part(run)}/agents/${part(agent)}/observation`, { signal });
export const integrationStatus = (signal?: AbortSignal) => request<IntegrationStatus>('/api/agent-integration/status', { signal });
export const mockStep = (run_id: string, agent_id: string, request_id: string, payload: MockPayload) => request<MockResult>('/api/agent-integration/steps', { method: 'POST', body: JSON.stringify({ run_id, agent_id, request_id, payload, ttl_ticks: 200 }) });
export const requestId = () => `ui_${crypto.randomUUID().replaceAll('-', '_')}`;
export const exportUrl = (run: string) => `/api/runs/${part(run)}/export`;
export function socketUrl() { return `${location.protocol === 'https:' ? 'wss:' : 'ws:'}//${location.host}/ws/runs/current?events=true`; }
export async function downloadRun(run: string) {
  const response = await fetch(exportUrl(run), { cache: 'no-store' });
  if (!response.ok) throw new ApiError(response.status, `HTTP ${response.status}: 导出失败`);
  const blob = await response.blob(); const url = URL.createObjectURL(blob);
  const link = document.createElement('a'); link.href = url; link.download = `silicon-backend-${run}.json`; link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}
