import type { Animal, Loot, Node as SimNode, Snapshot } from './simulation';

// 与实时联机演示（backend/WorldView.tsx）相同的二维俯视视觉语言，但使用本地演示自己的数据模型。
export const demoRoleColors: Record<string, string> = {
  自私: '#ef8a74',
  慷慨: '#7bc7a4',
  公平: '#78aefa',
  惩罚者: '#d7a6ed',
};
const deadColor = '#707a8b';

const berryOffsets: [number, number][] = [[0, .12], [.24, -.1], [-.22, -.08], [.1, .28], [-.12, .26], [.3, .14], [-.3, .12]];

function FruitBush({ n }: { n: SimNode }) {
  const ratio = Math.max(0, Math.min(1, n.amount / n.capacity));
  const berryCount = Math.max(1, Math.round(ratio * 7));
  return (
    <g data-tour-id={`node-${n.id}`}>
      <title>野果丛 · 余量 {n.amount.toFixed(1)} / {n.capacity}</title>
      {/* 灌木叶丛 */}
      <circle r=".78" fill="#2e6b4d" opacity=".92" />
      <circle r=".6" fill="#3b8259" opacity=".8" />
      {/* 野果 */}
      {berryOffsets.slice(0, berryCount).map(([dx, dy], i) => (
        <circle key={i} cx={dx} cy={dy} r=".13" fill="#e05a7a" stroke="#a83a55" strokeWidth=".02" />
      ))}
      <text y="1.22" textAnchor="middle" fontSize=".5" fill="#b7d3d6" stroke="#0d1a24" strokeWidth=".03" paintOrder="stroke">野果 {n.amount.toFixed(0)}</text>
    </g>
  );
}

function Pool({ n }: { n: SimNode }) {
  const ratio = Math.max(0.15, Math.min(1, n.amount / n.capacity));
  const rx = .9 * ratio;
  const ry = .62 * ratio;
  return (
    <g data-tour-id={`node-${n.id}`}>
      <title>水池 · 余量 {n.amount.toFixed(1)} / {n.capacity}</title>
      <ellipse rx={.95} ry={.66} fill="#2c74a8" stroke="#7fd1ef" strokeWidth=".06" opacity=".9" />
      <ellipse rx={rx} ry={ry} fill="#4aa3d2" />
      <ellipse rx={rx * .55} ry={ry * .5} fill="#7fd1ef" opacity=".7" />
      {/* 水纹 */}
      <path d={`M ${-rx * .5} ${-ry * .15} q ${rx * .25} ${ry * .3} ${rx} ${-ry * .15}`} fill="none" stroke="#bfe9f7" strokeWidth=".05" opacity=".8" />
      <path d={`M ${-rx * .4} ${ry * .3} q ${rx * .2} ${ry * .3} ${rx * .8} ${ry * .3}`} fill="none" stroke="#bfe9f7" strokeWidth=".05" opacity=".7" />
      <text y="1.22" textAnchor="middle" fontSize=".5" fill="#b7d3d6" stroke="#0d1a24" strokeWidth=".03" paintOrder="stroke">水池 {n.amount.toFixed(0)}</text>
    </g>
  );
}

function Herbivore({ a, highlight }: { a: Animal; highlight: boolean }) {
  const alive = a.alive;
  const body = alive ? '#c9a06a' : '#7c838b';
  const dark = alive ? '#8a6a44' : '#5c626a';
  return (
    <g transform={`translate(${a.x} ${a.z})`} data-tour-id={`animal-${a.id}`}>
      <title>{a.id} · 草食动物 · {a.state}{alive ? ` · 生命 ${Math.max(0, a.health)}` : ''}</title>
      {highlight && <circle r="1.0" fill="none" stroke="#ffd479" strokeWidth=".12" className="animal-halo" />}
      {/* 腿 */}
      <line x1="-.28" y1=".22" x2="-.32" y2=".46" stroke={dark} strokeWidth=".09" strokeLinecap="round" />
      <line x1=".1" y1=".26" x2=".08" y2=".48" stroke={dark} strokeWidth=".09" strokeLinecap="round" />
      <line x1=".34" y1=".22" x2=".38" y2=".46" stroke={dark} strokeWidth=".09" strokeLinecap="round" />
      {/* 身体 */}
      <ellipse rx=".52" ry=".3" fill={body} stroke={dark} strokeWidth=".04" />
      {/* 头 */}
      <circle cx=".58" cy="-.06" r=".19" fill={body} stroke={dark} strokeWidth=".04" />
      {/* 耳朵 */}
      <ellipse cx=".5" cy="-.3" rx=".08" ry=".14" fill={dark} transform="rotate(18 .5 -.3)" />
      <ellipse cx=".66" cy="-.3" rx=".08" ry=".14" fill={dark} transform="rotate(-14 .66 -.3)" />
      {/* 眼睛 */}
      {alive && <circle cx=".63" cy="-.07" r=".035" fill="#22303a" />}
      {/* 尾巴 */}
      <circle cx="-.5" cy="-.08" r=".07" fill={body} />
      {!alive && <text y=".02" textAnchor="middle" fontSize=".5" fill="#3a2b2b" stroke="#fff" strokeWidth=".02">✕</text>}
      <text y="-.62" textAnchor="middle" fontSize=".42" fill="#e9d7b8" stroke="#0d1a24" strokeWidth=".03" paintOrder="stroke">{a.state}</text>
    </g>
  );
}

function DroppedLoot({ l }: { l: Loot }) {
  return (
    <g transform={`translate(${l.x} ${l.z})`}>
      <title>猎物遗留 · 食物 {l.food.toFixed(1)} / 水 {l.water.toFixed(1)}</title>
      <rect x="-.24" y="-.24" width=".48" height=".48" rx=".1" fill="#efce7d" stroke="#8a6a3a" strokeWidth=".05" />
      <text y=".1" textAnchor="middle" fontSize=".34" fill="#6b4a1e">肉</text>
      <text y=".56" textAnchor="middle" fontSize=".34" fill="#e9d7b8" stroke="#0d1a24" strokeWidth=".02" paintOrder="stroke">{l.food.toFixed(0)}/{l.water.toFixed(0)}</text>
    </g>
  );
}

export function DemoWorldView({ snapshot, selected, onSelect }: {
  snapshot: Snapshot;
  selected: number | null;
  onSelect: (id: number) => void;
}) {
  const s = snapshot;
  return (
    <>
      <svg
        className="demo-map"
        viewBox="-1.8 -1.8 27.6 27.6"
        preserveAspectRatio="xMidYMid meet"
        role="img"
        aria-label="岛屿二维俯视图（本地演示）"
      >
        <defs>
          <pattern id="demo-map-grid" width="1" height="1" patternUnits="userSpaceOnUse">
            <path d="M 1 0 L 0 0 0 1" fill="none" stroke="#294451" strokeWidth=".03" />
          </pattern>
        </defs>
        {/* 地面 */}
        <rect x="0" y="0" width="24" height="24" fill="#12202c" />
        <rect x="0" y="0" width="24" height="24" fill="url(#demo-map-grid)" />
        <rect x="0" y="0" width="24" height="24" fill="none" stroke="#38545f" strokeWidth=".08" />

        {/* 资源点 */}
        {s.nodes.map(n => (
          <g key={n.id} transform={`translate(${n.x} ${n.z})`}>
            {n.type === 'food' ? <FruitBush n={n} /> : <Pool n={n} />}
          </g>
        ))}

        {/* 动物 */}
        {s.animals.map(a => <Herbivore key={a.id} a={a} highlight={false} />)}

        {/* 掉落物 */}
        {s.loot.map(l => <DroppedLoot key={l.id} l={l} />)}

        {/* 居民 */}
        {s.agents.map(a => {
          const dead = a.health <= 0;
          const isSel = selected === a.id;
          const healthFrac = Math.max(0, Math.min(1, a.health / 100));
          return (
            <g
              key={a.id}
              transform={`translate(${a.x} ${a.z})`}
              role="button"
              tabIndex={0}
              data-tour-id={`agent-${a.id}`}
              aria-label={`选择居民 ${a.name}`}
              onClick={() => onSelect(a.id)}
              onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onSelect(a.id); } }}
            >
              <title>{a.name} · {a.personality} · {a.action}{dead ? ' · 已死亡' : ''}</title>
              {/* 生命环 */}
              <circle r=".66" fill="none" stroke="rgba(120,140,155,.32)" strokeWidth=".07" />
              {!dead && (
                <circle r=".66" fill="none" stroke="#56c6aa" strokeWidth=".1" strokeDasharray={`${healthFrac * 4.15} 4.15`} strokeLinecap="round" transform="rotate(-90)" />
              )}
              {/* 本体 */}
              <circle className="body" r={isSel ? .56 : .48} fill={dead ? deadColor : (demoRoleColors[a.personality] ?? '#c8d3dd')} stroke={isSel ? '#ffffff' : '#0d1a24'} strokeWidth={isSel ? .16 : .08} />
              {/* 名字 */}
              <text y={isSel ? -1.02 : -.9} textAnchor="middle" fontSize=".52" fill="#eef6f7" stroke="#0d1a24" strokeWidth=".03" paintOrder="stroke">{a.name}</text>
              {/* 实时动作标签 */}
              <g className="action-tag">
                <rect x="-.62" y=".72" width="1.24" height=".46" rx=".22" fill="#0d1a24" opacity=".72" />
                <text y="1.05" textAnchor="middle" fontSize=".42" fill={dead ? '#9fb3bd' : '#7de4cf'}>{a.action}</text>
              </g>
            </g>
          );
        })}

        {/* 旱灾着色 */}
        {s.drought && (
          <rect x="0" y="0" width="24" height="24" fill="#e07a28" opacity=".16" pointerEvents="none">
            <title>旱灾进行中 · 野果、水源与动物都在减少</title>
          </rect>
        )}
      </svg>
      <div className="map-note">
        <span className="map-dot food" /> 野果丛
        <span className="map-dot water" /> 水池
        <span className="map-dot person" /> 居民
        <span className="map-dot animal" /> 动物
        <span className="map-dot loot" /> 猎物遗留
      </div>
    </>
  );
}
