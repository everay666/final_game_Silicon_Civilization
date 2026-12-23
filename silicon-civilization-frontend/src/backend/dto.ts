// Backend wire contracts, deliberately independent of the standalone demo model.
export type JsonRecord = Record<string, unknown>;
export type Position = [number, number];
export type QuotaMode = 'none' | 'fixed' | 'threshold' | 'negotiated';
export type Personality = 'selfish' | 'generous' | 'fair' | 'punisher';
export const roleLabels: Record<Personality, string> = { selfish: '自私', generous: '慷慨', fair: '公平', punisher: '惩罚者' };
export const roleKeys: Personality[] = ['selfish', 'generous', 'fair', 'punisher'];
export interface Positioned extends JsonRecord { id: string; position?: Position }
export interface Resident extends Positioned {
  personality?: string; hp?: number; stamina?: number; alive?: boolean;
  food?: number; water?: number; action?: string; target_id?: string | null; alliance_id?: string | null;
}
export interface Resource extends Positioned { kind?: string; amount?: number; capacity?: number }
export interface Alliance extends JsonRecord { id: string; members?: string[]; quotas?: Record<string, number>; rules?: Record<string, unknown>; proposal?: JsonRecord | null }
export interface BackendSnapshot extends JsonRecord {
  schema_version: '0.2'; run_id: string; seq: number; control_version: number;
  scenario: string; status: string; agents: Resident[];
  resources?: Resource[]; animals?: Positioned[]; loot?: Positioned[]; obstacles?: JsonRecord[];
  governance?: { mode?: string; alliances?: Alliance[] };
  tick_id?: number; sim_time?: number; width?: number; height?: number; speed?: number;
  seed?: number; quota_mode?: QuotaMode; drought?: boolean; drought_enabled?: boolean; reference_groups?: boolean;
  deliberation?: Deliberation;
}
export interface BackendEvent extends JsonRecord { event_id?: string; run_id?: string; kind?: string; sim_time?: number }
export interface EventPage { run_id: string; events: BackendEvent[]; next: number | null; latest: number; dropped_events?: number }
export interface Observation extends JsonRecord {
  run_id: string; tick_id?: number; self: Resident; agents?: Positioned[];
  governance?: { applications?: JsonRecord[]; alliance?: Alliance | null; alliance_id?: string | null };
}
export interface IntegrationStatus extends JsonRecord {
  installed: boolean; mode: string; automatic: boolean; model: boolean; run_id: string;
  eligible: boolean; reason: string | null; allowed_actions: string[]; recent_results: JsonRecord[];
}
export type MockAction = 'apply' | 'accept' | 'join' | 'vote';
export type MockPayload = { action: 'apply'; target_id: string } | { action: 'accept' | 'join'; application_id: string } | { action: 'vote'; proposal_id: string; vote: 'yes' | 'no' | 'abstain' };
export interface MockResult extends JsonRecord { type: 'mock_step_result'; run_id: string; agent_id: string; request_id: string; result: JsonRecord }
export interface RunSettings { seed: number; mode: QuotaMode; drought: boolean; roles: Record<Personality, number> }
export const defaultRunSettings: RunSettings = { seed: 2026, mode: 'negotiated', drought: true, roles: { selfish: 3, generous: 3, fair: 3, punisher: 3 } };
export function creationPayload(settings: RunSettings) {
  if (!Number.isInteger(settings.seed) || settings.seed < 0 || settings.seed > 4294967295) throw new Error('种子必须为 0～4294967295 的整数');
  if (!['none', 'fixed', 'threshold', 'negotiated'].includes(settings.mode)) throw new Error('治理模式无效');
  const total = roleKeys.reduce((n, role) => n + settings.roles[role], 0);
  if (roleKeys.some(role => !Number.isInteger(settings.roles[role]) || settings.roles[role] < 0 || settings.roles[role] > 36) || total < 2 || total > 36) throw new Error('四类性格人数必须为非负整数且合计 2~36 人');
  return { scenario: 'full' as const, seed: settings.seed, quota_mode: settings.mode, drought: settings.drought, predator: false, personalities: roleKeys.flatMap(role => Array<Personality>(settings.roles[role]).fill(role)), reference_groups: false };
}
export function record(value: unknown): value is JsonRecord { return typeof value === 'object' && value !== null && !Array.isArray(value); }
export function number(value: unknown): value is number { return typeof value === 'number' && Number.isFinite(value); }
export function position(value: unknown): value is Position { return Array.isArray(value) && value.length === 2 && value.every(number); }
export function parseSnapshot(value: unknown): BackendSnapshot {
  if (!record(value) || value.schema_version !== '0.2' || typeof value.run_id !== 'string' || !value.run_id || !Number.isSafeInteger(value.seq) || !Number.isSafeInteger(value.control_version) || typeof value.scenario !== 'string' || typeof value.status !== 'string' || !Array.isArray(value.agents)) throw new Error('后端快照不符合 schema 0.2 / seq / control_version 契约');
  if (!value.agents.every(a => record(a) && typeof a.id === 'string' && (!('position' in a) || position(a.position)))) throw new Error('居民 ID 或坐标格式错误：应为字符串 ID 与 [x,y]');
  return value as unknown as BackendSnapshot;
}
export function acceptsSnapshot(current: BackendSnapshot | null, next: BackendSnapshot, restartScope?: BackendSnapshot): boolean {
  return current === null || next.seq > current.seq || (current === restartScope && current.run_id !== next.run_id);
}
export function acceptsCreateResponse(current: BackendSnapshot, requestedRunId: string, response: BackendSnapshot): boolean {
  // A late response from an old process can have a higher seq than a restarted
  // server. Admit only the initiating run or the created run already seen via WS.
  return (current.run_id === requestedRunId || current.run_id === response.run_id) && acceptsSnapshot(current, response);
}
export function sameMockScope(current: { run: string; selected: string | null }, submitted: { run: string; selected: string | null }): boolean {
  return current.run === submitted.run && current.selected === submitted.selected;
}
export function mergeEvents(current: BackendEvent[], incoming: BackendEvent[], runId: string): BackendEvent[] {
  const seen = new Set<string>();
  return [...current, ...incoming].filter(event => {
    if (event.run_id !== undefined && event.run_id !== runId) return false;
    // The transport provides event_id. Missing IDs use full wire content, never fabricated numeric IDs.
    const key = typeof event.event_id === 'string' ? event.event_id : JSON.stringify(event);
    if (seen.has(key)) return false;
    seen.add(key); return true;
  });
}
export function mockPayload(action: string, target: string, application: string, proposal: string, vote: string): MockPayload {
  if (action === 'apply' && target) return { action, target_id: target };
  if ((action === 'accept' || action === 'join') && application) return { action, application_id: application };
  if (action === 'vote' && proposal && (vote === 'yes' || vote === 'no' || vote === 'abstain')) return { action, proposal_id: proposal, vote };
  throw new Error('请明确选择动作及真实目标 / 申请 / 提案 ID；投票还需选择意见');
}
// --- Automatic dispatcher concurrency + per-agent effect (read-only observability) ---
// The backend may omit or evolve these fields: every parser here is defensive and
// never throws, so a partial/older payload degrades to explicit "not provided".
export type ModelSource = 'llm' | 'fallback' | 'code' | 'unknown';
export interface Lanes { busy: number; max: number }
export interface AutomaticConcurrency { thinking_agent_ids: string[]; lanes: Lanes; excluded_agents: string[] }
/**
 * Deliberation window: while a resident is thinking the backend freezes tick
 * advancement, so the decision lands on the world it was made about. Older
 * payloads omit the block entirely, which parses as "not provided / not frozen".
 */
export interface Deliberation { enabled: boolean; frozen: boolean; stalls: number; stalled_seconds: number }
export function parseDeliberation(value: unknown): Deliberation {
  const source = record(value) ? value : {};
  return {
    enabled: source.enabled === true,
    frozen: source.frozen === true,
    stalls: clampCount(source.stalls),
    stalled_seconds: optionalNumber(source.stalled_wall_seconds) ?? 0,
  };
}
export interface SourceCounts { llm: number; fallback: number; code: number; unknown: number }
export interface AgentEffect {
  agent_id: string; dispatches: number; completed: number;
  source_counts: SourceCounts;
  applied: number; rejected: number; discarded: number; diverged_from_fallback: number;
  last_source: ModelSource; last_action: string | null; last_channel: string | null;
  last_latency_ms: number | null; thinking: boolean; last_sim_time: number | null;
  llm_share: number; applied_rate: number;
}
export interface PerAgentEffect { run_id: string; lanes: Lanes; agents: AgentEffect[] }
export interface EffectSummary {
  dispatches: number; completed: number; applied: number; rejected: number; discarded: number;
  diverged: number; llm: number; fallback: number; code: number; unknown: number;
  llm_share: number; applied_rate: number;
}
/** Unknown/absent source is reported as 'unknown' instead of being guessed as code. */
export function normalizeSource(value: unknown): ModelSource {
  return value === 'llm' || value === 'fallback' || value === 'code' ? value : 'unknown';
}
/** Non-negative integer with an upper bound; anything non-finite becomes 0. */
export function clampCount(value: unknown, max = Number.MAX_SAFE_INTEGER): number {
  if (typeof value !== 'number' || !Number.isFinite(value)) return 0;
  return Math.max(0, Math.min(max, Math.floor(value)));
}
/** Ratio clamped to [0, 1]; anything non-finite becomes 0. */
export function clampRatio(value: unknown): number {
  if (typeof value !== 'number' || !Number.isFinite(value)) return 0;
  return Math.max(0, Math.min(1, value));
}
function optionalNumber(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null;
}
function optionalLabel(value: unknown, limit = 120): string | null {
  if (typeof value !== 'string') return null;
  const text = value.trim();
  if (!text) return null;
  return text.length > limit ? text.slice(0, limit) : text;
}
export function parseIdList(value: unknown, limit = 64): string[] {
  if (!Array.isArray(value)) return [];
  const out: string[] = []; const seen = new Set<string>();
  for (const item of value) {
    if (typeof item !== 'string') continue;
    const id = item.trim();
    if (!id || id.length > 120 || seen.has(id)) continue;
    seen.add(id); out.push(id);
    if (out.length >= limit) break;
  }
  return out;
}
/** Lanes from either {busy,max} or the flattened lanes_busy/max_lanes pair. */
export function parseLanes(value: unknown): Lanes {
  const source = record(value) ? value : {};
  const max = clampCount(source.max, 256);
  const busy = clampCount(source.busy, max > 0 ? max : 256);
  return { busy, max };
}
/**
 * Reads automatic_detail concurrency. Older payloads only carry thinking_agent_id,
 * so that single ID is promoted to the list instead of showing "no one thinking".
 */
export function normalizeAutomaticConcurrency(detail: unknown): AutomaticConcurrency {
  const source = record(detail) ? detail : {};
  const ids = parseIdList(source.thinking_agent_ids);
  const legacy = optionalLabel(source.thinking_agent_id);
  const max = clampCount(source.max_lanes, 256);
  const busy = clampCount(source.lanes_busy, max > 0 ? max : 256);
  return {
    thinking_agent_ids: ids.length > 0 ? ids : legacy ? [legacy] : [],
    lanes: { busy, max },
    excluded_agents: parseIdList(source.excluded_agents),
  };
}
export function emptyPerAgentEffect(): PerAgentEffect { return { run_id: '', lanes: { busy: 0, max: 0 }, agents: [] }; }
export function parseAgentEffect(value: unknown): AgentEffect | null {
  if (!record(value)) return null;
  const agent_id = optionalLabel(value.agent_id);
  if (!agent_id) return null;
  const counts: JsonRecord = record(value.source_counts) ? value.source_counts : {};
  const source_counts: SourceCounts = {
    llm: clampCount(counts.llm), fallback: clampCount(counts.fallback),
    code: clampCount(counts.code), unknown: clampCount(counts.unknown),
  };
  const dispatches = clampCount(value.dispatches);
  const applied = clampCount(value.applied);
  const counted = source_counts.llm + source_counts.fallback + source_counts.code + source_counts.unknown;
  // Prefer backend shares; otherwise derive from counters, never inventing a rate.
  const llm_share = value.llm_share === undefined ? counted > 0 ? source_counts.llm / counted : 0 : clampRatio(value.llm_share);
  const applied_rate = value.applied_rate === undefined ? dispatches > 0 ? applied / dispatches : 0 : clampRatio(value.applied_rate);
  return {
    agent_id, dispatches, completed: clampCount(value.completed), source_counts, applied,
    rejected: clampCount(value.rejected), discarded: clampCount(value.discarded),
    diverged_from_fallback: clampCount(value.diverged_from_fallback),
    last_source: normalizeSource(value.last_source),
    last_action: optionalLabel(value.last_action), last_channel: optionalLabel(value.last_channel),
    last_latency_ms: optionalNumber(value.last_latency_ms), thinking: value.thinking === true,
    last_sim_time: optionalNumber(value.last_sim_time), llm_share, applied_rate,
  };
}
/** Tolerant parser: duplicates keep the last row, order is dispatch-desc then ID. */
export function parsePerAgentEffect(value: unknown): PerAgentEffect {
  if (!record(value)) return emptyPerAgentEffect();
  const raw = Array.isArray(value.agents) ? value.agents : [];
  const byId = new Map<string, AgentEffect>();
  for (const item of raw) { const row = parseAgentEffect(item); if (row) byId.set(row.agent_id, row); }
  const agents = [...byId.values()].sort((a, b) => b.dispatches - a.dispatches || a.agent_id.localeCompare(b.agent_id));
  return { run_id: typeof value.run_id === 'string' ? value.run_id : '', lanes: parseLanes(value.lanes), agents };
}
/** Read-only totals for the panel header; missing input yields zeros. */
export function summarizeEffects(report: PerAgentEffect | null | undefined): EffectSummary {
  const summary: EffectSummary = { dispatches: 0, completed: 0, applied: 0, rejected: 0, discarded: 0, diverged: 0, llm: 0, fallback: 0, code: 0, unknown: 0, llm_share: 0, applied_rate: 0 };
  for (const row of report?.agents ?? []) {
    summary.dispatches += row.dispatches; summary.completed += row.completed;
    summary.applied += row.applied; summary.rejected += row.rejected; summary.discarded += row.discarded;
    summary.diverged += row.diverged_from_fallback;
    summary.llm += row.source_counts.llm; summary.fallback += row.source_counts.fallback;
    summary.code += row.source_counts.code; summary.unknown += row.source_counts.unknown;
  }
  const counted = summary.llm + summary.fallback + summary.code + summary.unknown;
  summary.llm_share = counted > 0 ? summary.llm / counted : 0;
  summary.applied_rate = summary.dispatches > 0 ? summary.applied / summary.dispatches : 0;
  return summary;
}
// --- Gateway response format negotiation (model settings) ---
// 'text' means "do not send response_format": most OpenAI-compatible gateways either
// reject the field (500/400) or break streaming, so it is the safe default.
export type ResponseFormat = 'text' | 'json_object';
export interface ResponseFormatOption { value: ResponseFormat; label: string; hint: string }
export const responseFormatOptions: ResponseFormatOption[] = [
  { value: 'text', label: '纯文本 JSON（兼容多数网关，默认）', hint: '不发送 response_format 字段，由模型在纯文本里输出 JSON' },
  { value: 'json_object', label: 'json_object（仅官方 OpenAI 等支持方）', hint: '发送 response_format={"type":"json_object"}；网关不支持时会 500/400' },
];
/** Only an explicit json_object opts in; anything missing/unexpected falls back to text. */
export function normalizeResponseFormat(value: unknown): ResponseFormat {
  return typeof value === 'string' && value.trim().toLowerCase() === 'json_object' ? 'json_object' : 'text';
}
export interface ModelSettingsUpdate {
  driver?: string; provider?: string; model?: string; base_url?: string; api_key?: string;
  response_format?: ResponseFormat;
}
/**
 * Builds the POST /model-settings body: blank text fields are omitted (never blanking
 * stored values), the API key is only sent when typed, and the response format is always
 * submitted so switching back to text is persisted too.
 */
export function settingsPayload(draft: { driver?: string; provider?: string; model?: string; base_url?: string; api_key?: string; response_format?: unknown }): ModelSettingsUpdate {
  const body: ModelSettingsUpdate = {};
  if (draft.driver) body.driver = draft.driver;
  const provider = typeof draft.provider === 'string' ? draft.provider.trim() : '';
  const model = typeof draft.model === 'string' ? draft.model.trim() : '';
  const baseUrl = typeof draft.base_url === 'string' ? draft.base_url.trim() : '';
  if (provider) body.provider = provider;
  if (model) body.model = model;
  if (baseUrl) body.base_url = baseUrl;
  if (draft.api_key) body.api_key = draft.api_key;
  body.response_format = normalizeResponseFormat(draft.response_format);
  return body;
}
export function eligibleReason(snapshot: BackendSnapshot): string | null {
  if (snapshot.scenario !== 'full') return '仅完整 full 场景可手动验收';
  if (snapshot.status !== 'RUNNING') return '仅 RUNNING 状态可执行（请先开始 / 继续）';
  if (snapshot.quota_mode !== 'negotiated') return '当前模式仅可观察；手动决策要求 negotiated（协商）';
  if (snapshot.reference_groups !== false) return '手动决策要求 reference_groups=false；请创建联机新局';
  return null;
}
