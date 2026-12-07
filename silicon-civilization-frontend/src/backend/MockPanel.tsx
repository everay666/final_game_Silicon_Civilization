import { useEffect, useRef, useState } from 'react';
import { ApiError, integrationStatus, mockStep, observation, requestId } from './client';
import { eligibleReason, mockPayload, parseSnapshot, record, sameMockScope } from './dto';
import type { BackendSnapshot, IntegrationStatus, MockResult, Observation } from './dto';

export function MockPanel({ snapshot, selected, onSnapshot }: { snapshot: BackendSnapshot; selected: string | null; onSnapshot: (snapshot: BackendSnapshot) => void }) {
  const [status, setStatus] = useState<IntegrationStatus | null>(null);
  const [statusError, setStatusError] = useState('');
  const [observed, setObserved] = useState<Observation | null>(null);
  const [observeError, setObserveError] = useState('');
  const [refresh, setRefresh] = useState(0);
  const [action, setAction] = useState(''); const [target, setTarget] = useState('');
  const [application, setApplication] = useState(''); const [proposal, setProposal] = useState(''); const [vote, setVote] = useState('');
  const [pending, setPending] = useState(false); const pendingRef = useRef(false);
  const [result, setResult] = useState<MockResult | null>(null); const [stepError, setStepError] = useState(''); const [lastId, setLastId] = useState('');
  const mounted = useRef(true);
  const scopeRef = useRef({ run: snapshot.run_id, selected });
  // Live scope guard also protects callers that do not key/remount this panel.
  scopeRef.current = { run: snapshot.run_id, selected };
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; }; }, []);
  useEffect(() => {
    let stopped = false; let timer: number | undefined;
    const controller = new AbortController();
    async function poll() {
      try { const next = await integrationStatus(controller.signal); if (!stopped) { setStatus(next); setStatusError(''); } }
      catch (cause) {
        if (stopped) return;
        setStatus(null); setStatusError(cause instanceof ApiError && cause.status === 404 ? 'Agent 集成路由未安装（HTTP 404）：真实后端观察仍可用，手动 Mock 不可执行。' : `Agent 状态不可用：${String(cause)}`);
      }
      if (!stopped) timer = window.setTimeout(() => { void poll(); }, 2000);
    }
    void poll();
    return () => { stopped = true; controller.abort(); if (timer !== undefined) window.clearTimeout(timer); };
  }, [snapshot.run_id, refresh]);
  useEffect(() => {
    setObserved(null); setObserveError(''); setAction(''); setTarget(''); setApplication(''); setProposal(''); setVote(''); setResult(null); setStepError(''); setLastId('');
    if (selected === null) return;
    const controller = new AbortController(); let stopped = false;
    void observation(snapshot.run_id, selected, controller.signal).then(next => {
      if (stopped) return;
      if (next.run_id !== snapshot.run_id || next.self?.id !== selected) throw new Error('观察身份 / run_id 不匹配');
      setObserved(next);
    }).catch(cause => { if (!stopped) setObserveError(`合法局部观察读取失败：${String(cause)}`); });
    return () => { stopped = true; controller.abort(); };
  }, [snapshot.run_id, selected, refresh]);
  const localReason = eligibleReason(snapshot);
  const reason = localReason ?? (statusError || (!status ? '正在读取 Agent 集成状态' : !status.installed ? 'Agent 集成未安装' : status.run_id !== snapshot.run_id ? 'Agent 状态属于旧局，等待刷新' : !status.eligible ? (status.reason ?? 'Agent 门控未满足') : null));
  const applications = observed?.governance?.applications ?? [];
  const currentProposal = observed?.governance?.alliance?.proposal;
  const proposalId = record(currentProposal) && typeof currentProposal.id === 'string' ? currentProposal.id : null;
  let valid = false;
  try { mockPayload(action, target, application, proposal, vote); valid = true; } catch { /* explicitly incomplete form */ }
  const allowed = status?.allowed_actions.includes(action) === true;
  async function submit() {
    if (pendingRef.current || reason || !selected || !observed || !valid || !allowed) return;
    const scope = scopeRef.current;
    const stillCurrent = () => mounted.current && sameMockScope(scopeRef.current, scope);
    const payload = mockPayload(action, target, application, proposal, vote);
    const id = requestId(); setLastId(id); setPending(true); pendingRef.current = true; setStepError(''); setResult(null);
    try {
      // ONLY the explicit user payload is sent. Never POST the viewer snapshot or observation.
      const next = await mockStep(snapshot.run_id, selected, id, payload);
      if (!stillCurrent()) return;
      if (next.run_id !== snapshot.run_id || next.agent_id !== selected || next.request_id !== id) throw new Error('Mock 结果身份不匹配；未应用到画面');
      setResult(next);
      if (record(next.result.snapshot)) {
        const returned = parseSnapshot(next.result.snapshot);
        if (returned.run_id === snapshot.run_id) onSnapshot(returned);
      }
    } catch (cause) {
      if (stillCurrent()) setStepError(`${String(cause)}；未自动重发，也未换 ID 重试。请刷新观察与状态后再明确操作。`);
    } finally { pendingRef.current = false; if (mounted.current) setPending(false); }
  }
  return <section className="backend-mock">
    <h3>手动 Mock 验收 <small>非 LLM / 非正式实验</small></h3>
    <p>仅显式点击执行一个 apply / accept / join / vote。不会创建提案、自动选择目标或推进联盟。</p>
    <div className="backend-status" role="status">{reason ?? '门控允许；仍由桥与后端核验动作合法性'}{statusError && statusError !== reason && <p>{statusError}</p>}</div>
    <button disabled={pending} onClick={() => setRefresh(n => n + 1)}>刷新所选居民局部观察与集成状态</button>
    {!selected && <p>请先在地图或居民列表中明确选择一个后端居民。</p>}
    {observeError && <p className="backend-error" role="alert">{observeError}</p>}
    {observed && <><p>合法观察：{observed.self.id} · tick {observed.tick_id ?? '未提供'}；目标仅来自该观察，非全景数据。</p>
      <fieldset disabled={Boolean(reason) || pending}>
        <label>动作<select value={action} onChange={e => { setAction(e.target.value); setTarget(''); setApplication(''); setProposal(''); setVote(''); }}><option value="">明确选择动作…</option>{['apply', 'accept', 'join', 'vote'].map(value => <option key={value} value={value} disabled={!status?.allowed_actions.includes(value)}>{value}</option>)}</select></label>
        {action === 'apply' && <label>观察内的目标 ID<select value={target} onChange={e => setTarget(e.target.value)}><option value="">选择真实目标（不预选）…</option>{observed.agents?.map(agent => <option key={agent.id} value={agent.id}>{agent.id}</option>)}</select></label>}
        {(action === 'accept' || action === 'join') && <label>观察内的申请 ID<select value={application} onChange={e => setApplication(e.target.value)}><option value="">选择真实申请…</option>{applications.filter(app => typeof app.id === 'string').map(app => <option key={String(app.id)} value={String(app.id)}>{String(app.id)} · {String(app.applicant_id)} → {String(app.target_id)} · approved={String(app.approved)}</option>)}</select></label>}
        {action === 'vote' && <><label>本联盟当前提案<select value={proposal} onChange={e => setProposal(e.target.value)}><option value="">选择真实提案…</option>{proposalId && <option value={proposalId}>{proposalId}</option>}</select></label><label>投票意见<select value={vote} onChange={e => setVote(e.target.value)}><option value="">明确选择意见…</option><option value="yes">yes</option><option value="no">no</option><option value="abstain">abstain</option></select></label></>}
        <button className="primary" disabled={!valid || !allowed || pending} onClick={() => { void submit(); }}>{pending ? '等待桥结果…' : '仅执行本次明确指定的步骤'}</button>
      </fieldset>
      <details><summary>查看原生局部观察（只读）</summary><pre>{JSON.stringify(observed, null, 2)}</pre></details>
    </>}
    {lastId && <p className="backend-request-id">request_id: {lastId}</p>}
    {stepError && <p className="backend-error" role="alert">{stepError}</p>}
    {result && <div className="backend-result" role="status"><b>桥原结果：{String(result.result.type ?? '未提供类型')}</b><p>control_ack 仅代表后端确认；no_action / rejected / failure / timeout 均以原始字段为准，不冒充执行成功。</p><pre>{JSON.stringify(result, null, 2)}</pre></div>}
    {status && <details><summary>集成状态与 recent_results（原始返回）</summary><pre>{JSON.stringify(status, null, 2)}</pre></details>}
  </section>;
}
