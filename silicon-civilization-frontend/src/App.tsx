import { useState } from 'react';
import Dashboard from './Dashboard';
import LiveDashboard from './backend/LiveDashboard';
import { RunSetup } from './backend/RunSetup';
import { createRun, currentSnapshot } from './backend/client';
import { defaultRunSettings } from './backend/dto';
import type { BackendSnapshot, RunSettings } from './backend/dto';
import './backend/backend.css';
import { defaultConfig, Mode, personalities, Personality, RoleCounts, SimulationConfig, validateConfig } from './simulation';
import './style.css';
import './compact.css';
import './entry.css';
import './roles.css';

const modes: {id:Mode;name:string}[]=[{id:'none',name:'无规则'},{id:'fixed',name:'固定配额'},{id:'threshold',name:'阈值自动调节'},{id:'council',name:'模拟协商调节'}];
const balancedRoles = (population:number): RoleCounts => Object.fromEntries(personalities.map((p,i)=>[p,Math.floor(population/4)+(i<population%4?1:0)])) as RoleCounts;
export default function App(){
  const [page,setPage]=useState<'entry'|'dashboard'>('entry');
  const [dialog,setDialog]=useState<'setup'|'help'|null>(null);
  const [config,setConfig]=useState<SimulationConfig>(()=>({...defaultConfig,roles:{...defaultConfig.roles}}));
  const [active,setActive]=useState<SimulationConfig>(()=>({...defaultConfig,roles:{...defaultConfig.roles}}));
  const [error,setError]=useState('');
  const [transport,setTransport]=useState<'demo'|'backend'>('demo');
  const [liveSettings,setLiveSettings]=useState<RunSettings>(()=>({...defaultRunSettings,roles:{...defaultRunSettings.roles}}));
  const [liveSnapshot,setLiveSnapshot]=useState<BackendSnapshot|null>(null);
  const [connecting,setConnecting]=useState(false);
  async function launchBackend(create=true){
    if(connecting)return;setConnecting(true);setError('');
    try{const snapshot=create?await createRun(liveSettings):await currentSnapshot();setLiveSnapshot(snapshot);setDialog(null);setPage('dashboard');}
    catch(cause){setError(`真实联机失败：${String(cause)}。没有切回演示；未自动重试。请确认原后端在 8765 运行及同源代理已配置。新局网络失败可先读取当前局确认。`);}
    finally{setConnecting(false);}
  }
  function update(field:Exclude<keyof SimulationConfig,'roles'>,value:string){setError('');setConfig(c=>{
    const number=field==='mode'?value:Number(value);
    if(field==='population'){const population=Number(value);return {...c,population,roles:Number.isInteger(population)&&population>=2&&population<=36?balancedRoles(population):c.roles};}
    return {...c,[field]:number};
  });}
  function setRole(kind:Personality,value:string){setError('');setConfig(c=>({...c,roles:{...c.roles,[kind]:Number(value)}}));}
  function launch(){const problem=validateConfig(config);if(problem){setError(problem);return;}setError('');setActive({...config,roles:{...config.roles}});setDialog(null);setPage('dashboard');}
  if(page==='dashboard'&&transport==='backend'&&liveSnapshot)return <LiveDashboard initialSnapshot={liveSnapshot} initialSettings={liveSettings} onHome={()=>{setPage('entry');setDialog('setup');}}/>;
  if(page==='dashboard')return <Dashboard key={`${active.seed}-${active.mode}-${active.population}-${personalities.map(p=>active.roles[p]).join('-')}-${active.duration}-${active.pressure}-${active.initialResources}-${active.regeneration}-${active.droughtStart}-${active.droughtDuration}`} initialConfig={active} onHome={()=>{setPage('entry');setDialog('setup');}}/>;
  const roleTotal=personalities.reduce((sum,p)=>sum+config.roles[p],0);
  return <div className="entry-page"><header><div className="entry-logo">◇ <span>SILICON CIVILIZATION<small>硅基文明 · 公共资源治理实验台</small></span></div><nav><button onClick={()=>setDialog('setup')}>入口</button><button onClick={()=>setDialog('help')}>说明</button></nav></header><main className="entry-hero"><div className="entry-eyebrow">INTERACTIVE GOVERNANCE SANDBOX · DEMO / LIVE MOCK</div><h1>一个岛屿，<br/><em>四种治理方式。</em></h1><p>设置居民配比、时间与资源条件，进入可暂停的岛屿观察台。比较规则之前，先把实验条件说清楚。</p><div className="entry-actions"><button className="entry-primary" onClick={()=>setDialog('setup')}>进入实验台 →</button><button onClick={()=>setDialog('help')}>阅读项目说明</button></div><div className="entry-note">可选原独立演示 / 真实后端手动 Mock 验收 · 均非正式实验、非 LLM · 不得作为研究结论</div></main><div className="entry-art"><div className="orbit orbit-a"/><div className="orbit orbit-b"/><div className="orb orb-one"/><div className="orb orb-two"/><div className="orb orb-three"/></div>
    {dialog&&<div className="entry-overlay" onClick={()=>setDialog(null)}><section className="entry-modal" role="dialog" aria-modal="true" aria-label={dialog==='setup'?'模拟参数设置':'项目说明'} onClick={e=>e.stopPropagation()}><div className="entry-modal-head"><div><small>{dialog==='setup'?'EXPERIMENT SETUP':'ABOUT THE PROJECT'}</small><h2>{dialog==='setup'?'设定本轮观察参数':'项目说明'}</h2></div><button onClick={()=>setDialog(null)} aria-label="关闭">×</button></div>{dialog==='setup'&&<div className="backend-transport"><button disabled={connecting} className={transport==='demo'?'active':''} onClick={()=>{setTransport('demo');setError('');}}>原独立演示（本地模拟）</button><button disabled={connecting} className={transport==='backend'?'active':''} onClick={()=>{setTransport('backend');setError('');}}>真实联机（手动 Mock）</button></div>}{dialog==='setup'&&transport==='backend'?<><RunSetup settings={liveSettings} onChange={setLiveSettings} busy={connecting} onCreate={()=>{void launchBackend();}}/><button className="backend-connect-current" disabled={connecting} onClick={()=>{void launchBackend(false);}}>只读取当前后端局（不创建、不自动开始）</button>{error&&<p className="backend-error" role="alert">{error}</p>}</>:dialog==='help'?<div className="entry-help"><p>本项目比较无规则、固定配额、阈值调节和协商调节对模拟群体存续与公平的影响。正式结论需要相同条件、多种子重复、资源账本和指标分析。</p><p>原独立演示保留全部参数、全屏地图、事件和快照回看；角色性格仅作演示身份。另可显式选择真实后端联机，固定 full / 12 人 / 600 秒与默认生态，可调种子、模式、性格配比及旱灾开关。联机操作与事件均由后端确认，手动 Mock 只做 Week1 验收，不是正式实验或 LLM；回看尚未接入并明确禁用。现场错误不会切回演示。</p><button className="entry-primary" onClick={()=>setDialog('setup')}>开始设置参数</button></div>:<div className="entry-form"><div className="entry-form-grid"><label>随机种子 <small>1 ～ 999999999</small><input type="number" min="1" max="999999999" step="1" value={config.seed} onChange={e=>update('seed',e.target.value)}/></label><label>治理机制 <small>四组对照变量</small><select value={config.mode} onChange={e=>update('mode',e.target.value)}>{modes.map(m=><option key={m.id} value={m.id}>{m.name}</option>)}</select></label><label>模拟时长（秒） <small>120 ～ 3600</small><input type="number" min="120" max="3600" step="1" value={config.duration} onChange={e=>update('duration',e.target.value)}/></label><label>居民数量 <small>2 ～ 36 人；修改后自动均分角色</small><input type="number" min="2" max="36" step="1" value={config.population} onChange={e=>update('population',e.target.value)}/></label></div><fieldset className="roles-fieldset"><legend>四类角色人数 <small>总计 {roleTotal} / {config.population} 人</small></legend><div className="roles-grid">{personalities.map(kind=><label key={kind}>{kind}<input type="number" min="0" max="36" step="1" value={config.roles[kind]} onChange={e=>setRole(kind,e.target.value)}/></label>)}</div><p>可以为 0，但四类数量之和必须等于总人数。同一组规则对照请固定配比。</p></fieldset><div className="entry-form-grid"><label>资源压力 <small>0.5 ～ 2.0 倍，影响生存消耗</small><input type="number" min="0.5" max="2" step="0.1" value={config.pressure} onChange={e=>update('pressure',e.target.value)}/></label><label>初始资源比例 <small>0.5 ～ 1.0 倍，影响初始存量</small><input type="number" min="0.5" max="1" step="0.1" value={config.initialResources} onChange={e=>update('initialResources',e.target.value)}/></label><label>资源再生倍率 <small>0.5 ～ 1.5 倍，影响再生速度</small><input type="number" min="0.5" max="1.5" step="0.1" value={config.regeneration} onChange={e=>update('regeneration',e.target.value)}/></label><label>旱灾开始（秒） <small>0 ～ 结束前</small><input type="number" min="0" max={config.duration-1} step="1" value={config.droughtStart} onChange={e=>update('droughtStart',e.target.value)}/></label><label>旱灾持续（秒） <small>0 ～ 剩余时长</small><input type="number" min="0" max={config.duration-config.droughtStart} step="1" value={config.droughtDuration} onChange={e=>update('droughtDuration',e.target.value)}/></label></div><p className="entry-warning">范围仅用于演示。正式四组规则对照只改变治理机制，人数、配比、地图、资源、旱灾与种子应配对固定；改其他参数属于新的实验条件。</p>{error&&<p className="entry-error" role="alert">{error}</p>}<button className="entry-primary entry-submit" onClick={launch}>确认参数并进入 →</button></div>}</section></div>}
  </div>;
}
