export type Personality = '自私' | '慷慨' | '公平' | '惩罚者';
export const personalities: Personality[] = ['自私', '慷慨', '公平', '惩罚者'];
export type RoleCounts = Record<Personality, number>;
export type SimulationConfig = { seed: number; mode: Mode; duration: number; population: number; roles: RoleCounts; pressure: number; initialResources: number; regeneration: number; droughtStart: number; droughtDuration: number };
export const defaultConfig: SimulationConfig = { seed: 2026, mode: 'fixed', duration: 600, population: 12, roles: {自私:3,慷慨:3,公平:3,惩罚者:3}, pressure: 1, initialResources: 1, regeneration: 1, droughtStart: 180, droughtDuration: 120 };
export function validateConfig(c: SimulationConfig): string | null {
  if (!Number.isSafeInteger(c.seed) || c.seed < 1 || c.seed > 999999999) return '随机种子须为 1～999999999 的整数';
  if (!['none','fixed','threshold','council'].includes(c.mode)) return '治理机制无效';
  if (!Number.isInteger(c.duration) || c.duration < 120 || c.duration > 3600) return '模拟时长须为 120～3600 秒的整数';
  if (!Number.isInteger(c.population) || c.population < 2 || c.population > 36) return '居民数量须为 2～36 人的整数';
  if (!c.roles || personalities.some(kind => !Number.isInteger(c.roles[kind]) || c.roles[kind] < 0 || c.roles[kind] > 36)) return '四类角色数量须为 0～36 的整数';
  if (personalities.reduce((sum,kind)=>sum+c.roles[kind],0)!==c.population) return '四类角色数量之和必须等于居民总数';
  if (!Number.isFinite(c.initialResources) || c.initialResources < .5 || c.initialResources > 1) return '初始资源比例须在 0.5～1.0 之间';
  if (!Number.isFinite(c.regeneration) || c.regeneration < .5 || c.regeneration > 1.5) return '资源再生倍率须在 0.5～1.5 之间';
  if (!Number.isFinite(c.pressure) || c.pressure < .5 || c.pressure > 2) return '资源压力须在 0.5～2.0 之间';
  if (!Number.isInteger(c.droughtStart) || c.droughtStart < 0 || c.droughtStart >= c.duration) return '旱灾开始时间应在 0 到结束前';
  if (!Number.isInteger(c.droughtDuration) || c.droughtDuration < 0 || c.droughtStart + c.droughtDuration > c.duration) return '旱灾持续时间不能超过剩余模拟时间';
  return null;
}
export type Mode = 'none' | 'fixed' | 'threshold' | 'council';
export type Agent = { id: number; name: string; personality: Personality; x: number; z: number; health: number; energy: number; food: number; water: number; action: string; targetX: number; targetZ: number; targetNeed: Node['type']; alliance: string | null; collectedFood: number; collectedWater: number };
export type Node = { id: string; type: 'food' | 'water'; x: number; z: number; amount: number; capacity: number };
export type Event = { id: number; time: number; type: 'system' | 'harvest' | 'crisis' | 'rule' | 'death' | 'model'; text: string };
export type Snapshot = { runId: number; seq: number; time: number; seed: number; mode: Mode; config: SimulationConfig; agents: Agent[]; nodes: Node[]; events: Event[]; rng: number; drought: boolean; quota: number; window: number; nextEvent: number };
const names = ['阿曜','星野','小禾','洛川','知夏','晨屿','远山','云舒','南舟','青禾','予安','明澈'];
function random(s: Snapshot) { s.rng = (Math.imul(s.rng, 1664525) + 1013904223) >>> 0; return s.rng / 4294967296 }
function log(s: Snapshot, type: Event['type'], text: string) { s.events.unshift({ id: ++s.nextEvent, time: s.time, type, text }); if (s.events.length > 60) s.events.length = 60 }
export function createSimulation(seed = 2026, mode: Mode = 'fixed', runId = 1, options: Partial<SimulationConfig> = {}): Snapshot {
  const config: SimulationConfig = { ...defaultConfig, ...options, roles: { ...defaultConfig.roles, ...options.roles }, seed, mode };
  const error = validateConfig(config); if (error) throw new Error(error);
  const s: Snapshot = { runId, seq: 0, time: 0, seed, mode, config, agents: [], nodes: [], events: [], rng: (seed >>> 0) || 1, drought: false, quota: 4, window: 0, nextEvent: 0 };
  for (let i = 0; i < 4; i++) s.nodes.push({ id: `p${i}`, type: 'food', x: 3 + (i % 2) * 17, z: 4 + Math.floor(i / 2) * 16, amount: 20 * config.initialResources, capacity: 30 });
  for (let i = 0; i < 2; i++) s.nodes.push({ id: `w${i}`, type: 'water', x: 11, z: 4 + i * 16, amount: 30 * config.initialResources, capacity: 40 });
  const assignedRoles = personalities.flatMap(kind => Array<Personality>(config.roles[kind]).fill(kind));
  for (let i=assignedRoles.length-1;i>0;i--) { const j=Math.floor(random(s)*(i+1)); [assignedRoles[i],assignedRoles[j]]=[assignedRoles[j],assignedRoles[i]]; }
  for (let i = 0; i < config.population; i++) { const col = i % 6, row = Math.floor(i / 6); const x = 3.2 + col * 3.4 + (random(s) - .5) * .3, z = 3.2 + row * 3.4 + (random(s) - .5) * .3; s.agents.push({ id: i + 1, name: names[i] ?? `居民${String(i+1).padStart(2,'0')}`, personality: assignedRoles[i], x, z, health: 100, energy: 80, food: 6, water: 6, action: '观察环境', targetX: x, targetZ: z, targetNeed: 'food', alliance: i < 4 ? '晨星盟' : i < 8 ? '绿洲盟' : null, collectedFood: 0, collectedWater: 0 }) }
  log(s, 'system', `演示场景就绪 · ${config.population} 位居民进入岛屿`); return s;
}
export function stepSimulation(previous: Snapshot, dt: number): Snapshot {
  if (dt <= 0 || previous.time >= previous.config.duration) return previous;
  const s: Snapshot = { ...previous, agents: previous.agents.map(a => ({ ...a })), nodes: previous.nodes.map(n => ({ ...n })), events: [...previous.events] };
  const step = Math.min(dt, s.config.duration - s.time); s.time = Math.min(s.config.duration, Math.round((s.time + step) * 1e9) / 1e9); s.seq++;
  const drought = s.time >= s.config.droughtStart && s.time < s.config.droughtStart + s.config.droughtDuration;
  if (drought !== s.drought) { s.drought = drought; log(s, 'crisis', drought ? '旱灾来临 · 资源再生速度下降' : '旱灾结束 · 资源开始恢复') }
  const window = Math.floor(s.time / 10);
  if (window !== s.window) { s.window = window; s.agents.forEach(a => { a.collectedFood = 0; a.collectedWater = 0 }); if (s.mode === 'threshold') { const avg = s.nodes.reduce((v,n) => v + n.amount / n.capacity, 0) / s.nodes.length; const quota = avg < .35 ? 2 : avg > .72 ? 6 : 4; if (quota !== s.quota) { s.quota = quota; log(s, 'rule', `自动调节配额 · 每 10 秒 ${quota} 单位`) } } if (s.mode === 'council' && window % 6 === 0) { s.quota = s.drought ? 2 : 4; log(s, 'model', `模拟互动：居民提出${s.drought?'节约采集':'维持采集'}配额，成员投票后采用 ${s.quota} 单位（非真实 LLM）`); log(s, 'rule', `议事演示 · 配额调整为 ${s.quota} 单位（模拟决策）`) } }
  for (const n of s.nodes) n.amount = Math.min(n.capacity, n.amount + step * s.config.regeneration * (n.type === 'food' ? (drought ? .1 : .3) : (drought ? .2 : .6)));
  // Assign each resident a different approach slot around a resource. Together with
  // pairwise separation below, this prevents a single node from stacking all balls.
  for (const a of s.agents) {
    if (a.health <= 0) continue;
    a.food = Math.max(0, a.food - .05 * s.config.pressure * step); a.water = Math.max(0, a.water - .08 * s.config.pressure * step);
    if (a.food === 0) a.health = Math.max(0, a.health - .5 * step);
    if (a.water === 0) a.health = Math.max(0, a.health - step);
    if (a.health === 0) { a.action = '已死亡'; log(s, 'death', `${a.name} 因资源不足退出模拟`); continue }
    const need: Node['type'] = a.water < 3.2 ? 'water' : a.food < 3.2 ? 'food' : a.targetNeed;
    const candidates = s.nodes.filter(n => n.type === need && n.amount > .3);
    const node = candidates.sort((l,r) => (l.x-a.x)**2 + (l.z-a.z)**2 - ((r.x-a.x)**2 + (r.z-a.z)**2))[0];
    if (!node) { a.action = '寻找资源'; continue }
    const angle = (a.id * 2.399963229728653 + (node.type === 'water' ? .7 : 0));
    const radius = 1.28 + (a.id % 3) * .17;
    const targetX = node.x + Math.cos(angle) * radius;
    const targetZ = node.z + Math.sin(angle) * radius;
    a.targetX = targetX; a.targetZ = targetZ;
    const dist = Math.hypot(targetX-a.x,targetZ-a.z);
    if (dist > .14) { const move = Math.min(dist, 1.3 * step); a.x += (targetX-a.x) / dist * move; a.z += (targetZ-a.z) / dist * move; a.action = need === 'water' ? '前往水源' : '前往采集点' }
    else { const used = need === 'food' ? a.collectedFood : a.collectedWater; const can = s.mode === 'none' ? 99 : s.quota - used; const amount = Math.max(0, Math.min(node.amount, can, 1.2 * step, 20 - (need === 'food' ? a.food : a.water))); node.amount -= amount; if (need === 'food') { a.food += amount; a.collectedFood += amount } else { a.water += amount; a.collectedWater += amount } a.action = amount ? (need === 'food' ? '采集食物' : '取水') : '等待下个配额窗口'; if ((need === 'food' ? a.food : a.water) >= 6.5) a.targetNeed = need === 'food' ? 'water' : 'food'; if (amount > 0 && random(s) < .004 * step) log(s, 'harvest', `${a.name} 在${need === 'food' ? '植物点采集食物' : '水源取水'}`) }
  }
  // Stable id-order collision pass; do not alter health, inventory, or the resource ledger.
  for (let pass = 0; pass < 5; pass++) {
    for (let i = 0; i < s.agents.length; i++) for (let j = i + 1; j < s.agents.length; j++) {
      const a = s.agents[i], b = s.agents[j];
      const dx = b.x - a.x, dz = b.z - a.z;
      const dist = Math.hypot(dx, dz);
      const min = 1.16;
      if (dist >= min) continue;
      const angle = (i * 13 + j * 7) * 2.399963229728653;
      const ux = dist > 1e-8 ? dx / dist : Math.cos(angle);
      const uz = dist > 1e-8 ? dz / dist : Math.sin(angle);
      const push = (min - dist) / 2 + 0.00001;
      a.x = Math.max(.6, Math.min(23.4, a.x - ux * push));
      a.z = Math.max(.6, Math.min(23.4, a.z - uz * push));
      b.x = Math.max(.6, Math.min(23.4, b.x + ux * push));
      b.z = Math.max(.6, Math.min(23.4, b.z + uz * push));
    }
  }
  return s;
}
