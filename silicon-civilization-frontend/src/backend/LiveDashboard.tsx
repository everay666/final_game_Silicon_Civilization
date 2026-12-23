import { useEffect, useRef, useState } from 'react';
import { DashboardLayout } from '../Dashboard';
import { downloadRun, fetchPerAgentEffect, modelRecords, modelStatus } from './client';
import type { ModelRecordsExport, ModelStatus } from './client';
import { normalizeAutomaticConcurrency, number, parseDeliberation, roleLabels } from './dto';
import type { BackendSnapshot, PerAgentEffect, Resident, RunSettings } from './dto';
import { useBackendRun } from './useBackendRun';
import { RunSetup, liveModes } from './RunSetup';
import { WorldView, roleColors, displayName } from './WorldView';
import { ModelSettingsPanel } from './ModelSettings';
import { ModelDecisionPanel } from './ModelDecisionPanel';
import './backend.css';

const value = (n: unknown) => number(n) ? n.toFixed(1) : '未提供';
const clock = (n: unknown) => number(n) ? `${Math.floor(n / 60).toString().padStart(2, '0')}:${Math.floor(n % 60).toString().padStart(2, '0')}` : '未提供';
function ResidentProfile({ agent, snapshot }: { agent: Resident; snapshot: BackendSnapshot }) {
  const alliance = snapshot.governance?.alliances?.find(item => item.id === agent.alliance_id);
  const name = displayName(agent.id);
  const color = roleColors[agent.personality ?? ''] ?? '#677887';
  return <div className="profile"><div className="profile-top"><div className="profile-avatar" style={{ background: color }}>{name.slice(0, 1)}</div><div><small>RESIDENT {agent.id}</small><h3>{name}</h3><span className="trait" style={{ color }}>{roleLabels[agent.personality as keyof typeof roleLabels] ?? agent.personality ?? '性格未提供'}型</span></div></div>
    <div className="profile-section"><label>当前行动</label><div className="action"><span className="pulse"/>{agent.action ?? '未提供'}</div></div>
    <div className="profile-section">{(['hp', 'stamina'] as const).map(field => <div key={field}><div className="meter-label"><span>{field === 'hp' ? '生命值' : '体力'}</span><b>{value(agent[field])}{number(agent[field]) ? ' / 100' : ''}</b></div>{number(agent[field]) && <div className="meter"><i style={{ width: `${Math.max(0, Math.min(100, agent[field]))}%`, background: field === 'hp' ? '#56c6aa' : '#7c9ce9' }}/></div>}</div>)}</div>
    <div className="profile-section"><label>随身库存</label><div className="inventory"><div>食物 <b>{value(agent.food)}</b></div><div>饮水 <b>{value(agent.water)}</b></div></div></div>
    <div className="profile-section"><label>社会关系</label><div className="alliance">{agent.alliance_id ?? '暂无联盟'}</div>{alliance && <small>成员：{alliance.members?.join('、') ?? '未提供'}</small>}</div>
  </div>;
}
export default function LiveDashboard({ initialSnapshot, initialSettings, onHome, onSwitchToDemo }: { initialSnapshot: BackendSnapshot; initialSettings: RunSettings; onHome: () => void; onSwitchToDemo?: () => void }) {
  const live = useBackendRun(initialSnapshot); const s = live.snapshot;
  const [settings, setSettings] = useState(initialSettings);
  const [selection, setSelection] = useState<{ run: string; id: string | null }>({ run: s.run_id, id: null });
  const selected = selection.run === s.run_id ? selection.id : null;
  function setSelected(id: string | null) { setSelection({ run: s.run_id, id }); }
  const [panel, setPanel] = useState<'resident' | 'events' | 'decisions' | 'model'>('resident');
  const [expanded, setExpanded] = useState(false);
  const [info, setInfo] = useState(false);
  const [showSetup, setShowSetup] = useState(false);
  const [councilOpen, setCouncilOpen] = useState(false);
  const fullRef = useRef<HTMLDivElement>(null);
  // Read-only model observability: dispatcher status + sanitized decision records.
  const [model, setModel] = useState<ModelStatus | null>(null);
  const [modelRecordsState, setModelRecordsState] = useState<ModelRecordsExport | null>(null);
  const [modelError, setModelError] = useState('');
  // Per-agent effect table + 12-lane concurrency come from the same 1500ms tick.
  const [perAgent, setPerAgent] = useState<PerAgentEffect | null>(null);
  const [perAgentError, setPerAgentError] = useState('');
  useEffect(() => {
    setModel(null); setModelRecordsState(null); setModelError(''); setPerAgent(null); setPerAgentError('');
    let alive = true;
    async function poll() {
      try { const status = await modelStatus(); if (alive) setModel(status); }
      catch (cause) { if (alive) setModelError(String(cause)); }
      try { const rows = await modelRecords(s.run_id); if (alive) setModelRecordsState(rows); }
      catch { /* keep the previous records on transient failures */ }
      try { const effect = await fetchPerAgentEffect(s.run_id); if (alive) { setPerAgent(effect); setPerAgentError(''); } }
      catch (cause) { if (alive) setPerAgentError(String(cause)); }
    }
    void poll();
    const timer = window.setInterval(() => { void poll(); }, 1500);
    return () => { alive = false; window.clearInterval(timer); };
  }, [s.run_id]);
  // No interpolator or local simulation exists here: a new run clears the whole per-run inspector.
  useEffect(() => { setSelection({ run: s.run_id, id: null }); setPanel('resident'); }, [s.run_id]);
  useEffect(() => {
    function sync() { setExpanded(document.fullscreenElement === fullRef.current); }
    document.addEventListener('fullscreenchange', sync); return () => document.removeEventListener('fullscreenchange', sync);
  }, []);
  const agent = s.agents.find(item => item.id === selected);
  const alive = s.agents.every(item => typeof item.alive === 'boolean') ? String(s.agents.filter(item => item.alive).length) : '未提供';
  const hp = s.agents.length > 0 && s.agents.every(item => number(item.hp)) ? s.agents.reduce((sum, item) => sum + item.hp!, 0) / s.agents.length : undefined;
  function resourceTotal(kind: string) {
    if (!s.resources) return undefined;
    const items = s.resources.filter(item => item.kind === kind);
    if (s.resources.some(item => typeof item.kind !== 'string') || items.some(item => !number(item.amount))) return undefined;
    return items.reduce((sum, item) => sum + item.amount!, 0);
  }
  const active = s.status === 'RUNNING';
  const nextAction = s.status === 'READY' ? 'start' : active ? 'pause' : s.status === 'PAUSED' ? 'resume' : null;
  const automaticOn = model?.automatic_detail.enabled === true;
  // 12-lane dispatcher: several residents can think at once, so the map halo takes the whole list.
  const concurrency = normalizeAutomaticConcurrency(model?.automatic_detail);
  const thinkingIds = concurrency.thinking_agent_ids;
  // Deliberation window: the authoritative clock pauses while residents think.
  const deliberation = parseDeliberation(s.deliberation);
  async function fullscreen() {
    try {
      if (document.fullscreenElement) await document.exitFullscreen(); else await fullRef.current?.requestFullscreen();
    } catch (cause) { live.reportError(`全屏失败：${String(cause)}`); }
  }
  return <DashboardLayout className="backend-app" sidebar={<><div className="sidebar-inner">
    <div className="section-caption">真实后端控制 <span>{automaticOn ? 'MODEL AUTO' : 'MANUAL'}</span></div>
    <div className="backend-disclaimer">{automaticOn ? <>模型自动决策 · LLM 已启用<br/>所有状态由 8765 后端确认</> : <>规则策略模式 · 未启用 LLM<br/>所有状态由 8765 后端确认</>}</div>
    <div className="time-card"><span>模拟时间 · {s.status}</span><strong>{clock(s.sim_time)} <small>{s.scenario === 'full' ? '/ 10:00' : '/ 未提供'}</small></strong></div>
    {deliberation.frozen && <div className="deliberation-banner" role="status"><span className="deliberation-dot"/>议事中 · 模拟时间冻结<small>{deliberation.stalls} 次挂起 · 累计 {deliberation.stalled_seconds.toFixed(1)} s</small></div>}
    <div className="controls"><button className="primary" disabled={live.busy || !nextAction} onClick={() => { if (nextAction) void live.control(nextAction); }}>{live.busy ? '等待确认…' : active ? '暂停' : s.status === 'PAUSED' ? '继续' : s.status === 'READY' ? '开始' : '已结束'}</button><button disabled={live.busy || !['RUNNING', 'PAUSED'].includes(s.status)} onClick={() => { void live.control('finish'); }}>结束</button></div>
    <div className="speed"><span>真实倍速</span><div>{[.5, 1, 2, 4, 8].map(speed => <button key={speed} className={s.speed === speed ? 'selected' : ''} disabled={live.busy || s.status === 'FINISHED'} onClick={() => { void live.control('set_speed', speed); }}>{speed}×</button>)}</div></div>
    <button className="backend-config-btn" onClick={() => setShowSetup(v => !v)}>⚙ 实时配置（新局参数）</button>
    {showSetup && <div className="backend-new-run"><RunSetup settings={settings} onChange={setSettings} busy={live.busy} compact onCreate={() => { void live.newRun(settings); }}/></div>}
    <div className="sidebar-links"><button disabled={live.busy} onClick={() => { void live.resample().catch(live.reportError); }}>重新采样权威状态</button><button onClick={() => { void downloadRun(s.run_id).catch(live.reportError); }}>导出真实后端运行记录</button><button onClick={() => setInfo(true)}>联机边界 / 操作说明</button>{onSwitchToDemo&&<button className="tour-entry" onClick={onSwitchToDemo}>切换本地仿真</button>}<button onClick={onHome}>回到主页（不结束后端）</button></div>
  </div><div className="sidebar-footer">同源 /api 与 /ws · 无新服务</div></>}>
    <header className="topbar compact-topbar"><div className="breadcrumb">硅基文明 <span>/</span><b>真实后端观察</b></div><span className="demo-badge">{automaticOn ? '模型自动决策 · LLM 已启用' : '规则策略模式 · 未启用 LLM'}</span></header>
    <div className="content compact-content">
      <div className="compact-heading"><div><h1>岛屿观察 <span>· 真实联机</span></h1><p>{live.connection}</p></div><div className="run-id">RUN {s.run_id}<span>SEED {s.seed ?? '未提供'} · SEQ {s.seq} · CONTROL {s.control_version}</span></div></div>
      {live.error && <div className="backend-error" role="alert">{live.error}<div>{live.retry && <button disabled={live.busy} onClick={() => { void live.retry?.(); }}>仅网络失败：原 command_id / 原参数重试</button>}<button onClick={live.clearError}>关闭提示</button></div></div>}
      <div className="stats compact-stats"><div className="stat"><div><small>存活居民</small><strong>{alive}<span> / {s.agents.length} 人</span></strong></div></div><div className="stat"><div><small>植物点食物（不含库存）</small><strong>{value(resourceTotal('plant'))}</strong></div></div><div className="stat"><div><small>水源余量（不含库存）</small><strong>{value(resourceTotal('water'))}</strong></div></div><div className="stat"><div><small>平均生命</small><strong>{value(hp)}<span>{hp !== undefined ? ' / 100' : ''}</span></strong></div></div></div>
      <div className="workspace compact-workspace"><div className="world-card world-stage" ref={fullRef}>
        <div className="card-heading"><div><span className="panel-label">BACKEND WORLD VIEW</span><h2>权威二维全景 <small>{number(s.width) && number(s.height) ? `${s.width} × ${s.height} m` : '尺寸未提供'}</small></h2></div><div className="world-tools"><span className={'status ' + (active ? 'running' : '')}>{s.status}</span><button className="fullscreen-button" onClick={() => { void fullscreen(); }}>{expanded ? '退出全屏' : '全屏观察'}</button></div></div>
        {s.drought === true && <div className="drought">☀ 后端确认：旱灾进行中</div>}
        <div className="canvas-wrap"><WorldView snapshot={s} selected={selected} onSelect={setSelected} thinking={thinkingIds}/></div>
        <div className="world-footer"><span>直接显示后端坐标，不推测目标、不本地推进</span><span>{s.tick_id !== undefined ? `TICK ${s.tick_id}` : 'tick 未提供'}</span></div>
      </div><aside className="inspector compact-inspector"><div className="tabs"><button className={panel === 'resident' ? 'active' : ''} onClick={() => setPanel('resident')}>居民</button><button className={panel === 'events' ? 'active' : ''} onClick={() => setPanel('events')}>事件 {live.events.length}</button><button className={panel === 'decisions' ? 'active' : ''} onClick={() => setPanel('decisions')}>对话决策</button><button className={panel === 'model' ? 'active' : ''} onClick={() => setPanel('model')}>模型设置</button></div>
        <div className="backend-agent-picker"><label>明确选择居民<select aria-label="选择后端居民" value={selected ?? ''} onChange={e => setSelected(e.target.value || null)}><option value="">尚未选择…</option>{s.agents.map(item => <option key={item.id} value={item.id}>{item.id}{item.alive === false ? '（已死亡）' : ''}</option>)}</select></label></div>
        {panel === 'resident' && (agent ? <ResidentProfile key={`${s.run_id}:${agent.id}`} agent={agent} snapshot={s}/> : <p className="backend-empty">请选择居民；无演示姓名、无默认虚构身份。</p>)}
        {panel === 'events' && <div className="events backend-events"><div className="model-disclaimer">真实后端事件；不是 LLM 对话。按 event_id 去重。{live.droppedEvents !== undefined && <p>后端报告丢弃事件数：{live.droppedEvents}</p>}</div>{[...live.events].reverse().map(event => <details className="event" key={event.event_id ?? JSON.stringify(event)}><summary>{clock(event.sim_time)} · {event.kind ?? event.type as string ?? '类型未提供'}</summary><pre>{JSON.stringify(event, null, 2)}</pre></details>)}{live.events.length === 0 && <p>尚未收到事件（不是自动生成占位事件）。</p>}</div>}
        {panel === 'decisions' && <ModelDecisionPanel status={model} records={modelRecordsState} perAgent={perAgent} perAgentError={perAgentError} snapshot={s} selected={selected} onSelect={setSelected} error={modelError}/>}
        {panel === 'model' && <ModelSettingsPanel key={`settings:${s.run_id}`}/>}
      </aside></div>
      <div className="compact-footer"><span>当前后端：{liveModes.find(mode => mode.value === s.quota_mode)?.label ?? s.quota_mode ?? '模式未提供'} · 联盟配额见居民档案</span><span>全景仅供 viewer；不作为策略输入 · 旱灾不预测</span></div>
    </div>
    {(thinkingIds.length > 0 || councilOpen) && <div className="council-float">
      <button className="council-float-btn" onClick={() => setCouncilOpen(v => !v)}>
        <span className="green-dot"/> 🏛️ 议事投票{thinkingIds.length > 0 ? ` · ${thinkingIds.map(id => displayName(id)).join('、')} 思考中…` : ' · 查看决策'}{deliberation.frozen ? '（时间冻结）' : ''}
      </button>
      {councilOpen && <div className="council-modal">
        <div className="council-modal-head"><b>子智能体议事 · 对话制定规则</b><button onClick={() => setCouncilOpen(false)} aria-label="关闭">×</button></div>
        <div className="council-modal-body dialogue-view">
          <p className="dialogue-note">每个小球接入 LLM 后，通过对话协商与投票共同制定配额规则：</p>
          {s.agents.map(agent => {
            const d = model?.automatic_detail?.agent_detail?.[agent.id];
            if (!d || d.last_channel !== 'governance') return null;
            return <div className="dialogue-bubble" key={agent.id}><span className="dialogue-name" style={{ color: roleColors[agent.personality ?? ''] ?? '#677887' }}>{displayName(agent.id)}</span>（{roleLabels[agent.personality as keyof typeof roleLabels] ?? ''}）：{d.last_action ?? '表态'}{d.last_source === 'llm' ? ' ✨' : ''}</div>;
          })}
          {thinkingIds.length > 0 && <div className="dialogue-thinking">💬 {thinkingIds.map(id => displayName(id)).join('、')} 正在思考…</div>}
          <p className="dialogue-note">当前规则模式：{liveModes.find(m => m.value === s.quota_mode)?.label ?? s.quota_mode ?? '—'} · 居民通过上述对话形成配额决议。</p>
        </div>
      </div>}
    </div>}
    {info && <div className="overlay" onClick={() => setInfo(false)}><div className="dialog" role="dialog" aria-modal="true" aria-label="联机说明" onClick={event => event.stopPropagation()}><h2>联机边界</h2><p>此处读取真实 schema 0.2 快照与事件。暂停、倍速、结束与新局都等待 HTTP 后端确认；断线保留最后确认现场并重连、重新采样，不切回独立演示，不因居民死亡在前端假暂停。</p><p>创建固定 full / 12 人 / 600 秒 / 默认生态；仅种子、治理模式、合计 12 人的性格配比、旱灾开关可调。原演示的其他参数不发送给后端。协商映射为 negotiated；reference_groups 与 predator 均为 false。</p><p>「手动决策」标签页允许你代替某位居民提交结构化议事动作（申请 / 接受 / 投票）。仅 full + RUNNING + negotiated + reference_groups=false 时可触发；其他模式仍可读取所选居民的真实局部观察。</p><p>「模型决策」标签页只读展示 /api/agent-integration 的状态与脱敏记录：12 路并发通道的 busy/max、当前同时在思考的居民徽章（可多人）、每智能体效应表（派发 / llm 占比 / fallback / 采用 / 拒绝 / 与兜底不同 / 最近动作·通道·耗时）、每位居民的派发次数（每局≤20、冷却 5 模拟秒）、最近决策与按请求分组的决策流水；被自动派发排除的居民标注「未启用思考」。source=llm 才是真实模型输出，fallback 为规则回退。仅当已配置密钥并开启自动提交（SILICON_LLM_AUTO_SUBMIT=1）启动后端时才有数据；每智能体效应接口不可用时会明确提示，面板不会显示密钥或提示词全文，也不会发起任何调用。</p><p>地图直接显示 [x,y]，没有插值、目标坐标推算或本地模拟；未提供的字段明确标出。导出由后端提供原始记录与回放数据。返回入口不会影响后端运行。</p><button onClick={() => setInfo(false)}>关闭</button></div></div>}
  </DashboardLayout>;
}
