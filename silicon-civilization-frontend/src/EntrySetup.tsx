import type { SimulationConfig, Personality } from './simulation';
import { personalities, validateConfig } from './simulation';
import { RunSetup } from './backend/RunSetup';
import type { RunSettings } from './backend/dto';

const names: Record<Personality,string> = {自私:'自私',慷慨:'慷慨',公平:'公平',惩罚者:'惩罚者'};
const demoModes = [{value:'none',label:'无规则'},{value:'fixed',label:'固定配额'},{value:'threshold',label:'阈值调节'},{value:'council',label:'模拟协商'}] as const;
const balanced = (total:number) => Object.fromEntries(personalities.map((role,index)=>[role,Math.floor(total/4)+(index<total%4?1:0)])) as SimulationConfig['roles'];

export function EntrySetup({kind,onKindChange,demo,onDemoChange,live,onLiveChange,onDemoStart,onLiveStart,busy,error,onClose}:{
  kind:'demo'|'backend'; onKindChange:(kind:'demo'|'backend')=>void; demo:SimulationConfig; onDemoChange:(value:SimulationConfig)=>void;
  live:RunSettings; onLiveChange:(value:RunSettings)=>void; onDemoStart:()=>void; onLiveStart:()=>void;
  busy:boolean; error:string; onClose:()=>void;
}) {
  const demoTotal=personalities.reduce((sum,role)=>sum+demo.roles[role],0);
  const liveTotal=Object.values(live.roles).reduce((sum,count)=>sum+count,0);
  const liveValid=Number.isInteger(live.seed)&&live.seed>=0&&live.seed<=4294967295&&Object.values(live.roles).every(count=>Number.isInteger(count)&&count>=0&&count<=36)&&liveTotal>=2&&liveTotal<=36;
  function numberField(field:Exclude<keyof SimulationConfig,'roles'|'mode'|'population'>,value:string){
    const next=value===''?NaN:Number(value);
    if(field==='duration' && Number.isInteger(next) && next>=120 && next<=3600){
      const start=Math.min(next-1,Math.max(0,Math.round(demo.droughtStart*next/demo.duration)));
      const length=Math.min(next-start,Math.max(0,Math.round(demo.droughtDuration*next/demo.duration)));
      onDemoChange({...demo,duration:next,droughtStart:start,droughtDuration:length});return;
    }
    onDemoChange({...demo,[field]:next});
  }
  function population(value:string){const n=value===''?NaN:Number(value);onDemoChange({...demo,population:n,roles:Number.isInteger(n)&&n>=2&&n<=36?balanced(n):demo.roles});}
  const validation=validateConfig(demo);
  return <div className="entry-overlay" onClick={onClose}><section className="entry-modal setup-modal" role="dialog" aria-modal="true" aria-label="新局参数" onClick={event=>event.stopPropagation()}>
    <div className="entry-modal-head"><div><small>NEW RUN · {kind==='demo'?'LOCAL DEMO':'AUTHORITATIVE BACKEND'}</small><h2>设置新局参数</h2></div><button onClick={onClose} aria-label="关闭">×</button></div>
    <div className="setup-switch"><button className={kind==='demo'?'selected':''} disabled={busy} onClick={()=>onKindChange('demo')}>本地演示</button><button className={kind==='backend'?'selected':''} disabled={busy} onClick={()=>onKindChange('backend')}>真实联机（可能产生模型费用）</button></div>
    {kind==='demo'?<div className="entry-form">
      <p className="setup-note">本地演示参数仅影响前端模拟，不会提交给后端，也不能作为研究结论。切换规则前请固定其余条件并配对种子。</p>
      <div className="entry-form-grid">
        <label>随机种子<small>1～999999999</small><input type="number" min="1" max="999999999" step="1" value={Number.isNaN(demo.seed)?'':demo.seed} onChange={e=>numberField('seed',e.target.value)}/></label>
        <label>治理机制<small>四组对照变量</small><select value={demo.mode} onChange={e=>onDemoChange({...demo,mode:e.target.value as SimulationConfig['mode']})}>{demoModes.map(mode=><option key={mode.value} value={mode.value}>{mode.label}</option>)}</select></label>
        <label>模拟时长（秒）<small>120～3600</small><input type="number" min="120" max="3600" step="1" value={Number.isNaN(demo.duration)?'':demo.duration} onChange={e=>numberField('duration',e.target.value)}/></label>
        <label>居民总数<small>2～36；修改后自动均分配比</small><input type="number" min="2" max="36" step="1" value={Number.isNaN(demo.population)?'':demo.population} onChange={e=>population(e.target.value)}/></label>
      </div>
      <fieldset className="roles-fieldset"><legend>四类角色 · 合计 {demoTotal}/{demo.population}</legend><div className="roles-grid">{personalities.map(role=><label key={role}>{names[role]}<input type="number" min="0" max="36" step="1" value={Number.isNaN(demo.roles[role])?'':demo.roles[role]} onChange={e=>onDemoChange({...demo,roles:{...demo.roles,[role]:e.target.value===''?NaN:Number(e.target.value)}})}/></label>)}</div><p>允许某类为 0；总数必须相符。本地演示模式的性格策略只模拟部分行为，不代表真实 LLM 决策。</p></fieldset>
      <details className="setup-advanced"><summary>高级环境参数 · 资源与旱灾</summary><div className="entry-form-grid">
        {([['pressure','资源压力','0.5～2.0；消耗倍率',.5,2,.1],['initialResources','初始资源比例','0.5～1.0；初始存量',.5,1,.1],['regeneration','资源再生倍率','0.5～1.5；再生速度',.5,1.5,.1],['droughtStart','旱灾开始（秒）','0～结束前',0,demo.duration-1,1],['droughtDuration','旱灾持续（秒）','0～剩余时长',0,demo.duration-demo.droughtStart,1]] as const).map(([field,label,hint,min,max,step])=><label key={field}>{label}<small>{hint}</small><input type="number" min={min} max={max} step={step} value={Number.isNaN(demo[field])?'':demo[field]} onChange={e=>numberField(field,e.target.value)}/></label>)}
      </div></details>
      {validation&&<p className="entry-error" role="alert">{validation}</p>}
      <button className="entry-primary entry-submit" disabled={Boolean(validation)} onClick={onDemoStart}>按以上参数进入本地演示 →</button>
    </div>:<div className="entry-form"><p className="setup-note"><b>后端实际支持 2～36 人，不等于每人全程都由 LLM 决策。</b>当前自动模型最多每人 20 次、全局每局 240 次，每次仅一个自动请求在途；12 人配置理论上有每人最多 20 次的预算空间，但不保证实际派发到每人 20 次；36 人若均匀分摊，平均至多约 6～7 次。模型密钥、费用和响应速度另受供应商限制。正式对照建议先用 12 人。</p>
      <RunSetup settings={live} onChange={onLiveChange} onCreate={onLiveStart} busy={busy}/>
      <p className="setup-note">真实后端目前仅接受种子、模式、性格配比和旱灾开关；时长固定 600 秒，旱灾预设 180～300 秒。资源压力、初始量、再生倍率不会传给后端，故不在这里提供无效输入。创建新局本身不启动模拟；若自动模型已启用，开始运行后可能真实调用 API。</p>
      {liveTotal>12&&<p className="setup-caution">当前 {liveTotal} 人共享 240 次自动派发预算，不能保证每位居民都有 20 次模型决策；请评估成本和对照可比性。</p>}
      {!liveValid&&<p className="entry-error" role="alert">请填写 0～4294967295 的整数种子；四类性格人数均为 0～36 的整数，合计 2～36 人。</p>}
      {error&&<p className="entry-error" role="alert">{error}</p>}
    </div>}
  </section></div>;
}
