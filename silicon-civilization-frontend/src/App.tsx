import { useState } from 'react';
import Dashboard from './Dashboard';
import LiveDashboard from './backend/LiveDashboard';
import { createRun, currentSnapshot } from './backend/client';
import { defaultRunSettings } from './backend/dto';
import type { BackendSnapshot, RunSettings } from './backend/dto';
import './backend/backend.css';
import { defaultConfig, SimulationConfig, validateConfig } from './simulation';
import { EntrySetup } from './EntrySetup';
import './style.css';
import './compact.css';
import './entry.css';
import './roles.css';
import './ui-polish.css';
import './setup-entry.css';

export default function App(){
  const [page,setPage]=useState<'entry'|'dashboard'>('entry');
  const [help,setHelp]=useState(false);
  const [welcome,setWelcome]=useState(false);
  const [active,setActive]=useState<SimulationConfig>(()=>({...defaultConfig,roles:{...defaultConfig.roles}}));
  const [draft,setDraft]=useState<SimulationConfig>(()=>({...defaultConfig,roles:{...defaultConfig.roles}}));
  const [setup,setSetup]=useState(false);
  const [setupKind,setSetupKind]=useState<'demo'|'backend'>('demo');
  const [setupError,setSetupError]=useState('');
  const [transport,setTransport]=useState<'demo'|'backend'>('demo');
  const [liveSettings,setLiveSettings]=useState<RunSettings>(()=>({...defaultRunSettings,roles:{...defaultRunSettings.roles}}));
  const [liveSnapshot,setLiveSnapshot]=useState<BackendSnapshot|null>(null);
  const [connecting,setConnecting]=useState(false);
  const [launchTour,setLaunchTour]=useState(false);

  async function launchBackend(settings:RunSettings=liveSettings,create=true){
    if(connecting)return;setConnecting(true);setSetupError('');
    try{const snapshot=create?await createRun(settings):await currentSnapshot();setLiveSnapshot(snapshot);setTransport('backend');setSetup(false);setPage('dashboard');}
    catch(cause){setSetupError(`真实联机失败：${String(cause)}。请确认后端在 8765 运行。`);}
    finally{setConnecting(false);}
  }
  function launchDemo(){ const problem=validateConfig(draft);if(problem){setSetupError(problem);return;}setActive({...draft,roles:{...draft.roles}});setSetupError('');setTransport('demo');setSetup(false);setWelcome(true);setPage('dashboard'); }
  function enter(){setSetupError('');setSetup(true);}

  if(page==='dashboard'&&transport==='backend'&&liveSnapshot)return <LiveDashboard initialSnapshot={liveSnapshot} initialSettings={liveSettings} onHome={()=>{setPage('entry');setSetup(false);}} onSwitchToDemo={()=>{setTransport('demo');setLiveSnapshot(null);setWelcome(false);}}/>;
  if(page==='dashboard')return <><Dashboard key={`${active.seed}-${active.mode}-${active.population}-${Object.values(active.roles).join('-')}-${active.duration}-${active.pressure}-${active.initialResources}-${active.regeneration}-${active.droughtStart}-${active.droughtDuration}`} initialConfig={active} onHome={()=>{setPage('entry');setSetup(false);}} autoTour={launchTour} onTourConsumed={()=>setLaunchTour(false)} onSwitchToLive={()=>{setWelcome(false);setPage('entry');setSetupKind('backend');setSetupError('');setSetup(true);}}/>{welcome&&<div className="entry-overlay" onClick={()=>setWelcome(false)}><section className="entry-modal welcome-modal" role="dialog" aria-modal="true" aria-label="欢迎" onClick={e=>e.stopPropagation()}><div className="entry-modal-head"><div><small>WELCOME</small><h2>欢迎来到硅基文明</h2></div><button onClick={()=>setWelcome(false)} aria-label="关闭">×</button></div><p className="welcome-text">是否先进入新手教程，按步骤了解这座岛屿与实验？也可跳过教程，直接开始观察。</p><div className="welcome-actions"><button className="entry-primary" onClick={()=>{setWelcome(false);setLaunchTour(true);}}>进入新手教程</button><button onClick={()=>setWelcome(false)}>直接开始</button></div></section></div>}</>;

  return <div className="entry-page"><header><div className="entry-logo">◇ <span>SILICON CIVILIZATION<small>硅基文明 · 公共资源治理实验台</small></span></div><nav><button onClick={()=>setHelp(true)}>研究背景</button></nav></header><main className="entry-hero"><div className="entry-eyebrow">INTERACTIVE GOVERNANCE SANDBOX · REAL-TIME SIMULATION</div><h1>一个岛屿，<br/><em>四种治理方式。</em></h1><p>观察一群各怀私心的小人，在食物与水有限的荒岛上，能否靠「规则」活得下去、分得公平。</p><div className="entry-actions"><button className="entry-primary" onClick={enter}>进入工作台 →</button></div><div className="entry-note">本地仿真 + 真实后端联机（含 LLM 协商）</div></main><div className="entry-art"><div className="orbit orbit-a"/><div className="orbit orbit-b"/><div className="orb orb-one"/><div className="orb orb-two"/><div className="orb orb-three"/></div>
    {setup&&<EntrySetup kind={setupKind} onKindChange={kind=>{setSetupKind(kind);setSetupError('');}} demo={draft} onDemoChange={setDraft} live={liveSettings} onLiveChange={setLiveSettings} onDemoStart={launchDemo} onLiveStart={()=>{void launchBackend(liveSettings,true);}} busy={connecting} error={setupError} onClose={()=>{if(!connecting)setSetup(false);}}/>}
    {help&&<div className="entry-overlay" onClick={()=>setHelp(false)}><section className="entry-modal" role="dialog" aria-modal="true" aria-label="研究背景" onClick={e=>e.stopPropagation()}><div className="entry-modal-head"><div><small>RESEARCH BACKGROUND</small><h2>研究背景</h2></div><button onClick={()=>setHelp(false)} aria-label="关闭">×</button></div><div className="entry-help"><h3>研究定位</h3><p>硅基文明是一个「公共资源治理仿真沙盒」：在食物和水有限、还会闹旱灾的岛上，测出「规则」（采集配额制度）在资源稀缺与旱灾冲击下，究竟让群体多活了多少人秒、让分配公平了多少。</p><h3>核心研究问题</h3><p>局部规则（配额制度，从「无」到「固定」到「可修订」）如何影响异质群体的存续与公平？实验只改变「规则」这一个变量：无规则 → 固定配额 → 阈值调节 → 协商投票（可接 LLM）。</p><h3>对标工作</h3><p>唯一锚点是 GovSim（Cooperate or Collapse, NeurIPS 2024）：它证明没有制度、只靠沟通的 LLM 群体多数活不下去。本项目加入「性格差异 + 旱灾冲击 + 一套可被开会修改的配额规则」，看能否把「活不过去」的结果救回来。</p><h3>四类性格</h3><p>自私（优先囤积与狩猎、可能抢夺/违约）、慷慨（有储备后分享）、公平（遵守配额、支持均衡）、惩罚者（监督违约、有证据才制裁）。</p><h3>核心指标</h3><p>存活人秒（对时间的积分）+ 基尼系数（食物/水分列），并同时报告存活人数，避免「穷人死了所以更公平」的误读。</p><h3>结论形态</h3><p>一句话：有了能改的规则，这群人是不是真的活得更久、分得更公平；如果有，多出来的部分就是「规则」的价值。</p></div></section></div>}
  </div>;
}
