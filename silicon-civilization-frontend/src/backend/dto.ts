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
export interface Alliance extends JsonRecord { id: string; members?: string[]; quotas?: Record<string, number>; proposal?: JsonRecord | null }
export interface BackendSnapshot extends JsonRecord {
  schema_version: '0.2'; run_id: string; seq: number; control_version: number;
  scenario: string; status: string; agents: Resident[];
  resources?: Resource[]; animals?: Positioned[]; loot?: Positioned[]; obstacles?: JsonRecord[];
  governance?: { mode?: string; alliances?: Alliance[] };
  tick_id?: number; sim_time?: number; width?: number; height?: number; speed?: number;
  seed?: number; quota_mode?: QuotaMode; drought?: boolean; drought_enabled?: boolean; reference_groups?: boolean;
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
export function eligibleReason(snapshot: BackendSnapshot): string | null {
  if (snapshot.scenario !== 'full') return '仅完整 full 场景可手动验收';
  if (snapshot.status !== 'RUNNING') return '仅 RUNNING 状态可执行（请先开始 / 继续）';
  if (snapshot.quota_mode !== 'negotiated') return '当前模式仅可观察；手动决策要求 negotiated（协商）';
  if (snapshot.reference_groups !== false) return '手动决策要求 reference_groups=false；请创建联机新局';
  return null;
}
