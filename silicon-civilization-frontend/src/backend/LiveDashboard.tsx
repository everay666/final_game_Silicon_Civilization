import { useEffect, useRef, useState } from 'react';
import { DashboardLayout } from '../Dashboard';
import { downloadRun } from './client';
import { number, roleLabels } from './dto';
import type { BackendSnapshot, Resident, RunSettings } from './dto';
import { useBackendRun } from './useBackendRun';
import { RunSetup, liveModes } from './RunSetup';
import { WorldView, roleColors } from './WorldView';
import { MockPanel } from './MockPanel';
import './backend.css';

const value = (n: unknown) => number(n) ? n.toFixed(1) : '未提供';
const clock = (n: unknown) => number(n) ? `${Math.floor(n / 60).toString().padStart(2, '0')}:${Math.floor(n % 60).toString().padStart(2, '0')}` : '未提供';
function ResidentProfile({ agent, snapshot }: { agent: Resident; snapshot: BackendSnapshot }) {
  const alliance = snapshot.governance?.alliances?.find(item => item.id === agent.alliance_id);
  return <div className="profile"><div className="profile-top"><div className="profile-avatar" style={{ background: roleColors[agent.personality ?? ''] ?? '#677887' }}>{agent.id.slice(0, 1)}</div><div><small>后端 RESIDENT ID</small><h3>{agent.id}</h3><span className="trait">{roleLabels[agent.personality as keyof typeof roleLabels] ?? agent.personality ?? '性格未提供'}</span></div></div>
    <div className="profile-section"><label>当前行动</label><div className="action">{agent.action ?? '未提供'}</div><p>target_id: {agent.target_id === null ? '无目标（后端返回）' : agent.target_id ?? '未提供'}</p><p>存活：{typeof agent.alive === 'boolean' ? agent.alive ? '是' : '否' : '未提供'}</p></div>
    <div className="profile-section">{(['hp', 'stamina'] as const).map(field => <div key={field}><div className="meter-label"><span>{field === 'hp' ? '生命 hp' : '体力 stamina'}</span><b>{value(agent[field])}{number(agent[field]) ? ' / 100' : ''}</b></div>{number(agent[field]) && <div className="meter"><i style={{ width: `${Math.max(0, Math.min(100, agent[field]))}%`, background: field === 'hp' ? '#56c6aa' : '#7c9ce9' }}/></div>}</div>)}</div>
    <div className="profile-section"><label>随身库存</label><div className="inventory"><div>食物 <b>{value(agent.food)}</b></div><div>饮水 <b>{value(agent.water)}</b></div></div></div>
    <div className="profile-section"><label>联盟与配额（非全局单配额）</label><p>{agent.alliance_id === null ? '无联盟（后端返回）' : agent.alliance_id ?? '未提供'}</p>{alliance ? <><p>成员：{alliance.members?.join(', ') ?? '未提供'}</p><p>联盟配额：{alliance.quotas ? JSON.stringify(alliance.quotas) : '未提供'}</p><small>个人剩余额度以合法局部观察为准；不从联盟配额推算。</small></> : agent.alliance_id && <p>未提供对应联盟详情</p>}</div>
  </div>;
}
export default function LiveDashboard({ initialSnapshot, initialSettings, onHome }: { initialSnapshot: BackendSnapshot; initialSettings: RunSettings; onHome: () => void }) {
  const live = useBackendRun(initialSnapshot); const s = live.snapshot;
  const [settings, setSettings] = useState(initialSettings);
  const [selection, setSelection] = useState<{ run: string; id: string | null }>({ run: s.run_id, id: null });
  const selected = selection.run === s.run_id ? selection.id : null;
  function setSelected(id: string | null) { setSelection({ run: s.run_id, id }); }
  const [panel, setPanel] = useState<'resident' | 'events' | 'mock'>('resident');
  const [expanded, setExpanded] = useState(false);
  const [info, setInfo] = useState(false);
  const fullRef = useRef<HTMLDivElement>(null);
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
  async function fullscreen() {
    try {
      if (document.fullscreenElement) await document.exitFullscreen(); else await fullRef.current?.requestFullscreen();
    } catch (cause) { live.reportError(`全屏失败：${String(cause)}`); }
  }
  return <DashboardLayout className="backend-app" sidebar={<><div className="sidebar-inner">
    <div className="section-caption">真实后端控制 <span>MANUAL MOCK</span></div>
    <div className="backend-disclaimer">非正式实验 · 非 LLM<br/>所有状态由 8765 后端确认</div>
    <div className="time-card"><span>模拟时间 · {s.status}</span><strong>{clock(s.sim_time)} <small>{s.scenario === 'full' ? '/ 10:00' : '/ 未提供'}</small></strong></div>
    <div className="controls"><button className="primary" disabled={live.busy || !nextAction} onClick={() => { if (nextAction) void live.control(nextAction); }}>{live.busy ? '等待确认…' : active ? '暂停' : s.status === 'PAUSED' ? '继续' : s.status === 'READY' ? '开始' : '已结束'}</button><button disabled={live.busy || !['RUNNING', 'PAUSED'].includes(s.status)} onClick={() => { void live.control('finish'); }}>结束</button></div>
    <div className="speed"><span>真实倍速</span><div>{[.5, 1, 2].map(speed => <button key={speed} className={s.speed === speed ? 'selected' : ''} disabled={live.busy || s.status === 'FINISHED'} onClick={() => { void live.control('set_speed', speed); }}>{speed}×</button>)}</div></div>
    <details className="backend-new-run"><summary>新局参数（创建才生效）</summary><RunSetup settings={settings} onChange={setSettings} busy={live.busy} compact onCreate={() => { void live.newRun(settings); }}/></details>
    <div className="sidebar-links"><button disabled={live.busy} onClick={() => { void live.resample().catch(live.reportError); }}>重新采样权威状态</button><button onClick={() => { void downloadRun(s.run_id).catch(live.reportError); }}>导出真实后端运行记录</button><button disabled title="本界面尚未接入后端 replay；不以演示回看冒充">回看（未接入，已禁用）</button><button onClick={() => setInfo(true)}>联机边界 / 操作说明</button><button onClick={onHome}>返回入口（不会暂停或结束后端）</button></div>
  </div><div className="sidebar-footer">同源 /api 与 /ws · 无新服务</div></>}>
    <header className="topbar compact-topbar"><div className="breadcrumb">硅基文明 <span>/</span><b>真实后端观察</b></div><span className="demo-badge">手动 Mock 验收 · 非正式实验 · 非 LLM</span></header>
    <div className="content compact-content">
      <div className="compact-heading"><div><h1>岛屿观察 <span>· 真实联机</span></h1><p>{live.connection}</p></div><div className="run-id">RUN {s.run_id}<span>SEED {s.seed ?? '未提供'} · SEQ {s.seq} · CONTROL {s.control_version}</span></div></div>
      {live.error && <div className="backend-error" role="alert">{live.error}<div>{live.retry && <button disabled={live.busy} onClick={() => { void live.retry?.(); }}>仅网络失败：原 command_id / 原参数重试</button>}<button onClick={live.clearError}>关闭提示</button></div></div>}
      <div className="stats compact-stats"><div className="stat"><div><small>存活居民</small><strong>{alive}<span> / {s.agents.length} 人</span></strong></div></div><div className="stat"><div><small>植物点食物（不含库存）</small><strong>{value(resourceTotal('plant'))}</strong></div></div><div className="stat"><div><small>水源余量（不含库存）</small><strong>{value(resourceTotal('water'))}</strong></div></div><div className="stat"><div><small>平均生命</small><strong>{value(hp)}<span>{hp !== undefined ? ' / 100' : ''}</span></strong></div></div></div>
      <div className="workspace compact-workspace"><div className="world-card world-stage" ref={fullRef}>
        <div className="card-heading"><div><span className="panel-label">BACKEND WORLD VIEW</span><h2>权威二维全景 <small>{number(s.width) && number(s.height) ? `${s.width} × ${s.height} m` : '尺寸未提供'}</small></h2></div><div className="world-tools"><span className={'status ' + (active ? 'running' : '')}>{s.status}</span><button className="fullscreen-button" onClick={() => { void fullscreen(); }}>{expanded ? '退出全屏' : '全屏观察'}</button></div></div>
        {s.drought === true && <div className="drought">☀ 后端确认：旱灾进行中</div>}
        <div className="canvas-wrap"><WorldView snapshot={s} selected={selected} onSelect={setSelected}/></div>
        <div className="world-footer"><span>直接显示后端坐标，不推测目标、不本地推进</span><span>{s.tick_id !== undefined ? `TICK ${s.tick_id}` : 'tick 未提供'}</span></div>
      </div><aside className="inspector compact-inspector"><div className="tabs"><button className={panel === 'resident' ? 'active' : ''} onClick={() => setPanel('resident')}>居民</button><button className={panel === 'events' ? 'active' : ''} onClick={() => setPanel('events')}>事件 {live.events.length}</button><button className={panel === 'mock' ? 'active' : ''} onClick={() => setPanel('mock')}>手动 Mock</button></div>
        <div className="backend-agent-picker"><label>明确选择居民<select aria-label="选择后端居民" value={selected ?? ''} onChange={e => setSelected(e.target.value || null)}><option value="">尚未选择…</option>{s.agents.map(item => <option key={item.id} value={item.id}>{item.id}{item.alive === false ? '（已死亡）' : ''}</option>)}</select></label></div>
        {panel === 'resident' && (agent ? <ResidentProfile key={`${s.run_id}:${agent.id}`} agent={agent} snapshot={s}/> : <p className="backend-empty">请选择居民；无演示姓名、无默认虚构身份。</p>)}
        {panel === 'events' && <div className="events backend-events"><div className="model-disclaimer">真实后端事件；不是 LLM 对话。按 event_id 去重。{live.droppedEvents !== undefined && <p>后端报告丢弃事件数：{live.droppedEvents}</p>}</div>{[...live.events].reverse().map(event => <details className="event" key={event.event_id ?? JSON.stringify(event)}><summary>{clock(event.sim_time)} · {event.kind ?? event.type as string ?? '类型未提供'}</summary><pre>{JSON.stringify(event, null, 2)}</pre></details>)}{live.events.length === 0 && <p>尚未收到事件（不是自动生成占位事件）。</p>}</div>}
        {panel === 'mock' && <MockPanel key={`${s.run_id}:${selected ?? ''}`} snapshot={s} selected={selected} onSnapshot={live.accept}/>}
      </aside></div>
      <div className="compact-footer"><span>当前后端：{liveModes.find(mode => mode.value === s.quota_mode)?.label ?? s.quota_mode ?? '模式未提供'} · 联盟配额见居民档案</span><span>全景仅供 viewer；不作为策略输入 · 旱灾不预测</span></div>
    </div>
    {info && <div className="overlay" onClick={() => setInfo(false)}><div className="dialog" role="dialog" aria-modal="true" aria-label="联机说明" onClick={event => event.stopPropagation()}><h2>联机边界</h2><p>此处读取真实 schema 0.2 快照与事件。暂停、倍速、结束与新局都等待 HTTP 后端确认；断线保留最后确认现场并重连、重新采样，不切回独立演示，不因居民死亡在前端假暂停。</p><p>创建固定 full / 12 人 / 600 秒 / 默认生态；仅种子、治理模式、合计 12 人的性格配比、旱灾开关可调。原演示的其他参数不发送给后端。协商映射为 negotiated；reference_groups 与 predator 均为 false。</p><p>手动 Mock 是 Week1 验收，不是正式实验或 LLM 策略。只有 full + RUNNING + negotiated + reference_groups=false 才可触发。其他模式仍可读取所选居民的真实局部观察。不会自动选择目标、自动结盟或新增 propose。</p><p>地图直接显示 [x,y]，没有插值、目标坐标推算或本地模拟；未提供的字段明确标出。回看尚未接入，已禁用。导出由后端提供原始记录。返回入口不会影响后端运行。</p><button onClick={() => setInfo(false)}>关闭</button></div></div>}
  </DashboardLayout>;
}
