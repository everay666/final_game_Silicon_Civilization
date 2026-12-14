export type Personality = '自私' | '慷慨' | '公平' | '惩罚者';
export const personalities: Personality[] = ['自私', '慷慨', '公平', '惩罚者'];
export type RoleCounts = Record<Personality, number>;
export type Mode = 'none' | 'fixed' | 'threshold' | 'council';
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
export type Agent = { id: number; name: string; personality: Personality; x: number; z: number; health: number; energy: number; food: number; water: number; action: string; targetX: number; targetZ: number; targetNeed: 'food'|'water'|'animal'; targetId: string | null; targetNodeId: string | null; alliance: string | null; collectedFood: number; collectedWater: number; attackCooldown: number; violated: boolean };
export type Node = { id: string; type: 'food' | 'water'; x: number; z: number; amount: number; capacity: number };
export type Animal = { id: string; kind: 'herbivore'; x: number; z: number; health: number; alive: boolean; state: string; hungryTicks: number; targetX: number; targetZ: number };
export type Loot = { id: number; x: number; z: number; food: number; water: number; expiresAt: number };
export type EventType = 'system' | 'harvest' | 'crisis' | 'rule' | 'death' | 'model' | 'hunt';
export type Event = { id: number; time: number; type: EventType; text: string };
export type Snapshot = { runId: number; seq: number; time: number; seed: number; mode: Mode; config: SimulationConfig; agents: Agent[]; nodes: Node[]; animals: Animal[]; loot: Loot[]; events: Event[]; rng: number; drought: boolean; quota: number; window: number; nextEvent: number; nextLootId: number; personSeconds: number; violations: number; shares: number; robs: number; fights: number };
const names = ['阿曜','星野','小禾','洛川','知夏','晨屿','远山','云舒','南舟','青禾','予安','明澈'];
function random(s: Snapshot) { s.rng = (Math.imul(s.rng, 1664525) + 1013904223) >>> 0; return s.rng / 4294967296 }
function log(s: Snapshot, type: EventType, text: string) { s.events.unshift({ id: ++s.nextEvent, time: s.time, type, text }); if (s.events.length > 80) s.events.length = 80 }
const clamp = (v: number, lo: number, hi: number) => Math.max(lo, Math.min(hi, v));
const dist = (ax: number, az: number, bx: number, bz: number) => Math.hypot(bx - ax, bz - az);

// 基尼系数（0 表示完全均分，越接近 1 表示分配越不均）
export function gini(values: number[]): number {
  if (values.length < 2) return 0;
  const sorted = [...values].sort((a, b) => a - b);
  const n = sorted.length;
  const sum = sorted.reduce((x, y) => x + y, 0);
  if (sum <= 0) return 0;
  let acc = 0;
  for (let i = 0; i < n; i++) acc += sorted[i] * (i + 1);
  return Math.max(0, Math.min(1, (2 * acc) / (n * sum) - (n + 1) / n));
}

export function createSimulation(seed = 2026, mode: Mode = 'fixed', runId = 1, options: Partial<SimulationConfig> = {}): Snapshot {
  const config: SimulationConfig = { ...defaultConfig, ...options, roles: { ...defaultConfig.roles, ...options.roles }, seed, mode };
  const error = validateConfig(config); if (error) throw new Error(error);
  const s: Snapshot = { runId, seq: 0, time: 0, seed, mode, config, agents: [], nodes: [], animals: [], loot: [], events: [], rng: (seed >>> 0) || 1, drought: false, quota: 4, window: 0, nextEvent: 0, nextLootId: 0, personSeconds: 0, violations: 0, shares: 0, robs: 0, fights: 0 };
  // 4 处野果丛（植物）+ 2 处水池（水源）
  for (let i = 0; i < 4; i++) s.nodes.push({ id: `p${i}`, type: 'food', x: 3 + (i % 2) * 17, z: 4 + Math.floor(i / 2) * 16, amount: 20 * config.initialResources, capacity: 30 });
  for (let i = 0; i < 2; i++) s.nodes.push({ id: `w${i}`, type: 'water', x: 11, z: 4 + i * 16, amount: 30 * config.initialResources, capacity: 40 });
  // 4 只草食动物，散落在中部偏左区域
  const animalSpots = [[8, 7], [16, 9], [9, 15], [15, 17]];
  animalSpots.forEach(([x, z], i) => s.animals.push({ id: `h${i}`, kind: 'herbivore', x: x + (random(s) - .5), z: z + (random(s) - .5), health: 30, alive: true, state: '游荡', hungryTicks: 0, targetX: x, targetZ: z }));
  const assignedRoles = personalities.flatMap(kind => Array<Personality>(config.roles[kind]).fill(kind));
  for (let i = assignedRoles.length - 1; i > 0; i--) { const j = Math.floor(random(s) * (i + 1)); [assignedRoles[i], assignedRoles[j]] = [assignedRoles[j], assignedRoles[i]]; }
  for (let i = 0; i < config.population; i++) {
    // 均匀分布在各资源点周围，避免都堆在地图上方
    const node = s.nodes[i % s.nodes.length];
    const angle = (i * 2.399963229728653) % (Math.PI * 2);
    const radius = 1.6 + (i % 2) * .6;
    const x = clamp(node.x + Math.cos(angle) * radius + (random(s) - .5) * .4, .6, 23.4);
    const z = clamp(node.z + Math.sin(angle) * radius + (random(s) - .5) * .4, .6, 23.4);
    s.agents.push({ id: i + 1, name: names[i] ?? `居民${String(i + 1).padStart(2, '0')}`, personality: assignedRoles[i], x, z, health: 100, energy: 80, food: 6, water: 6, action: '观察环境', targetX: x, targetZ: z, targetNeed: 'food', targetId: null, targetNodeId: null, alliance: i < 4 ? '晨星盟' : i < 8 ? '绿洲盟' : null, collectedFood: 0, collectedWater: 0, attackCooldown: 0, violated: false })
  }
  log(s, 'system', `荒岛就绪 · ${config.population} 位居民与 ${s.animals.length} 只草食动物进入岛屿`); return s;
}

function stepAnimals(s: Snapshot, step: number) {
  const starveThreshold = s.drought ? 70 : 120; // 旱灾期间动物更快饿死
  for (const a of s.animals) {
    if (!a.alive) continue;
    a.hungryTicks += step; // 随时间越来越饿
    const foodNodes = s.nodes.filter(n => n.type === 'food' && n.amount > .2);
    if (a.hungryTicks >= 30 && foodNodes.length > 0) {
      // 饿了：去最近的野果丛进食
      const nearest = foodNodes.sort((p, q) => dist(a.x, a.z, p.x, p.z) - dist(a.x, a.z, q.x, q.z))[0];
      const d = dist(a.x, a.z, nearest.x, nearest.z);
      if (d > 1.5) {
        const move = Math.min(d, 1.5 * step);
        a.x += (nearest.x - a.x) / d * move; a.z += (nearest.z - a.z) / d * move;
        a.state = '前往进食';
      } else {
        const draw = Math.min(nearest.amount, .05 * step);
        nearest.amount -= draw;
        a.state = '进食';
        if (draw > 0) a.hungryTicks = 0;
      }
    } else {
      // 不饿：游荡，四处走动
      const d = dist(a.x, a.z, a.targetX, a.targetZ);
      if (d < .6) {
        a.targetX = clamp(a.x + (random(s) - .5) * 8, .8, 23.2);
        a.targetZ = clamp(a.z + (random(s) - .5) * 8, .8, 23.2);
        a.state = '游荡';
      } else {
        const move = Math.min(d, 1.1 * step);
        a.x += (a.targetX - a.x) / d * move;
        a.z += (a.targetZ - a.z) / d * move;
        a.state = '游荡';
      }
    }
    a.x = clamp(a.x, .6, 23.4); a.z = clamp(a.z, .6, 23.4);
    if (a.hungryTicks >= starveThreshold) { a.alive = false; a.state = '饿死'; log(s, 'death', '一只草食动物因缺少食物而死亡') }
  }
}

// 配给系数：治理越有效，配额越低，居民消耗越克制（协商模式由投票压低配额来渡过旱灾）
function rationFor(s: Snapshot): number {
  switch (s.mode) {
    case 'none': return 1;      // 无规则：各自全力消耗
    case 'fixed': return 0.8;   // 固定配额：不随旱灾调整
    case 'threshold': return 0.78; // 阈值调节：被动且不足
    case 'council': return Math.max(0.25, Math.min(1, s.quota / 10)); // 投票配给
  }
}

function stepAgents(s: Snapshot, step: number) {
  const ration = rationFor(s);
  for (const a of s.agents) {
    if (a.health <= 0) continue;
    a.food = Math.max(0, a.food - .05 * ration * s.config.pressure * step);
    a.water = Math.max(0, a.water - .12 * ration * s.config.pressure * step);
    if (a.food === 0) a.health = Math.max(0, a.health - .5 * step);
    if (a.water === 0) a.health = Math.max(0, a.health - step);
    if (a.attackCooldown > 0) a.attackCooldown = Math.max(0, a.attackCooldown - step);
    if (a.health === 0) { a.action = '已死亡'; continue }

    // 狩猎：食物偏低且有近处活猎物时，优先狩猎（击杀掉落食物与水）
    const prey = s.animals.find(an => an.alive && dist(a.x, a.z, an.x, an.z) < 7);
    const shouldHunt = a.food < 5 && prey;
    if (shouldHunt && prey) {
      a.targetId = prey.id; a.targetNeed = 'animal';
      const d = dist(a.x, a.z, prey.x, prey.z);
      if (d > 1.2) {
        const move = Math.min(d, 1.3 * step);
        a.x += (prey.x - a.x) / d * move; a.z += (prey.z - a.z) / d * move;
        a.action = '接近猎物';
      } else if (a.attackCooldown <= 0) {
        prey.health -= 20; a.attackCooldown = 2;
        a.action = '狩猎攻击';
        if (prey.health <= 0) {
          prey.alive = false; prey.state = '被猎杀';
          s.loot.push({ id: ++s.nextLootId, x: prey.x, z: prey.z, food: 6, water: 3, expiresAt: s.time + 120 });
          log(s, 'hunt', `${a.name} 猎杀了一只草食动物，掉落 6 食物 / 3 水`);
        }
      } else {
        a.action = '等待攻击';
      }
      a.x = clamp(a.x, .6, 23.4); a.z = clamp(a.z, .6, 23.4);
      continue;
    }
    a.targetId = null;

    // 2) 补给需求：低于舒适线就补充（自私型囤到更高）
    const comfort = a.personality === '自私' ? 18 : 6.5;
    const needCollect = a.water < 6.5 || a.food < comfort;
    if (needCollect) {
      const need: 'food' | 'water' = a.water < 3.2 ? 'water' : a.food < comfort ? 'food' : 'water';
      // 锁定目标资源点，避免每步重选导致左右横跳
      let node = s.nodes.find(n => n.id === a.targetNodeId && n.type === need && n.amount > .15);
      if (!node) {
        const candidates = s.nodes.filter(n => n.type === need && n.amount > .3);
        node = candidates.sort((l, r) => dist(a.x, a.z, l.x, l.z) - dist(a.x, a.z, r.x, r.z))[0];
        a.targetNodeId = node ? node.id : null;
      }
      if (!node) { a.action = '寻找资源'; continue }
      const angle = a.id * 2.399963229728653 + (node.type === 'water' ? .7 : 0);
      const radius = 2.0 + (a.id % 4) * .22;
      const targetX = node.x + Math.cos(angle) * radius;
      const targetZ = node.z + Math.sin(angle) * radius;
      const d = dist(a.x, a.z, targetX, targetZ);
      if (d > .16) {
        const move = Math.min(d, 1.4 * step);
        a.x += (targetX - a.x) / d * move; a.z += (targetZ - a.z) / d * move;
        a.action = need === 'water' ? '取水途中' : '采集途中';
      } else {
        const used = need === 'food' ? a.collectedFood : a.collectedWater;
        const limit = s.mode === 'none' ? 99 : s.quota;
        const can = limit - used;
        // 自私型在配额用尽时仍会超额采集（违约），其他性格遵守配额
        const violating = can <= 0 && a.personality === '自私' && s.mode !== 'none';
        const allowed = violating ? Math.min(.8 * step, node.amount) : can;
        const amount = Math.max(0, Math.min(node.amount, allowed, 1.2 * step, 20 - (need === 'food' ? a.food : a.water)));
        node.amount -= amount;
        if (need === 'food') { a.food += amount; a.collectedFood += amount } else { a.water += amount; a.collectedWater += amount }
        if (violating && amount > 0) {
          if (!a.violated) { a.violated = true; s.violations++; log(s, 'rule', `${a.name}（自私型）超出配额超额采集，留下违约证据`) }
          a.action = need === 'food' ? '超额采集野果' : '超额取水';
        } else {
          a.action = amount ? (need === 'food' ? '采集野果' : '取水') : '等待下个配额窗口';
        }
        if (amount > 0 && random(s) < .004 * step) log(s, 'harvest', `${a.name} 在${need === 'food' ? '野果丛采集野果' : '水池取水'}`)
      }
      a.x = clamp(a.x, .6, 23.4); a.z = clamp(a.z, .6, 23.4);
      continue;
    }

    // 3) 舒适：休息/待命（自然散开，不挤在资源点）
    a.targetNodeId = null;
    a.action = '休息';
  }
}

function stepLoot(s: Snapshot) {
  // 过期掉落物
  const before = s.loot.length;
  s.loot = s.loot.filter(l => s.time < l.expiresAt);
  if (s.loot.length < before) log(s, 'system', '部分遗留物因时间过久而腐坏');
  // 附近居民拾取
  for (const l of s.loot) {
    for (const a of s.agents) {
      if (a.health <= 0) continue;
      if (dist(a.x, a.z, l.x, l.z) < 1.2) {
        const f = Math.min(l.food, 20 - a.food), w = Math.min(l.water, 20 - a.water);
        a.food += f; a.water += w; l.food -= f; l.water -= w;
        if (f + w > 0) { a.action = '拾取猎物'; if (random(s) < .01) log(s, 'harvest', `${a.name} 拾取了猎物遗留的资源`) }
        if (l.food <= 0 && l.water <= 0) l.expiresAt = -1;
      }
    }
  }
  s.loot = s.loot.filter(l => l.expiresAt > s.time && (l.food > 0 || l.water > 0));
}

function formatShareAmount(amount: number, resource: '食物' | '水'): string {
  return amount < .05 ? `不足 0.1 单位${resource}` : `${amount.toFixed(1)} 单位${resource}`;
}

export function formatShareEvent(giver: string, personality: Personality, needy: string, food: number, water: number): string {
  const shared = ([['食物', food], ['水', water]] as const)
    .filter(([, amount]) => amount > 0)
    .map(([resource, amount]) => formatShareAmount(amount, resource));
  return shared.length
    ? `${giver}（${personality}型）向${needy}分享了${shared.join('和')}`
    : `${giver}（${personality}型）未向${needy}分享资源`;
}

function tryShare(s: Snapshot, step: number, giver: Agent, needy: Agent) {
  if ((giver.personality !== '慷慨' && giver.personality !== '公平') || (needy.food >= 3 && needy.water >= 3)) return;
  const giveF = needy.food < 3 ? Math.min(1.5 * step, giver.food - 3, 3 - needy.food) : 0;
  const giveW = needy.water < 3 ? Math.min(1.5 * step, giver.water - 3, 3 - needy.water) : 0;
  const f = Math.max(0, giveF), w = Math.max(0, giveW);
  if (f + w <= 0) return;
  giver.food -= f; giver.water -= w; needy.food += f; needy.water += w;
  s.shares++;
  if (random(s) < .25) log(s, 'harvest', formatShareEvent(giver.name, giver.personality, needy.name, f, w));
  giver.action = '分享资源';
}
function tryRob(s: Snapshot, robber: Agent, victim: Agent) {
  if (robber.personality !== '自私' || (robber.food >= 2.5 && robber.water >= 2.5) || (victim.food <= 4 && victim.water <= 4)) return;
  if (random(s) >= .6) return;
  const f = robber.food < 2.5 ? Math.min(2, victim.food - 2) : 0;
  const w = robber.water < 2.5 ? Math.min(2, victim.water - 2) : 0;
  const ff = Math.max(0, f), ww = Math.max(0, w);
  if (ff + ww <= 0) return;
  victim.food -= ff; victim.water -= ww; robber.food += ff; robber.water += ww;
  victim.health = Math.max(0, victim.health - 5);
  s.robs++;
  if (random(s) < .6) log(s, 'hunt', `${robber.name}（自私型）抢夺了 ${victim.name} ${ff.toFixed(1)} 食物 / ${ww.toFixed(1)} 水`);
  robber.action = '抢夺资源';
}
function tryAttack(s: Snapshot, attacker: Agent, victim: Agent) {
  if (attacker.personality !== '自私' || (attacker.food >= 1.2 && attacker.water >= 1.2) || attacker.attackCooldown > 0) return;
  if (victim.food <= 1 && victim.water <= 1) return;
  victim.health = Math.max(0, victim.health - 20);
  attacker.attackCooldown = 2;
  s.fights++;
  if (random(s) < .85) log(s, 'hunt', `${attacker.name}（自私型）袭击了 ${victim.name}！`);
  attacker.action = '袭击居民';
}
function trySanction(s: Snapshot, punisher: Agent, target: Agent) {
  if (punisher.personality !== '惩罚者' || !target.violated || punisher.attackCooldown > 0) return;
  target.health = Math.max(0, target.health - 5);
  punisher.attackCooldown = 2;
  s.fights++;
  if (random(s) < .6) log(s, 'hunt', `${punisher.name}（惩罚者型）制裁违约者 ${target.name}`);
  punisher.action = '制裁违约者';
}
function stepSocial(s: Snapshot, step: number) {
  const alive = s.agents.filter(a => a.health > 0);
  for (let i = 0; i < alive.length; i++) for (let j = i + 1; j < alive.length; j++) {
    const a = alive[i], b = alive[j];
    if (dist(a.x, a.z, b.x, b.z) > 3) continue;
    tryShare(s, step, a, b); tryShare(s, step, b, a);
    tryRob(s, a, b); tryRob(s, b, a);
    tryAttack(s, a, b); tryAttack(s, b, a);
    trySanction(s, a, b); trySanction(s, b, a);
  }
}

function stepCollisions(s: Snapshot) {
  for (let pass = 0; pass < 5; pass++) {
    for (let i = 0; i < s.agents.length; i++) for (let j = i + 1; j < s.agents.length; j++) {
      const a = s.agents[i], b = s.agents[j];
      const d = dist(a.x, a.z, b.x, b.z);
      const min = 1.5;
      if (d >= min) continue;
      const ux = d > 1e-8 ? (b.x - a.x) / d : 1;
      const uz = d > 1e-8 ? (b.z - a.z) / d : 0;
      const push = (min - d) / 2 + 0.00001;
      a.x = clamp(a.x - ux * push, .6, 23.4); a.z = clamp(a.z - uz * push, .6, 23.4);
      b.x = clamp(b.x + ux * push, .6, 23.4); b.z = clamp(b.z + uz * push, .6, 23.4);
    }
  }
}

function councilVote(s: Snapshot) {
  const alive = s.agents.filter(a => a.health > 0);
  if (alive.length === 0) return;
  // 资源压力：以「最紧缺的资源」衡量（否则食物满仓会掩盖缺水）
  const minFullness = Math.min(...s.nodes.map(n => n.amount / n.capacity));
  const stress = 1 - minFullness;
  const votes: number[] = [];
  for (const a of alive) {
    let bias = 0;
    if (a.personality === '自私') bias = +2;       // 主张更高配额
    else if (a.personality === '公平') bias = -1;   // 主张节约
    else if (a.personality === '惩罚者') bias = -1; // 主张限制超额
    const vote = Math.round(clamp(8 - stress * 6 + bias, 1, 8));
    votes.push(vote);
  }
  const newQuota = Math.round(votes.reduce((x, y) => x + y, 0) / votes.length);
  if (newQuota !== s.quota) {
    s.quota = clamp(newQuota, 1, 8);
    log(s, 'model', `居民投票选举（${alive.length} 票）· 资源压力 ${Math.round(stress * 100)}% · 通过配额 ${s.quota} 单位`);
    log(s, 'rule', `议事决议 · 配额调整为 ${s.quota} 单位`);
  }
}

export function stepSimulation(previous: Snapshot, dt: number): Snapshot {
  if (dt <= 0 || previous.time >= previous.config.duration) return previous;
  const s: Snapshot = { ...previous, agents: previous.agents.map(a => ({ ...a })), nodes: previous.nodes.map(n => ({ ...n })), animals: previous.animals.map(an => ({ ...an })), loot: previous.loot.map(l => ({ ...l })), events: [...previous.events] };
  const step = Math.min(dt, s.config.duration - s.time); s.time = Math.min(s.config.duration, Math.round((s.time + step) * 1e9) / 1e9); s.seq++;
  const drought = s.time >= s.config.droughtStart && s.time < s.config.droughtStart + s.config.droughtDuration;
  if (drought !== s.drought) { s.drought = drought; log(s, 'crisis', drought ? '旱灾来临 · 野果、水源与动物都在减少' : '旱灾结束 · 生态开始恢复') }
  const window = Math.floor(s.time / 10);
  if (window !== s.window) {
    s.window = window; s.agents.forEach(a => { a.collectedFood = 0; a.collectedWater = 0; a.violated = false });
    if (s.mode === 'threshold') { const avg = s.nodes.reduce((v, n) => v + n.amount / n.capacity, 0) / s.nodes.length; const quota = avg < .35 ? 2 : avg > .72 ? 6 : 4; if (quota !== s.quota) { s.quota = quota; log(s, 'rule', `自动调节配额 · 每 10 秒 ${quota} 单位`) } }
    if (s.mode === 'council' && window % 6 === 0) { councilVote(s); }
  }
  for (const n of s.nodes) n.amount = Math.min(n.capacity, n.amount + step * s.config.regeneration * (n.type === 'food' ? (drought ? .12 : .45) : (drought ? .2 : .8)));
  stepAnimals(s, step);
  stepAgents(s, step);
  stepSocial(s, step);
  stepLoot(s);
  s.personSeconds += s.agents.filter(a => a.health > 0).length * step;
  // 居民死亡：掉落剩余库存
  for (const a of s.agents) {
    if (a.health <= 0 && a.action !== '已死亡' && a.action !== '死亡') {
      a.action = '死亡';
      if (a.food + a.water > 0.01) { s.loot.push({ id: ++s.nextLootId, x: a.x, z: a.z, food: a.food, water: a.water, expiresAt: s.time + 120 }); log(s, 'death', `${a.name} 死亡，遗留 ${a.food.toFixed(1)} 食物 / ${a.water.toFixed(1)} 水`) }
      else log(s, 'death', `${a.name} 死亡`)
      a.food = 0; a.water = 0;
    }
  }
  stepCollisions(s);
  // 清除动物尸体，并每 30 秒补充一只草食动物（维持生态）
  const prevAnimalWindow = Math.floor((s.time - step) / 30);
  const curAnimalWindow = Math.floor(s.time / 30);
  s.animals = s.animals.filter(an => an.alive);
  if (curAnimalWindow > prevAnimalWindow && s.animals.length < 4) {
    const ax = 2 + random(s) * 20, az = 2 + random(s) * 20;
    s.animals.push({ id: `h${curAnimalWindow}`, kind: 'herbivore', x: ax, z: az, health: 30, alive: true, state: '游荡', hungryTicks: 0, targetX: ax, targetZ: az });
    log(s, 'system', '一只新的草食动物进入了岛屿');
  }
  return s;
}
