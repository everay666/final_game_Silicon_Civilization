import { parsePerAgentEffect, parseSnapshot, record } from './dto.ts';
import type { BackendSnapshot, EventPage, IntegrationStatus, JsonRecord, MockPayload, MockResult, ModelSettingsUpdate, Observation, PerAgentEffect, RunSettings } from './dto.ts';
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
export interface ModelSettings {
  profile: string; configured: boolean; enabled: boolean;
  driver: string | null; provider: string | null; model: string | null; base_url: string | null;
  has_key: boolean; ready: boolean; reasons: string[]; automatic: boolean; persisted?: boolean;
  // Gateway response format: 'text' (field not sent) or 'json_object'. Absent means text.
  response_format?: string;
}
export const modelSettings = () => request<ModelSettings>('/api/agent-integration/model-settings');
export const updateModelSettings = (body: ModelSettingsUpdate) =>
  request<ModelSettings>('/api/agent-integration/model-settings', { method: 'POST', body: JSON.stringify(body) });

// Per-agent automatic dispatcher observability (read-only, no credentials).
export interface AgentDecisionDetail {
  personality?: string; dispatches?: number; last_request_id?: string | null;
  last_sim_time?: number | null; last_channel?: string | null; last_source?: string | null;
  last_action?: string | null; last_payload?: JsonRecord | null; last_latency_wall_ms?: number | null;
  thinking?: boolean;
}
export interface AutomaticDetail {
  enabled: boolean; profile: string; mode: string; state: string; run_id: string | null;
  dispatched_steps: number; completed_steps: number; max_steps_per_run: number;
  poll_interval_seconds: number; max_wall_seconds_per_run: number;
  pending_request_id: string | null; last_request_id: string | null;
  last_source: string | null; last_reason: string | null; stop_reason: string | null;
  thinking_agent_id?: string | null; agent_detail?: Record<string, AgentDecisionDetail>;
  // Concurrency observability added with the 12-lane dispatcher; older payloads omit it.
  thinking_agent_ids?: string[]; lanes_busy?: number; max_lanes?: number; excluded_agents?: string[];
}
export interface ModelStatus {
  installed: boolean; automatic: boolean; model: boolean; mode: string; run_id: string;
  automatic_detail: AutomaticDetail; profiles: string[]; eligible: boolean; reason: string | null;
  status: string; request_cache: number; request_cache_limit: number;
  shared_budget: boolean; budget_attempts: number | null; runtime_error: string | null;
}
export interface ModelStageRecord extends JsonRecord {
  run_id: string; request_id: string; agent_id: string; stage: string;
  sim_time: number | null; wall_time: number; source?: string | null;
  topic_id?: string | null; expires_tick?: number | null; command_id?: string | null;
  reason_code?: string | null; model_accepted_at?: number | null; bridge_attempt?: number | null;
  proposal_id?: string | null;
}
export interface ModelRecordsExport { run_id: string; records: JsonRecord[]; stages: ModelStageRecord[]; native_usage: JsonRecord[] }
export const modelStatus = () => request<ModelStatus>('/api/agent-integration/model-status');
export const modelRecords = (runId: string) => request<ModelRecordsExport>(`/api/agent-integration/model-records?run_id=${part(runId)}`);
// Per-agent effect table. The deadline is owned by the caller's poll tick, so the
// request never piles up; errors reuse the shared ApiError / TransportError paths.
function deadline(ms: number): AbortSignal | undefined {
  return typeof AbortSignal !== 'undefined' && typeof AbortSignal.timeout === 'function' ? AbortSignal.timeout(ms) : undefined;
}
export const perAgentEffect = (runId?: string) => request<unknown>(
  `/api/agent-integration/model-per-agent${runId ? `?run_id=${part(runId)}` : ''}`, { signal: deadline(8000) });
export async function fetchPerAgentEffect(runId?: string): Promise<PerAgentEffect> {
  return parsePerAgentEffect(await perAgentEffect(runId));
}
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
