import { number, position } from './dto';
import type { BackendSnapshot, Resident } from './dto';

export const roleColors: Record<string, string> = { selfish: '#ef8a74', generous: '#7bc7a4', fair: '#78aefa', punisher: '#d7a6ed' };

const actionLabels: Record<string, string> = {
  MOVE: '移动', HARVEST: '采集野果', FETCH_WATER: '取水', GIVE: '赠送', PICKUP: '拾取',
  REST: '休息', IDLE: '待命', DEFEND: '防御', ROB: '抢夺', ATTACK: '攻击', HUNT: '狩猎', DEAD: '死亡',
};
// 与本地演示一致的居民中文名（a01 → 阿曜 …）
const residentNames = ['阿曜', '星野', '小禾', '洛川', '知夏', '晨屿', '远山', '云舒', '南舟', '青禾', '予安', '明澈'];
export function displayName(id: string): string {
  const m = /^a(\d+)$/i.exec(id);
  if (m) { const idx = parseInt(m[1], 10) - 1; if (idx >= 0 && idx < residentNames.length) return residentNames[idx]; }
  return id;
}
function actionText(a: Resident): string {
  const raw = a.action ?? '';
  if (!raw) return '未提供行动';
  return actionLabels[raw] ?? raw;
}

function FruitBush({ id, x, y, amount, capacity }: { id: string; x: number; y: number; amount: number; capacity: number }) {
  const ratio = number(capacity) && capacity > 0 ? Math.max(0, Math.min(1, amount / capacity)) : 1;
  const berryCount = Math.max(1, Math.round(ratio * 7));
  const offsets: [number, number][] = [[0, .12], [.24, -.1], [-.22, -.08], [.1, .28], [-.12, .26], [.3, .14], [-.3, .12]];
  return (
    <g transform={`translate(${x} ${y})`}>
      <title>野果丛 {id} · 余量 {amount.toFixed(2)}</title>
      <circle r=".78" fill="#2e6b4d" opacity=".92" />
      <circle r=".6" fill="#3b8259" opacity=".8" />
      {offsets.slice(0, berryCount).map(([dx, dy], i) => <circle key={i} cx={dx} cy={dy} r=".13" fill="#e05a7a" stroke="#a83a55" strokeWidth=".02" />)}
      <text y="1.22" textAnchor="middle" fontSize=".5" fill="#b7d3d6" stroke="#0d1a24" strokeWidth=".03" paintOrder="stroke">野果 {amount.toFixed(0)}</text>
    </g>
  );
}

function Pool({ id, x, y, amount, capacity }: { id: string; x: number; y: number; amount: number; capacity: number }) {
  const ratio = number(capacity) && capacity > 0 ? Math.max(0.15, Math.min(1, amount / capacity)) : 1;
  const rx = .9 * ratio, ry = .62 * ratio;
  return (
    <g transform={`translate(${x} ${y})`}>
      <title>水池 {id} · 余量 {amount.toFixed(2)}</title>
      <ellipse rx=".95" ry=".66" fill="#2c74a8" stroke="#7fd1ef" strokeWidth=".06" opacity=".9" />
      <ellipse rx={rx} ry={ry} fill="#4aa3d2" />
      <ellipse rx={rx * .55} ry={ry * .5} fill="#7fd1ef" opacity=".7" />
      <path d={`M ${-rx * .5} ${-ry * .15} q ${rx * .25} ${ry * .3} ${rx} ${-ry * .15}`} fill="none" stroke="#bfe9f7" strokeWidth=".05" opacity=".8" />
      <text y="1.22" textAnchor="middle" fontSize=".5" fill="#b7d3d6" stroke="#0d1a24" strokeWidth=".03" paintOrder="stroke">水池 {amount.toFixed(0)}</text>
    </g>
  );
}

function AnimalShape({ id, kind, x, y, alive }: { id: string; kind: string; x: number; y: number; alive: boolean }) {
  const predator = kind === 'predator';
  const body = alive ? (predator ? '#b98a6a' : '#c9a06a') : '#7c838b';
  const dark = alive ? (predator ? '#7a523a' : '#8a6a44') : '#5c626a';
  return (
    <g transform={`translate(${x} ${y})`}>
      <title>{id} · {predator ? '捕食动物' : '草食动物'}{alive ? '' : ' · 已死亡'}</title>
      <line x1="-.28" y1=".22" x2="-.32" y2=".46" stroke={dark} strokeWidth=".09" strokeLinecap="round" />
      <line x1=".1" y1=".26" x2=".08" y2=".48" stroke={dark} strokeWidth=".09" strokeLinecap="round" />
      <line x1=".34" y1=".22" x2=".38" y2=".46" stroke={dark} strokeWidth=".09" strokeLinecap="round" />
      <ellipse rx=".52" ry=".3" fill={body} stroke={dark} strokeWidth=".04" />
      <circle cx=".58" cy="-.06" r=".19" fill={body} stroke={dark} strokeWidth=".04" />
      <ellipse cx=".5" cy="-.3" rx=".08" ry=".14" fill={dark} transform="rotate(18 .5 -.3)" />
      <ellipse cx=".66" cy="-.3" rx=".08" ry=".14" fill={dark} transform="rotate(-14 .66 -.3)" />
      {alive && <circle cx=".63" cy="-.07" r=".035" fill="#22303a" />}
      <circle cx="-.5" cy="-.08" r=".07" fill={body} />
      {!alive && <text y=".02" textAnchor="middle" fontSize=".5" fill="#3a2b2b" stroke="#fff" strokeWidth=".02">✕</text>}
    </g>
  );
}

export function WorldView({ snapshot, selected, onSelect, thinking = null }: { snapshot: BackendSnapshot; selected: string | null; onSelect: (id: string) => void; thinking?: string | string[] | null }) {
  const s = snapshot;
  if (!number(s.width) || !number(s.height) || s.width <= 0 || s.height <= 0) return <div className="backend-map-unavailable">后端未提供有效地图尺寸；不推测坐标范围。居民仍可从列表选择。</div>;
  const width = s.width; const height = s.height;
  // The dispatcher runs several lanes at once, so more than one resident can be thinking.
  const thinkingIds = new Set(Array.isArray(thinking) ? thinking : thinking ? [thinking] : []);
  const missing = s.agents.filter(agent => !position(agent.position)).length;
  function resident(agent: Resident) {
    if (!position(agent.position)) return null;
    const isThinking = thinkingIds.has(agent.id);
    const label = actionText(agent);
    const dead = agent.alive === false;
    const hpFrac = number(agent.hp) ? Math.max(0, Math.min(1, agent.hp / 100)) : 1;
    return <g key={agent.id} transform={`translate(${agent.position[0]} ${agent.position[1]})`} role="button" tabIndex={0} aria-label={`选择居民 ${agent.id}`} onClick={() => onSelect(agent.id)} onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onSelect(agent.id); } }}>
      <title>{displayName(agent.id)} · {label} · alive={String(agent.alive ?? '未提供')}{isThinking ? ' · 模型思考中' : ''}</title>
      {isThinking && <><circle className="backend-thinking-halo" r="1.05" fill="none" stroke="#ffd479" strokeWidth=".09"/><text y={-1.3} textAnchor="middle" fontSize=".42" fill="#ffd479" stroke="none">思考中…</text></>}
      <circle r=".66" fill="none" stroke="rgba(120,140,155,.32)" strokeWidth=".07" />
      {!dead && <circle r=".66" fill="none" stroke="#56c6aa" strokeWidth=".1" strokeDasharray={`${hpFrac * 4.15} 4.15`} strokeLinecap="round" transform="rotate(-90)" />}
      <circle className="body" r={selected === agent.id ? .56 : .48} fill={dead ? '#707a8b' : roleColors[agent.personality ?? ''] ?? '#c8d3dd'} stroke={selected === agent.id ? '#ffffff' : '#0d1a24'} strokeWidth={selected === agent.id ? .16 : .08}/>
      <text y={selected === agent.id ? -1.02 : -.9} textAnchor="middle" fontSize=".52" fill="#eef6f7" stroke="#0d1a24" strokeWidth=".03" paintOrder="stroke">{displayName(agent.id)}</text>
      <g className="action-tag"><rect x="-.62" y=".72" width="1.24" height=".46" rx=".22" fill="#0d1a24" opacity=".72" /><text y="1.05" textAnchor="middle" fontSize=".42" fill={dead ? '#9fb3bd' : '#7de4cf'}>{label}</text></g>
    </g>;
  }
  return <><svg className="backend-map" viewBox={`-1 -1 ${width + 2} ${height + 2}`} aria-label="后端权威二维地图，直接显示 [x,y] 坐标">
    <defs><pattern id="backend-map-grid" width="1" height="1" patternUnits="userSpaceOnUse"><path d="M 1 0 L 0 0 0 1" fill="none" stroke="#294451" strokeWidth=".025"/></pattern></defs>
    <rect width={width} height={height} fill="#12202c"/><rect width={width} height={height} fill="url(#backend-map-grid)"/>
    {s.resources?.map(resource => position(resource.position) && number(resource.amount) && number(resource.capacity) ? <g key={resource.id}>{resource.kind === 'water' ? <Pool id={resource.id} x={resource.position[0]} y={resource.position[1]} amount={resource.amount} capacity={resource.capacity} /> : resource.kind === 'plant' ? <FruitBush id={resource.id} x={resource.position[0]} y={resource.position[1]} amount={resource.amount} capacity={resource.capacity} /> : <g transform={`translate(${resource.position[0]} ${resource.position[1]})`}><circle r=".7" fill="#94855f" stroke="#b6dacd" strokeWidth=".05"/><text y="1.1" textAnchor="middle" fontSize=".43" fill="#b5d8d7">{resource.id}</text></g>}</g> : null)}
    {s.loot?.map(item => position(item.position) ? <g key={item.id} transform={`translate(${item.position[0]} ${item.position[1]})`}><rect x="-.25" y="-.25" width=".5" height=".5" fill="#efce7d" stroke="#8a6a3a" strokeWidth=".05"><title>掉落物 {item.id}</title></rect></g> : null)}
    {s.animals?.map(animal => position(animal.position) ? <AnimalShape key={animal.id} id={animal.id} kind={String(animal.kind ?? '动物')} x={animal.position[0]} y={animal.position[1]} alive={animal.alive !== false} /> : null)}
    {s.agents.map(resident)}
  </svg><div className="map-note">● 居民（性格颜色） · 绿：野果丛 · 蓝：水池 · 动物 · 黄：掉落物{missing > 0 ? ` · ${missing} 位居民未提供位置` : ''}</div></>;
}
