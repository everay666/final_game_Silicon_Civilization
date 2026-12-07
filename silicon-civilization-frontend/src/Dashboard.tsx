import { useEffect, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import { Canvas } from '@react-three/fiber';
import { OrbitControls, Text } from '@react-three/drei';
import { Activity, ArrowDownToLine, BookOpen, Droplets, Expand, Leaf, Minimize, Pause, Play, RotateCcw, Users, X, History } from 'lucide-react';
import { Agent, createSimulation, Mode, SimulationConfig, Snapshot, stepSimulation } from './simulation';
import './style.css';
import './compact.css';

const modes: { id: Mode; title: string; detail: string }[] = [
  { id: 'none', title: '无规则', detail: '自由采集' },
  { id: 'fixed', title: '固定配额', detail: '每窗口 4 单位' },
  { id: 'threshold', title: '阈值调节', detail: '资源触发调整' },
  { id: 'council', title: '协商调节', detail: '模拟议事决策' },
];
const traits = [
  { name: '自私', color: '#ef8a74', text: '优先满足自己的食物与水需求；演示中仅以身份颜色区分，尚未接入正式性格策略。' },
  { name: '慷慨', color: '#7bc7a4', text: '倾向分享资源；分享行为与选择逻辑需等待策略模块接入。' },
  { name: '公平', color: '#78aefa', text: '关注资源分配是否均衡；真实判断规则由后端策略定义。' },
  { name: '惩罚者', color: '#d7a6ed', text: '倾向关注违反规则的行为；处罚须有可核验的事件证据。' },
];
const colors: Record<string,string> = Object.fromEntries(traits.map(t => [t.name,t.color]));
const fmt = (t: number) => `${String(Math.floor(t / 60)).padStart(2,'0')}:${String(Math.floor(t % 60)).padStart(2,'0')}`;
const pretty = (n: number) => n.toFixed(1);

function Unit({ agent, selected, onSelect }: { agent: Agent; selected: boolean; onSelect: (id:number)=>void }) {
  return <group position={[agent.x-.5,0,agent.z-.5]} onClick={e => { e.stopPropagation(); onSelect(agent.id); }}>
    <mesh position={[0,.42,0]}><sphereGeometry args={[.34,20,14]}/><meshStandardMaterial color={agent.health>0 ? colors[agent.personality] : '#707a8b'} emissive={selected?'#56d8d0':'#000000'} emissiveIntensity={selected?.5:0}/></mesh>
    <mesh rotation={[-Math.PI/2,0,0]} position={[0,.015,0]}><ringGeometry args={[.46,.52,32]}/><meshBasicMaterial color={selected?'#58d9ef':'#ffffff'} transparent opacity={selected?.95:.12}/></mesh>
    {selected && <Text position={[0,1.06,0]} fontSize={.48} color="#e7fcf8" anchorX="center" anchorY="middle">{agent.name}</Text>}
  </group>;
}
function Island({ s, selected, onSelect }: { s:Snapshot; selected:number|null; onSelect:(id:number)=>void }) {
  return <Canvas camera={{position:[28,30,31],fov:42}} gl={{antialias:true}}>
    <color attach="background" args={['#101b2b']}/><ambientLight intensity={1.7}/><directionalLight position={[5,18,8]} intensity={2.3}/>
    <mesh position={[11.5,-.13,11.5]}><boxGeometry args={[24,.22,24]}/><meshStandardMaterial color="#1d3440"/></mesh>
    <gridHelper args={[24,24,'#31515a','#263d48']} position={[11.5,.01,11.5]}/>
    {s.nodes.map(n => <group key={n.id} position={[n.x-.5,0,n.z-.5]}><mesh position={[0,.24,0]}><cylinderGeometry args={[n.type==='food'?.64:.68,n.type==='food'?.86:.78,.42,8]}/><meshStandardMaterial color={n.type==='food'?'#3f8f6c':'#3387b8'} transparent opacity={.48+n.amount/n.capacity*.42}/></mesh><mesh position={[0,.5,0]}><sphereGeometry args={[n.type==='food'?.28:.36,12,10]}/><meshStandardMaterial color={n.type==='food'?'#91d998':'#7fd1ef'} emissive={n.type==='food'?'#327454':'#267394'} emissiveIntensity={.35}/></mesh></group>)}
    {s.agents.map(a => <Unit key={a.id} agent={a} selected={selected===a.id} onSelect={onSelect}/>)}
    <OrbitControls makeDefault minDistance={22} maxDistance={65} maxPolarAngle={Math.PI/2.25} target={[11.5,0,11.5]}/>
  </Canvas>;
}
// Shared visual shell only. Live backend code never instantiates the demo simulation.
export function DashboardLayout({ sidebar, children, className = '' }: { sidebar: ReactNode; children: ReactNode; className?: string }) {
  return <div className={`app compact-app ${className}`}><aside className="sidebar compact-sidebar"><div className="brand"><div className="brand-icon">◇</div><div><strong>SILICON CIVILIZATION</strong><span>硅基文明 · 治理实验台</span></div></div>{sidebar}</aside><main className="main compact-main">{children}</main></div>;
}
function Dashboard({initialConfig,onHome}:{initialConfig:SimulationConfig;onHome:()=>void}) {
  const [sim,setSim] = useState(() => createSimulation(initialConfig.seed,initialConfig.mode,1,initialConfig));
  const [playing,setPlaying] = useState(false);
  const [speed,setSpeed] = useState(1);
  const [selected,setSelected] = useState<number|null>(1);
  const [seed,setSeed] = useState(String(initialConfig.seed));
  const [notice,setNotice] = useState<'extinction'|'finished'|null>(null);
  const [review,setReview] = useState(false);
  const [reviewIndex,setReviewIndex] = useState(0);
  const historyRef = useRef<Snapshot[]>([]);
  const [panel,setPanel] = useState<'resident'|'events'>('resident');
  const [guide,setGuide] = useState<'intro'|'traits'|null>(null);
  const [fullscreen,setFullscreen] = useState(false);
  const fullRef = useRef<HTMLDivElement>(null);
  const simRef = useRef(sim); simRef.current = sim;
  useEffect(() => { if (!playing) return; const timer = window.setInterval(() => { setSim(old => {
    if (old.time >= old.config.duration) { setPlaying(false); return old; }
    return stepSimulation(old,.05*speed);
  }); },50); return () => window.clearInterval(timer); },[playing,speed]);
  useEffect(() => {
    if (sim.seq === 0) { historyRef.current = [sim]; return; }
    const history = historyRef.current;
    if (history.length === 0 || history[0].runId !== sim.runId) { historyRef.current = [sim]; return; }
    const last = history[history.length-1];
    if (sim.time - last.time >= 1 || sim.time >= sim.config.duration || sim.agents.every(a=>a.health<=0)) {
      if (last.seq !== sim.seq) history.push(sim);
      if (history.length > 3602) history.shift();
    }
  },[sim]);
  useEffect(() => {
    if (!playing) return;
    if (sim.agents.every(a=>a.health<=0)) { setPlaying(false); setNotice('extinction'); }
    else if (sim.time >= sim.config.duration) { setPlaying(false); setNotice('finished'); }
  },[sim,playing]);
  useEffect(() => { const sync = () => { if (document.fullscreenElement === fullRef.current) setFullscreen(true); else if (document.fullscreenElement === null) setFullscreen(false); }; document.addEventListener('fullscreenchange',sync); return () => document.removeEventListener('fullscreenchange',sync); },[]);
  useEffect(() => {
    if (!notice || !document.fullscreenElement) return;
    void document.exitFullscreen().catch(() => {});
  },[notice]);
  useEffect(() => { if (!fullscreen || document.fullscreenElement) return; const escape=(e:KeyboardEvent)=>{if(e.key==='Escape')setFullscreen(false);}; window.addEventListener('keydown',escape); return ()=>window.removeEventListener('keydown',escape); },[fullscreen]);
  useEffect(() => { if (!guide) return; const escape = (e:KeyboardEvent) => { if(e.key==='Escape') setGuide(null); }; window.addEventListener('keydown',escape); return () => window.removeEventListener('keydown',escape); },[guide]);
  function reset(mode=simRef.current.mode) { const nextSeed=Number(seed); if(!Number.isSafeInteger(nextSeed)||nextSeed<1||nextSeed>999999999){window.alert('随机种子须为 1～999999999 的整数');return;} setPlaying(false); setNotice(null); setReview(false); historyRef.current=[]; setSim(createSimulation(nextSeed,mode,simRef.current.runId+1,{...simRef.current.config,seed:nextSeed,mode})); setSelected(1); }
  async function toggleFullscreen() { if (document.fullscreenElement) { await document.exitFullscreen(); return; } if (fullscreen) { setFullscreen(false); return; } try { await fullRef.current?.requestFullscreen(); } catch { setFullscreen(true); } }
  function download() { const blob=new Blob([JSON.stringify({notice:'演示模拟数据，非研究实验结果',snapshot:sim},null,2)],{type:'application/json'}); const url=URL.createObjectURL(blob); const link=document.createElement('a'); link.href=url; link.download=`silicon-demo-${sim.seed}-${sim.runId}.json`; link.click(); setTimeout(()=>URL.revokeObjectURL(url),1000); }
  const agent = sim.agents.find(a => a.id===selected);
  const alive = sim.agents.filter(a => a.health>0).length;
  const food = sim.nodes.filter(n=>n.type==='food').reduce((sum,n)=>sum+n.amount,0);
  const water = sim.nodes.filter(n=>n.type==='water').reduce((sum,n)=>sum+n.amount,0);
  const health = sim.agents.reduce((sum,a)=>sum+a.health,0)/sim.agents.length;
  const total = sim.config.duration;
  const allDead = alive === 0;
  const history = historyRef.current;
  const reviewSnapshot = history[Math.min(reviewIndex,history.length-1)] ?? sim;
  const modeTitle = modes.find(m=>m.id===sim.mode)?.title;
  const status = allDead?'全员死亡':sim.time>=total?'已结束':playing?'运行中':sim.time===0?'待开始':'已暂停';
  return <DashboardLayout sidebar={<><div className="sidebar-inner">
        <div className="section-caption">实验控制 <span>DEMO</span></div>
        <label className="field-label" htmlFor="seed">随机种子 <span>SEED</span></label><input id="seed" type="number" value={seed} onChange={e=>setSeed(e.target.value)} disabled={playing}/>
        <div className="hint">修改种子后点击重置生效</div>
        <div className="field-label mode-title">治理机制 <span>RULE MODE</span></div>
        <div className="mode-list">{modes.map(m=><button key={m.id} type="button" className={'mode '+(sim.mode===m.id?'active':'')} onClick={()=>reset(m.id)} aria-label={`切换至${m.title}并重置模拟`}><span className="radio"/><span><b>{m.title}</b><small>{m.detail}</small></span></button>)}</div>
        <div className="time-card"><span>模拟时间 · {status}</span><strong>{fmt(sim.time)} <small>/ {fmt(total)}</small></strong><div className="progress"><i style={{width:`${sim.time/total*100}%`}}/></div></div>
        <div className="controls"><button className="primary" onClick={()=>setPlaying(v=>sim.time>=total||allDead?false:!v)} disabled={sim.time>=total||allDead}>{playing?<><Pause size={16}/> 暂停</>:<><Play size={16}/> {sim.time>0?'继续':'开始'}</>}</button><button className="icon-button" onClick={()=>reset()} aria-label="重置场景" title="重置场景"><RotateCcw size={17}/></button></div>
        <div className="speed"><span>速度</span><div>{[.5,1,2].map(v=><button key={v} className={speed===v?'selected':''} onClick={()=>setSpeed(v)}>{v}×</button>)}</div></div>
        <div className="sidebar-links"><button onClick={()=>setGuide('intro')}><BookOpen size={15}/> 项目介绍 / 操作说明</button><button onClick={()=>setGuide('traits')}><Users size={15}/> 角色身份与特点</button><button onClick={()=>{setReviewIndex(Math.max(0,historyRef.current.length-1));setReview(true);}}><History size={15}/> 独立回看窗口</button><button onClick={download}><ArrowDownToLine size={15}/> 导出演示快照</button><button onClick={onHome}>返回入口 / 重设参数</button></div>
      </div><div className="sidebar-footer"><span className="green-dot"/> 本地演示引擎 <span className="version">MOCK</span></div>
    </>}><header className="topbar compact-topbar"><div className="breadcrumb">硅基文明 <span>/</span> <b>岛屿观察</b></div><div className="top-actions"><span className="demo-badge">演示数据 · 非实验结论</span><button className="top-guide" onClick={()=>setGuide('intro')}><BookOpen size={15}/> 说明</button></div></header>
      <div className="content compact-content"><div className="compact-heading"><div><h1>岛屿观察 <span>· 规则如何改变生存？</span></h1><p>选择治理机制，观察有限食物与水源下的居民行动。</p></div><div className="run-id">RUN #{String(sim.runId).padStart(4,'0')} <span>SEED {sim.seed}</span></div></div>
        <div className="stats compact-stats"><div className="stat"><div className="stat-icon teal"><Users size={18}/></div><div><small>存活居民</small><strong>{alive}<span> / {sim.config.population} 人</span></strong></div></div><div className="stat"><div className="stat-icon lime"><Leaf size={18}/></div><div><small>可用食物</small><strong>{pretty(food)}<span> 单位</span></strong></div></div><div className="stat"><div className="stat-icon blue"><Droplets size={18}/></div><div><small>可用水源</small><strong>{pretty(water)}<span> 单位</span></strong></div></div><div className="stat"><div className="stat-icon purple"><Activity size={18}/></div><div><small>平均生命</small><strong>{Math.round(health)}<span> / 100</span></strong></div></div></div>
        <div className="workspace compact-workspace"><div className={'world-card world-stage'+(fullscreen?' fullscreen-fallback':'')} ref={fullRef}>
          <div className="card-heading"><div><span className="panel-label">WORLD VIEW</span><h2>岛屿全景 <small>24 × 24 m</small></h2></div><div className="world-tools"><span className={'status '+(playing?'running':'')}>{status}</span><button className="fullscreen-button" onClick={toggleFullscreen}>{fullscreen?<><Minimize size={15}/> 退出全屏</>:<><Expand size={15}/> 全屏观察</>}</button></div></div>
          {sim.drought&&<div className="drought">☀ 旱灾进行中 · 资源再生下降</div>}
          <div className="canvas-wrap"><Island s={sim} selected={selected} onSelect={setSelected}/><div className="map-note"><span className="map-dot food"/> 食物 <span className="map-dot water"/> 水源 <span className="map-dot person"/> 居民</div></div>
          <div className="world-footer"><span>快照 SEQ {sim.seq} · 拖动旋转 / 滚轮缩放</span><span>点击小球查看居民</span></div>
          <div className="fullscreen-hud"><div className="hud-title"><span className="green-dot"/> {status} · {fmt(sim.time)} / {fmt(total)} <small>演示数据</small></div><div className="hud-grid"><span>居民 <b>{alive}/{sim.config.population}</b></span><span>食物 <b>{pretty(food)}</b></span><span>饮水 <b>{pretty(water)}</b></span><span>平均生命 <b>{Math.round(health)}</b></span></div><div className="hud-rule">{modeTitle} · {sim.mode==='none'?'自由采集':`配额 ${sim.quota}/10 秒`}{sim.drought?' · 旱灾中':''}</div>{agent&&<div className="hud-agent"><i style={{background:colors[agent.personality]}}/> {agent.name} · {agent.personality} · {agent.action}</div>}<div className="hud-controls"><button onClick={()=>setPlaying(v=>sim.time>=total||allDead?false:!v)} disabled={sim.time>=total||allDead}>{playing?'暂停':'开始 / 继续'}</button><button onClick={async()=>{if(document.fullscreenElement) await document.exitFullscreen(); else setFullscreen(false); setGuide('intro');}}>说明</button><button onClick={toggleFullscreen}>退出全屏</button></div></div>
        </div><aside className="inspector compact-inspector"><div className="tabs"><button className={panel==='resident'?'active':''} onClick={()=>setPanel('resident')}>居民档案</button><button className={panel==='events'?'active':''} onClick={()=>setPanel('events')}>事件/模型互动 {sim.events.length}</button></div>{panel==='resident'&&agent?<div className="profile"><div className="profile-top"><div className="profile-avatar" style={{background:colors[agent.personality]}}>{agent.name.slice(0,1)}</div><div><small>RESIDENT #{String(agent.id).padStart(2,'0')}</small><h3>{agent.name}</h3><span className="trait" style={{color:colors[agent.personality]}}>{agent.personality}型</span></div></div><div className="profile-section"><label>当前行动</label><div className="action"><span className="pulse"/>{agent.action}</div></div><div className="profile-section"><div className="meter-label"><span>生命值</span><b>{Math.round(agent.health)} / 100</b></div><div className="meter"><i style={{width:`${agent.health}%`,background:'#56c6aa'}}/></div><div className="meter-label"><span>体力</span><b>{Math.round(agent.energy)} / 80</b></div><div className="meter"><i style={{width:`${agent.energy/80*100}%`,background:'#7c9ce9'}}/></div></div><div className="profile-section"><label>随身库存</label><div className="inventory"><div><Leaf size={16}/><span>食物</span><b>{pretty(agent.food)}</b></div><div><Droplets size={16}/><span>饮水</span><b>{pretty(agent.water)}</b></div></div></div><div className="profile-section"><label>社会关系</label><div className="alliance">{agent.alliance||'暂无联盟'}</div></div><button className="profile-help" onClick={()=>setGuide('traits')}>查看四类角色特点 →</button></div>:panel==='events'?<div className="events"><div className="model-disclaimer">模型互动：当前仅显示演示事件，未接入真实 LLM。联调后在此显示提案、投票、响应和失败记录。</div>{sim.events.map(e=><div className="event" key={e.id}><div className={'event-marker '+e.type}/><div><time>{fmt(e.time)} · {e.type==='crisis'?'环境事件':e.type==='rule'?'规则变动':e.type==='harvest'?'资源采集':e.type==='death'?'生存事件':e.type==='model'?'模型互动':'系统消息'}</time><p>{e.text}</p></div></div>)}</div>:<div className="empty">点击地图中的居民查看详情</div>}</aside></div>
        <div className="compact-footer"><span><b>当前规则：{modeTitle}</b> · {sim.mode==='none'?'自由采集':`每 10 秒配额 ${sim.quota} 单位`} · 压力 {sim.config.pressure}×</span><span>旱灾 {sim.time<sim.config.droughtStart?`${fmt(sim.config.droughtStart-sim.time)} 后开始`:sim.time<sim.config.droughtStart+sim.config.droughtDuration?'进行中':'已结束'} · 本地模拟，非实验结论</span></div>
      </div>
    {notice&&<div className="overlay outcome-overlay" onClick={()=>setNotice(null)}><div className="dialog outcome-dialog" role="dialog" aria-modal="true" aria-label="模拟结果提示" onClick={e=>e.stopPropagation()}><h2>{notice==='extinction'?'全部居民已死亡':'模拟时间已结束'}</h2><p>当前 {fmt(sim.time)} / {fmt(total)}，存活 {alive}/{sim.config.population} 人。主模拟已暂停，演示数据不代表正式实验结论。</p>{notice==='extinction'&&<p>是否终止本轮观察？保留现场可使用独立回看；若终止，可重置或返回入口调整参数。</p>}<div className="dialog-actions"><button onClick={()=>{setNotice(null);setReviewIndex(Math.max(0,historyRef.current.length-1));setReview(true);}}>保留并回看</button><button onClick={()=>{setNotice(null);reset();}}>{notice==='extinction'?'终止并重置':'重新运行'}</button><button onClick={()=>setNotice(null)}>关闭提示</button></div></div></div>}
    {review&&<div className="review-backdrop" onClick={()=>setReview(false)}><div className="review-dialog" role="dialog" aria-modal="true" aria-label="独立回看窗口" onClick={e=>e.stopPropagation()}><div className="review-head"><div><b>独立回看 · {fmt(reviewSnapshot.time)}</b><small>记录约每 1 模拟秒一次；仅查看，不改变主模拟</small></div><button onClick={()=>setReview(false)} aria-label="关闭回看"><X size={18}/></button></div><div className="review-body"><div className="review-map"><Island s={reviewSnapshot} selected={selected} onSelect={setSelected}/></div><div className="review-summary"><p>RUN #{String(reviewSnapshot.runId).padStart(4,'0')} · {modes.find(m=>m.id===reviewSnapshot.mode)?.title}</p><p>存活 {reviewSnapshot.agents.filter(a=>a.health>0).length}/{reviewSnapshot.config.population}</p><p>食物 {pretty(reviewSnapshot.nodes.filter(n=>n.type==='food').reduce((v,n)=>v+n.amount,0))} · 水源 {pretty(reviewSnapshot.nodes.filter(n=>n.type==='water').reduce((v,n)=>v+n.amount,0))}</p><p>最近事件：{reviewSnapshot.events[0]?.text??'暂无'}</p></div></div><div className="review-controls"><input type="range" min="0" max={Math.max(0,history.length-1)} value={Math.min(reviewIndex,history.length-1)} onChange={e=>setReviewIndex(Number(e.target.value))} aria-label="回看进度"/><span>{fmt(reviewSnapshot.time)} / {fmt(sim.time)} · {history.length} 帧</span></div></div></div>}
    {guide&&<div className="overlay" onClick={()=>setGuide(null)}><div className="dialog guide-dialog" role="dialog" aria-modal="true" aria-label="项目说明与角色特点" onClick={e=>e.stopPropagation()}><div className="guide-header"><h2>了解硅基文明</h2><button onClick={()=>setGuide(null)} aria-label="关闭说明"><X size={20}/></button></div><div className="guide-tabs"><button className={guide==='intro'?'active':''} onClick={()=>setGuide('intro')}>项目与操作</button><button className={guide==='traits'?'active':''} onClick={()=>setGuide('traits')}>角色身份特点</button></div>{guide==='intro'?<div className="guide-content"><h3>研究什么？</h3><p>比较无规则、固定配额、阈值调节与协商调节，观察有限资源和旱灾下居民的生存与分配。正式研究应由后端批量实验、资源账本和多种子指标验证。</p><h3>如何操作？</h3><p>在左侧选治理机制或设置种子（切换规则会重置），点击开始/暂停并调节速度；点击小球查看居民，拖动地图旋转、滚轮缩放；点击「全屏观察」获得沉浸视角，左上角保留实时情况。</p><h3>当前版本边界</h3><p><b>这是独立前端演示，不是真实实验引擎。</b>协商为模拟议事，不会调用 LLM；动物、战斗、真实联盟投票、账本与统计回放需等团队后端联调。</p></div>:<div className="guide-content"><p>四类身份是正式方案中的设计方向。当前演示只用颜色区分身份，不宣称实现完整性格行为。</p><div className="trait-list">{traits.map(t=><div className="trait-item" key={t.name}><span style={{background:t.color}}/><div><b>{t.name}</b><p>{t.text}</p></div></div>)}</div></div>}</div></div>}
  </DashboardLayout>;
}
export default Dashboard;
