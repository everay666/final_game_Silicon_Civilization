import { useEffect, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import { Activity, ArrowDownToLine, BookOpen, Droplets, Expand, Leaf, Minimize, Pause, Play, RotateCcw, Users, X, History, Sparkles, Zap } from 'lucide-react';
import { createSimulation, gini, Mode, personalities, Personality, SimulationConfig, Snapshot, stepSimulation, validateConfig } from './simulation';
import { DemoWorldView } from './DemoWorldView';
import { TourOverlay, buildTourSteps } from './tour';
import type { TourStep } from './tour';
import './style.css';
import './compact.css';
import './tour.css';

const modes: { id: Mode; title: string; detail: string; description: string }[] = [
  { id: 'none', title: '无规则', detail: '各自争夺 → 群体崩溃', description: '没有任何采集限制：居民自由采集，自私者囤积、抢夺甚至袭击他人，公平者吃亏。公共资源被过度消耗，最终物资枯竭、几乎全员死亡。' },
  { id: 'fixed', title: '固定配额', detail: '僵化不变 → 群体崩溃', description: '每人每 10 秒采集上限固定为 4 单位，永远不变。旱灾来临时配额无法下调，消耗仍高于再生，资源耗尽、群体崩坏。' },
  { id: 'threshold', title: '阈值调节', detail: '被动调额 → 群体崩溃', description: '代码按资源存量阈值自动调整配额，但只在资源已经下降后才被动响应，节奏滞后、力度不足，仍难逃崩溃。' },
];
const balancedRoles = (population:number): Record<Personality,number> => Object.fromEntries(personalities.map((p,i)=>[p,Math.floor(population/4)+(i<population%4?1:0)])) as Record<Personality,number>;
const traits = [
  { name: '自私', color: '#ef8a74', text: '优先满足自身食物与水需求，资源紧缺时更倾向狩猎与囤积，可能超额采集。' },
  { name: '慷慨', color: '#7bc7a4', text: '有安全储备后倾向把资源分给缺乏的同伴，但不会让自己陷入短缺。' },
  { name: '公平', color: '#78aefa', text: '倾向遵守配额、支持均衡分配，资源紧张时克制采集、优先让出。' },
  { name: '惩罚者', color: '#d7a6ed', text: '关注违约与超额采集，愿意为举报和制裁付出成本，有证据才执法。' },
];
const colors: Record<string,string> = Object.fromEntries(traits.map(t => [t.name,t.color]));
const fmt = (t: number) => `${String(Math.floor(t / 60)).padStart(2,'0')}:${String(Math.floor(t % 60)).padStart(2,'0')}`;
const pretty = (n: number) => n.toFixed(1);

// Shared visual shell only. Live backend code never instantiates the demo simulation.
export function DashboardLayout({ sidebar, children, className = '' }: { sidebar: ReactNode; children: ReactNode; className?: string }) {
  return <div className={`app compact-app ${className}`}><aside className="sidebar compact-sidebar"><div className="brand"><div className="brand-icon">◇</div><div><strong>SILICON CIVILIZATION</strong><span>硅基文明 · 治理实验台</span></div></div>{sidebar}</aside><main className="main compact-main">{children}</main></div>;
}
function Dashboard({initialConfig,onHome,autoTour=false,onTourConsumed,onSwitchToLive}:{initialConfig:SimulationConfig;onHome:()=>void;autoTour?:boolean;onTourConsumed?:()=>void;onSwitchToLive?:()=>void}) {
  const [sim,setSim] = useState(() => createSimulation(initialConfig.seed,initialConfig.mode,1,initialConfig));
  const [playing,setPlaying] = useState(false);
  const [speed,setSpeed] = useState(1);
  const [selected,setSelected] = useState<number|null>(1);
  const [seed,setSeed] = useState(String(initialConfig.seed));
  const [cfg,setCfg] = useState<SimulationConfig>(() => ({...initialConfig, roles:{...initialConfig.roles}}));
  const [notice,setNotice] = useState<'extinction'|'finished'|null>(null);
  const [review,setReview] = useState(false);
  const [reviewIndex,setReviewIndex] = useState(0);
  const historyRef = useRef<Snapshot[]>([]);
  const [panel,setPanel] = useState<'resident'|'events'>('resident');
  const [guide,setGuide] = useState<'intro'|'traits'|null>(null);
  const [tour,setTour] = useState<TourStep[]|null>(null);
  const [tourIndex,setTourIndex] = useState(0);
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
  useEffect(() => { if (!tour) return; const escape = (e:KeyboardEvent) => { if(e.key==='Escape') setTour(null); }; window.addEventListener('keydown',escape); return () => window.removeEventListener('keydown',escape); },[tour]);
  function openTour(){ setPlaying(false); setGuide(null); setTour(buildTourSteps(simRef.current.agents)); setTourIndex(0); }
  useEffect(() => { if (autoTour) { setPlaying(false); setGuide(null); setTour(buildTourSteps(simRef.current.agents)); setTourIndex(0); onTourConsumed?.(); } },[autoTour]);
  function reset(mode=simRef.current.mode) { const nextSeed=Number(seed); if(!Number.isSafeInteger(nextSeed)||nextSeed<1||nextSeed>999999999){window.alert('随机种子须为 1～999999999 的整数');return;} setPlaying(false); setNotice(null); setReview(false); historyRef.current=[]; setSim(createSimulation(nextSeed,mode,simRef.current.runId+1,{...simRef.current.config,seed:nextSeed,mode})); setSelected(1); }
  function updateCfg(field:Exclude<keyof SimulationConfig,'roles'>,value:string){ setCfg(c => ({...c, [field]: Number(value)})); }
  function setCfgPopulation(value:string){ const p=Number(value); setCfg(c => ({...c, population:p, roles: Number.isInteger(p)&&p>=2&&p<=36 ? balancedRoles(p) : c.roles})); }
  function setCfgRole(kind:Personality,value:string){ setCfg(c => ({...c, roles:{...c.roles, [kind]: Number(value)}})); }
  function applyConfig(){ const problem=validateConfig(cfg); if(problem){window.alert(problem);return;} setSeed(String(cfg.seed)); setPlaying(false); setNotice(null); setReview(false); historyRef.current=[]; setSim(createSimulation(cfg.seed,cfg.mode,simRef.current.runId+1,{...cfg,roles:{...cfg.roles}})); setSelected(1); }
  async function toggleFullscreen() { if (document.fullscreenElement) { await document.exitFullscreen(); return; } if (fullscreen) { setFullscreen(false); return; } try { await fullRef.current?.requestFullscreen(); } catch { setFullscreen(true); } }
  function download() { const blob=new Blob([JSON.stringify({notice:'演示模拟数据，非研究实验结果',snapshot:sim},null,2)],{type:'application/json'}); const url=URL.createObjectURL(blob); const link=document.createElement('a'); link.href=url; link.download=`silicon-demo-${sim.seed}-${sim.runId}.json`; link.click(); setTimeout(()=>URL.revokeObjectURL(url),1000); }
  const agent = sim.agents.find(a => a.id===selected);
  const alive = sim.agents.filter(a => a.health>0).length;
  const animalsAlive = sim.animals.filter(a => a.alive).length;
  const food = sim.nodes.filter(n=>n.type==='food').reduce((sum,n)=>sum+n.amount,0);
  const water = sim.nodes.filter(n=>n.type==='water').reduce((sum,n)=>sum+n.amount,0);
  const health = sim.agents.reduce((sum,a)=>sum+a.health,0)/sim.agents.length;
  const aliveList = sim.agents.filter(a => a.health>0);
  const giniFood = gini(aliveList.map(a => a.food));
  const giniWater = gini(aliveList.map(a => a.water));
  const total = sim.config.duration;
  const allDead = alive === 0;
  const history = historyRef.current;
  const reviewSnapshot = history[Math.min(reviewIndex,history.length-1)] ?? sim;
  const modeTitle = modes.find(m=>m.id===sim.mode)?.title;
  const status = allDead?'全员死亡':sim.time>=total?'已结束':playing?'运行中':sim.time===0?'待开始':'已暂停';
  return <><DashboardLayout sidebar={<><div className="sidebar-inner">
        <div className="section-caption">实验控制 <span>DEMO</span></div>
        <label className="field-label" htmlFor="seed">随机种子 <span>SEED</span></label><input id="seed" type="number" value={seed} onChange={e=>setSeed(e.target.value)} disabled={playing}/>
        <div className="hint">修改种子后点击重置生效</div>
        <div className="field-label mode-title">治理机制 <span>RULE MODE</span></div>
        <div className="mode-list" data-tour-id="mode-list">{modes.map(m=><button key={m.id} type="button" title={m.description} className={'mode '+(sim.mode===m.id?'active':'')} onClick={()=>reset(m.id)} aria-label={`切换至${m.title}并重置模拟`}><span className="radio"/><span><b>{m.title}</b><small>{m.detail}</small></span></button>)}</div>
        <div className="time-card" data-tour-id="time-card"><span>模拟时间 · {status}</span><strong>{fmt(sim.time)} <small>/ {fmt(total)}</small></strong><div className="progress"><i style={{width:`${sim.time/total*100}%`}}/></div></div>
        <div className="controls" data-tour-id="controls"><button className="primary" data-tour-id="start-button" onClick={()=>setPlaying(v=>sim.time>=total||allDead?false:!v)} disabled={sim.time>=total||allDead}>{playing?<><Pause size={16}/> 暂停</>:<><Play size={16}/> {sim.time>0?'继续':'开始'}</>}</button><button className="icon-button" onClick={()=>reset()} aria-label="重置场景" title="重置场景"><RotateCcw size={17}/></button></div>
        <div className="speed"><span>速度</span><div>{[.5,1,2,4,8].map(v=><button key={v} className={speed===v?'selected':''} onClick={()=>setSpeed(v)}>{v}×</button>)}</div></div>
        <details className="params-panel"><summary>参数调试 <small>PARAMS</small></summary><div className="params-grid"><label>模拟时长(秒)<input type="number" min="120" max="3600" value={cfg.duration} onChange={e=>updateCfg('duration',e.target.value)}/></label><label>消耗压力<input type="number" step="0.1" min="0.5" max="2" value={cfg.pressure} onChange={e=>updateCfg('pressure',e.target.value)}/></label><label>初始资源比<input type="number" step="0.1" min="0.5" max="1" value={cfg.initialResources} onChange={e=>updateCfg('initialResources',e.target.value)}/></label><label>再生倍率<input type="number" step="0.1" min="0.5" max="1.5" value={cfg.regeneration} onChange={e=>updateCfg('regeneration',e.target.value)}/></label><label>旱灾开始(秒)<input type="number" min="0" value={cfg.droughtStart} onChange={e=>updateCfg('droughtStart',e.target.value)}/></label><label>旱灾持续(秒)<input type="number" min="0" value={cfg.droughtDuration} onChange={e=>updateCfg('droughtDuration',e.target.value)}/></label></div><div className="params-grid"><label>居民数量<input type="number" min="2" max="36" value={cfg.population} onChange={e=>setCfgPopulation(e.target.value)}/></label>{personalities.map(kind=><label key={kind}>{kind}<input type="number" min="0" max="36" value={cfg.roles[kind]} onChange={e=>setCfgRole(kind,e.target.value)}/></label>)}</div><button className="primary" onClick={applyConfig}>应用参数并重置</button></details>
        <div className="sidebar-links" data-tour-id="sidebar-links"><button className="tour-entry" onClick={openTour}><Sparkles size={15}/> 新手教程（分步讲解）</button><button onClick={()=>setGuide('intro')}><BookOpen size={15}/> 项目介绍 / 操作说明</button><button onClick={()=>setGuide('traits')}><Users size={15}/> 角色身份与特点</button><button onClick={()=>{setReviewIndex(Math.max(0,historyRef.current.length-1));setReview(true);}}><History size={15}/> 独立回看窗口</button><button onClick={download}><ArrowDownToLine size={15}/> 导出演示快照</button>{onSwitchToLive&&<button className="tour-entry" onClick={onSwitchToLive}><Zap size={15}/> 切换真实联机（LLM）</button>}<button onClick={onHome}>回到主页</button></div>
      </div><div className="sidebar-footer"><span className="green-dot"/> 本地仿真引擎 <span className="version">LIVE</span></div>
    </>}><header className="topbar compact-topbar"><div className="breadcrumb">硅基文明 <span>/</span> <b>岛屿观察</b></div><div className="top-actions"><span className="demo-badge">实时仿真 · 规则对照</span><button className="top-guide" onClick={openTour}><Sparkles size={15}/> 新手教程</button><button className="top-guide" onClick={()=>setGuide('intro')}><BookOpen size={15}/> 说明</button></div></header>
      <div className="content compact-content"><div className="compact-heading" data-tour-id="heading"><div><h1>岛屿观察 <span>· 规则如何改变生存？</span></h1><p>选择治理机制，观察有限食物与水源下的居民行动。</p></div><div className="run-id">RUN #{String(sim.runId).padStart(4,'0')} <span>SEED {sim.seed}</span></div></div>
        <div className="stats compact-stats" data-tour-id="stats"><div className="stat"><div className="stat-icon teal"><Users size={18}/></div><div><small>存活居民</small><strong>{alive}<span> / {sim.config.population} 人</span></strong></div></div><div className="stat"><div className="stat-icon lime"><Leaf size={18}/></div><div><small>可用食物</small><strong>{pretty(food)}<span> 单位</span></strong></div></div><div className="stat"><div className="stat-icon blue"><Droplets size={18}/></div><div><small>可用水源</small><strong>{pretty(water)}<span> 单位</span></strong></div></div><div className="stat"><div className="stat-icon purple"><Activity size={18}/></div><div><small>平均生命</small><strong>{Math.round(health)}<span> / 100</span></strong></div></div></div>
        <div className="metrics-bar"><span>存活人秒 <b>{Math.round(sim.personSeconds)}</b></span><span>基尼系数 · 食物 <b>{giniFood.toFixed(2)}</b></span><span>基尼系数 · 水 <b>{giniWater.toFixed(2)}</b></span><span>违规 <b>{sim.violations}</b></span><span>分享 <b>{sim.shares}</b></span><span>抢夺 <b>{sim.robs}</b></span><span>冲突 <b>{sim.fights}</b></span></div>
        <div className="workspace compact-workspace"><div className={'world-card world-stage'+(fullscreen?' fullscreen-fallback':'')} ref={fullRef}>
          <div className="card-heading"><div><span className="panel-label">WORLD VIEW</span><h2>岛屿全景 <small>24 × 24 m</small></h2></div><div className="world-tools"><span className={'status '+(playing?'running':'')}>{status}</span><button className="fullscreen-button" onClick={toggleFullscreen}>{fullscreen?<><Minimize size={15}/> 退出全屏</>:<><Expand size={15}/> 全屏观察</>}</button></div></div>
          {sim.drought&&<div className="drought">☀ 旱灾进行中 · 资源再生下降</div>}
          <div className="canvas-wrap" data-tour-id="world-view"><DemoWorldView snapshot={sim} selected={selected} onSelect={setSelected}/></div>
          <div className="world-footer"><span>快照 SEQ {sim.seq} · 二维俯视视图</span><span>点击小球查看居民</span></div>
          <div className="fullscreen-hud"><div className="hud-title"><span className="green-dot"/> {status} · {fmt(sim.time)} / {fmt(total)} <small>实时仿真</small></div><div className="hud-grid"><span>居民 <b>{alive}/{sim.config.population}</b></span><span>食物 <b>{pretty(food)}</b></span><span>饮水 <b>{pretty(water)}</b></span><span>平均生命 <b>{Math.round(health)}</b></span></div><div className="hud-rule">{modeTitle} · {sim.mode==='none'?'自由采集':`配额 ${sim.quota}/10 秒`}{sim.drought?' · 旱灾中':''}</div>{agent&&<div className="hud-agent"><i style={{background:colors[agent.personality]}}/> {agent.name} · {agent.personality} · {agent.action}</div>}<div className="hud-controls"><button onClick={()=>setPlaying(v=>sim.time>=total||allDead?false:!v)} disabled={sim.time>=total||allDead}>{playing?'暂停':'开始 / 继续'}</button><button onClick={async()=>{if(document.fullscreenElement) await document.exitFullscreen(); else setFullscreen(false); setGuide('intro');}}>说明</button><button onClick={toggleFullscreen}>退出全屏</button></div></div>
        </div><aside className="inspector compact-inspector" data-tour-id="inspector"><div className="tabs"><button className={panel==='resident'?'active':''} onClick={()=>setPanel('resident')}>居民档案</button><button className={panel==='events'?'active':''} onClick={()=>setPanel('events')}>事件/模型互动 {sim.events.length}</button></div>{panel==='resident'&&agent?<div className="profile"><div className="profile-top"><div className="profile-avatar" style={{background:colors[agent.personality]}}>{agent.name.slice(0,1)}</div><div><small>RESIDENT #{String(agent.id).padStart(2,'0')}</small><h3>{agent.name}</h3><span className="trait" style={{color:colors[agent.personality]}}>{agent.personality}型</span></div></div><div className="profile-section"><label>当前行动</label><div className="action"><span className="pulse"/>{agent.action}</div></div><div className="profile-section"><div className="meter-label"><span>生命值</span><b>{Math.round(agent.health)} / 100</b></div><div className="meter"><i style={{width:`${agent.health}%`,background:'#56c6aa'}}/></div><div className="meter-label"><span>体力</span><b>{Math.round(agent.energy)} / 80</b></div><div className="meter"><i style={{width:`${agent.energy/80*100}%`,background:'#7c9ce9'}}/></div></div><div className="profile-section"><label>随身库存</label><div className="inventory"><div><Leaf size={16}/><span>食物</span><b>{pretty(agent.food)}</b></div><div><Droplets size={16}/><span>饮水</span><b>{pretty(agent.water)}</b></div></div></div><div className="profile-section"><label>社会关系</label><div className="alliance">{agent.alliance||'暂无联盟'}</div></div><button className="profile-help" onClick={()=>setGuide('traits')}>查看四类角色特点 →</button></div>:panel==='events'?<div className="events"><div className="model-disclaimer">事件流：记录采集、取水、狩猎、议事、旱灾与死亡等关键事件。</div>{sim.events.map(e=><div className="event" key={e.id}><div className={'event-marker '+e.type}/><div><time>{fmt(e.time)} · {e.type==='crisis'?'环境事件':e.type==='rule'?'规则变动':e.type==='harvest'?'资源采集':e.type==='hunt'?'狩猎':e.type==='death'?'生存事件':e.type==='model'?'模型互动':'系统消息'}</time><p>{e.text}</p></div></div>)}</div>:<div className="empty">点击地图中的居民查看详情</div>}</aside></div>
        <div className="compact-footer"><span><b>当前规则：{modeTitle}</b> · {sim.mode==='none'?'自由采集':`每 10 秒配额 ${sim.quota} 单位`} · 压力 {sim.config.pressure}×</span><span>动物 {animalsAlive}/{sim.animals.length} · 旱灾 {sim.time<sim.config.droughtStart?`${fmt(sim.config.droughtStart-sim.time)} 后开始`:sim.time<sim.config.droughtStart+sim.config.droughtDuration?'进行中':'已结束'}</span></div>
      </div>
    {notice&&<div className="overlay outcome-overlay" onClick={()=>setNotice(null)}><div className="dialog outcome-dialog" role="dialog" aria-modal="true" aria-label="模拟结果提示" onClick={e=>e.stopPropagation()}><h2>{notice==='extinction'?'全部居民已死亡':'模拟时间已结束'}</h2><p>当前 {fmt(sim.time)} / {fmt(total)}，存活 {alive}/{sim.config.population} 人。主模拟已暂停，可保留现场回看或重置重跑。</p>{notice==='extinction'&&<p>是否终止本轮观察？保留现场可使用独立回看；若终止，可重置或返回入口调整参数。</p>}<div className="dialog-actions"><button onClick={()=>{setNotice(null);setReviewIndex(Math.max(0,historyRef.current.length-1));setReview(true);}}>保留并回看</button><button onClick={()=>{setNotice(null);reset();}}>{notice==='extinction'?'终止并重置':'重新运行'}</button><button onClick={()=>setNotice(null)}>关闭提示</button></div></div></div>}
    {review&&<div className="review-backdrop" onClick={()=>setReview(false)}><div className="review-dialog" role="dialog" aria-modal="true" aria-label="独立回看窗口" onClick={e=>e.stopPropagation()}><div className="review-head"><div><b>独立回看 · {fmt(reviewSnapshot.time)}</b><small>记录约每 1 模拟秒一次；仅查看，不改变主模拟</small></div><button onClick={()=>setReview(false)} aria-label="关闭回看"><X size={18}/></button></div><div className="review-body"><div className="review-map"><DemoWorldView snapshot={reviewSnapshot} selected={selected} onSelect={setSelected}/></div><div className="review-summary"><p>RUN #{String(reviewSnapshot.runId).padStart(4,'0')} · {modes.find(m=>m.id===reviewSnapshot.mode)?.title}</p><p>存活 {reviewSnapshot.agents.filter(a=>a.health>0).length}/{reviewSnapshot.config.population}</p><p>食物 {pretty(reviewSnapshot.nodes.filter(n=>n.type==='food').reduce((v,n)=>v+n.amount,0))} · 水源 {pretty(reviewSnapshot.nodes.filter(n=>n.type==='water').reduce((v,n)=>v+n.amount,0))}</p><p>最近事件：{reviewSnapshot.events[0]?.text??'暂无'}</p></div></div><div className="review-controls"><input type="range" min="0" max={Math.max(0,history.length-1)} value={Math.min(reviewIndex,history.length-1)} onChange={e=>setReviewIndex(Number(e.target.value))} aria-label="回看进度"/><span>{fmt(reviewSnapshot.time)} / {fmt(sim.time)} · {history.length} 帧</span></div></div></div>}
    {guide&&<div className="overlay" onClick={()=>setGuide(null)}><div className="dialog guide-dialog" role="dialog" aria-modal="true" aria-label="项目说明与角色特点" onClick={e=>e.stopPropagation()}><div className="guide-header"><h2>了解硅基文明</h2><button onClick={()=>setGuide(null)} aria-label="关闭说明"><X size={20}/></button></div><div className="guide-tabs"><button className={guide==='intro'?'active':''} onClick={()=>setGuide('intro')}>项目与操作</button><button className={guide==='traits'?'active':''} onClick={()=>setGuide('traits')}>角色身份特点</button></div>{guide==='intro'?<div className="guide-content"><h3>研究什么？</h3><p>比较无规则、固定配额、阈值调节与协商投票（可接 LLM），观察有限资源和旱灾下居民的生存与分配。前三者容易因物资枯竭而崩溃，协商投票通过周期投票形成有效治理。</p><h3>如何操作？</h3><p>在左侧选治理机制或设置种子（切换规则会重置），点击开始/暂停并调节速度；点击二维地图中的小球查看居民，点击「全屏观察」获得沉浸视角。推荐先点「新手教程」按步骤了解每个部分。</p><h3>当前能力</h3><p>已实现：野果丛/水池采集、草食动物与狩猎（击杀掉落食物与水）、旱灾削减野果/水源/动物、四组规则对照（无规则/固定配额/阈值调节/协商投票）与事件记录。</p></div>:<div className="guide-content"><p>四类性格影响居民的选择：自私优先囤积与狩猎、慷慨倾向分享、公平克制采集、惩罚者监督违约。</p><div className="trait-list">{traits.map(t=><div className="trait-item" key={t.name}><span style={{background:t.color}}/><div><b>{t.name}</b><p>{t.text}</p></div></div>)}</div></div>}</div></div>}
  </DashboardLayout>{tour && <TourOverlay steps={tour} index={tourIndex} onIndex={setTourIndex} onClose={()=>setTour(null)}/>}</>;
}
export default Dashboard;
