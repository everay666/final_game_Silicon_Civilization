import { number, position } from './dto';
import type { BackendSnapshot, Resident } from './dto';

export const roleColors: Record<string, string> = { selfish: '#ef8a74', generous: '#7bc7a4', fair: '#78aefa', punisher: '#d7a6ed' };
export function WorldView({ snapshot, selected, onSelect, thinking = null }: { snapshot: BackendSnapshot; selected: string | null; onSelect: (id: string) => void; thinking?: string | null }) {
  const s = snapshot;
  if (!number(s.width) || !number(s.height) || s.width <= 0 || s.height <= 0) return <div className="backend-map-unavailable">后端未提供有效地图尺寸；不推测坐标范围。居民仍可从列表选择。</div>;
  const width = s.width; const height = s.height;
  const missing = s.agents.filter(agent => !position(agent.position)).length;
  function resident(agent: Resident) {
    if (!position(agent.position)) return null;
    const isThinking = thinking === agent.id;
    return <g key={agent.id} transform={`translate(${agent.position[0]} ${agent.position[1]})`} role="button" tabIndex={0} aria-label={`选择居民 ${agent.id}`} onClick={() => onSelect(agent.id)} onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onSelect(agent.id); } }}>
      <title>{agent.id} · {agent.action ?? '行动未提供'} · alive={String(agent.alive ?? '未提供')}{isThinking ? ' · 模型思考中' : ''}</title>
      {isThinking && <><circle className="backend-thinking-halo" r="1.05" fill="none" stroke="#ffd479" strokeWidth=".09"/><text y={-1.15} textAnchor="middle" fontSize=".42" fill="#ffd479" stroke="none">思考中…</text></>}
      <circle r={selected === agent.id ? .72 : .57} fill={agent.alive === false ? '#737d87' : roleColors[agent.personality ?? ''] ?? '#c8d3dd'} stroke={selected === agent.id ? '#ffffff' : '#101b2b'} strokeWidth={selected === agent.id ? .14 : .07}/>
      <text y={-0.85} textAnchor="middle" fontSize=".48" fill="#fff" stroke="none">{agent.id}</text>
    </g>;
  }
  return <><svg className="backend-map" viewBox={`-1 -1 ${width + 2} ${height + 2}`} aria-label="后端权威二维地图，直接显示 [x,y] 坐标">
    <defs><pattern id="backend-map-grid" width="1" height="1" patternUnits="userSpaceOnUse"><path d="M 1 0 L 0 0 0 1" fill="none" stroke="#294451" strokeWidth=".025"/></pattern></defs>
    <rect width={width} height={height} fill="#1d3440"/><rect width={width} height={height} fill="url(#backend-map-grid)"/>
    {s.obstacles?.map((obstacle, i) => number(obstacle.x) && number(obstacle.y) && number(obstacle.width) && number(obstacle.height) ? <rect key={i} x={obstacle.x} y={obstacle.y} width={obstacle.width} height={obstacle.height} fill="#617075" stroke="#9babae" strokeWidth=".06"><title>后端障碍物</title></rect> : null)}
    {s.resources?.map(resource => position(resource.position) ? <g key={resource.id} transform={`translate(${resource.position[0]} ${resource.position[1]})`}><circle r=".7" fill={resource.kind === 'water' ? '#3387b8' : resource.kind === 'plant' ? '#3f8f6c' : '#94855f'} stroke="#b6dacd" strokeWidth=".05"/><title>{resource.id} · {resource.kind ?? '种类未提供'} · 余量 {number(resource.amount) ? resource.amount.toFixed(2) : '未提供'}</title><text y="1.1" textAnchor="middle" fontSize=".43" fill="#b5d8d7">{resource.id}</text></g> : null)}
    {s.loot?.map(item => position(item.position) ? <rect key={item.id} x={item.position[0] - .25} y={item.position[1] - .25} width=".5" height=".5" fill="#efce7d"><title>掉落物 {item.id}</title></rect> : null)}
    {s.animals?.map(animal => position(animal.position) ? <path key={animal.id} transform={`translate(${animal.position[0]} ${animal.position[1]})`} d="M 0 -.45 L .45 .35 L -.45 .35 Z" fill={animal.alive === false ? '#777' : '#d8b68f'}><title>{animal.id} · {String(animal.kind ?? '动物')}</title></path> : null)}
    {s.agents.map(resident)}
  </svg><div className="map-note">● 居民（性格颜色） · 绿：植物 · 蓝：水源 · ▲ 动物 · ■ 掉落物 / 障碍物{missing > 0 ? ` · ${missing} 位居民未提供位置` : ''}</div></>;
}
