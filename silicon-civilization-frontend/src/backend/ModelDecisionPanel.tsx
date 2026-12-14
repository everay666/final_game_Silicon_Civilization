import { useMemo, useState } from 'react';
import type { AgentDecisionDetail, ModelRecordsExport, ModelStageRecord, ModelStatus } from './client';
import type { BackendSnapshot } from './dto';
import { number, roleLabels } from './dto';
import { roleColors, displayName } from './WorldView';

/**
 * Read-only observability over /api/agent-integration: per-resident dispatches,
 * last LLM decision (channel/action/source/latency), the "thinking now" marker
 * and the sanitized decision timeline. Never sends prompts, keys or writes.
 */

const fmtClock = (n: unknown) => number(n) ? `${Math.floor(n / 60).toString().padStart(2, '0')}:${Math.floor(n % 60).toString().padStart(2, '0')}` : '未提供';
const fmtLatency = (ms: unknown) => number(ms) ? ms < 1000 ? `${Math.round(ms)}ms` : `${(ms / 1000).toFixed(1)}s` : '—';

const channelIcons: Record<string, string> = { physical: '⚔️', governance: '🏛️', message: '💬' };
const channelLabels: Record<string, string> = { physical: '物理', governance: '治理', message: '消息' };
const sourceLabels: Record<string, string> = { llm: '真实模型', fallback: '规则回退', code: '未调用', preview: '预览' };

function SourceBadge({ source }: { source: string | null | undefined }) {
  const key = source ?? 'code';
  return <span className={`decision-badge source-${key === 'llm' ? 'llm' : key === 'fallback' ? 'fallback' : key === 'preview' ? 'preview' : 'code'}`}>{sourceLabels[key] ?? key}</span>;
}

function StagePills({ stages }: { stages: ModelStageRecord[] }) {
  const short: Record<string, string> = { planned: '已规划', model_completed: '模型返回', bridge_scheduled: '已提交桥', payload_returned: '载荷返回', bridge_result: '桥结果', decision_applied: '已应用', decision_rejected: '被拒绝', decision_discarded: '被丢弃', held_paused: '暂停挂起', step_cancelled: '已取消' };
  return <span className="stage-pills">{stages.map((stage, index) => <span key={index} className="stage-pill" title={`${stage.stage}${stage.reason_code ? `（${stage.reason_code}）` : ''}`}>{short[stage.stage] ?? stage.stage}</span>)}</span>;
}

function TimelineRow({ requestId, agentId, stages, first, last, detail, thinking }: {
  requestId: string; agentId: string; stages: ModelStageRecord[];
  first: number; last: number; detail: AgentDecisionDetail | undefined; thinking: boolean;
}) {
  const [open, setOpen] = useState(false);
  const completed = stages.find(stage => stage.stage === 'model_completed');
  const planned = stages.find(stage => stage.stage === 'planned');
  const isLatest = detail?.last_request_id === requestId;
  const channel = isLatest ? detail?.last_channel : undefined;
  const action = isLatest ? detail?.last_action : undefined;
  const payload = isLatest ? detail?.last_payload : undefined;
  return <div className={`timeline-row${thinking ? ' thinking' : ''}`} onClick={() => setOpen(value => !value)}>
    <div className="timeline-meta">
      <span className="timeline-time">{fmtClock(planned?.sim_time)}</span>
      <span className="timeline-agent" style={{ color: 'inherit' }}>{displayName(agentId)}</span>
      {thinking && <span className="thinking-label">思考中…</span>}
      {channel && <span className="channel-tag" title={`通道：${channelLabels[channel] ?? channel}`}>{channelIcons[channel] ?? '◈'} {channelLabels[channel] ?? channel}</span>}
      {action && <span className="action-tag">{action}</span>}
      <SourceBadge source={completed?.source} />
      <span className="timeline-latency">{fmtLatency(last - first)}</span>
    </div>
    <StagePills stages={stages} />
    {open && <pre className="timeline-json">{JSON.stringify({ request_id: requestId, stages, ...(payload ? { last_payload: payload } : {}) }, null, 2)}</pre>}
  </div>;
}

export function ModelDecisionPanel({ status, records, snapshot, selected, onSelect, error }: {
  status: ModelStatus | null; records: ModelRecordsExport | null; snapshot: BackendSnapshot;
  selected: string | null; onSelect: (id: string) => void; error: string;
}) {
  const detail = status?.automatic_detail;
  const simNow = number(snapshot.sim_time) ? snapshot.sim_time! : 0;
  const agentDetail = detail?.agent_detail ?? {};
  const requests = useMemo(() => {
    if (!records) return [] as { requestId: string; agentId: string; stages: ModelStageRecord[]; first: number; last: number }[];
    const groups = new Map<string, ModelStageRecord[]>();
    for (const stage of records.stages) {
      const list = groups.get(stage.request_id) ?? [];
      list.push(stage);
      groups.set(stage.request_id, list);
    }
    return [...groups.entries()].map(([requestId, stages]) => {
      const sorted = [...stages].sort((a, b) => a.wall_time - b.wall_time);
      return { requestId, agentId: sorted[0]?.agent_id ?? '', stages: sorted,
               first: Math.min(...sorted.map(item => item.wall_time)),
               last: Math.max(...sorted.map(item => item.wall_time)) };
    }).sort((a, b) => b.first - a.first);
  }, [records]);
  const visibleRequests = selected ? requests.filter(item => item.agentId === selected) : requests;
  if (!status) return <div className="decision-panel"><div className="model-disclaimer">模型决策状态加载中…{error && <p className="backend-error">{error}</p>}</div></div>;
  return <div className="decision-panel">
    <div className="model-disclaimer">只读观察 /api/agent-integration：source=llm 才是真实模型输出；fallback 为模型未选/失败后的规则回退。不显示密钥、提示词全文或任何凭据。</div>
    <div className="decision-status">
      <div className="decision-chip"><small>自动派发</small><b>{detail?.enabled ? '开启' : '关闭'}</b></div>
      <div className="decision-chip"><small>状态</small><b>{detail?.state ?? '—'}</b></div>
      <div className="decision-chip"><small>已派发 / 完成</small><b>{detail?.dispatched_steps ?? '—'} / {detail?.completed_steps ?? '—'} <i>（上限 {detail?.max_steps_per_run ?? '—'}）</i></b></div>
      <div className="decision-chip"><small>SDK 计费尝试</small><b>{status.budget_attempts ?? '—'}</b></div>
      <div className="decision-chip"><small>请求缓存</small><b>{status.request_cache}/{status.request_cache_limit}</b></div>
      <div className="decision-chip"><small>最近来源</small><b>{detail?.last_source ?? '—'}</b></div>
      {detail?.last_reason && <div className="decision-chip"><small>最近原因</small><b>{detail.last_reason}</b></div>}
      {detail?.stop_reason && <div className="decision-chip"><small>停止原因</small><b>{detail.stop_reason}</b></div>}
      {status.runtime_error && <div className="decision-chip"><small>运行时错误</small><b>{status.runtime_error}</b></div>}
    </div>
    {!detail?.enabled && <div className="backend-disclaimer">自动模型提交未开启：请先在「模型设置」配置密钥并启用 SILICON_LLM_AUTO_SUBMIT=1 启动后端。本面板不会发起任何调用。</div>}
    {detail?.thinking_agent_id && <div className="decision-thinking">正在思考：<b>{detail.thinking_agent_id}</b>（{roleLabels[snapshot.agents.find(item => item.id === detail.thinking_agent_id)?.personality as keyof typeof roleLabels] ?? '性格未提供'}）</div>}
    <div className="decision-section-title">每位居民 · 最近决策<span>点击选中并筛选下方流水；冷却 5 模拟秒 / 每局每居民 20 次</span></div>
    <div className="agent-decision-list">
      {snapshot.agents.map(agent => {
        const d = agentDetail[agent.id];
        const lastSim = number(d?.last_sim_time) ? d!.last_sim_time! : null;
        const cooldown = lastSim === null ? null : Math.max(0, 5 - (simNow - lastSim));
        const channel = d?.last_channel;
        return <button key={agent.id} className={`agent-decision-row${selected === agent.id ? ' selected' : ''}`} onClick={() => onSelect(agent.id)}>
          <span className="agent-dot" style={{ background: roleColors[agent.personality ?? ''] ?? '#677887' }}>{displayName(agent.id).slice(0, 1)}</span>
          <span className="agent-name">{displayName(agent.id)}<i>{roleLabels[agent.personality as keyof typeof roleLabels] ?? agent.personality ?? '性格未提供'}{agent.alive === false ? ' · 已死亡' : ''}</i></span>
          <span className="agent-stat">派发 {d?.dispatches ?? 0}/20</span>
          <span className="agent-stat">{d?.thinking ? <span className="thinking-label">思考中…</span> : lastSim === null ? '未派发' : cooldown! > 0 ? `冷却中 ${cooldown!.toFixed(1)}s` : '可思考'}</span>
          <span className="agent-stat">{channel ? <span className="channel-tag">{channelIcons[channel] ?? '◈'} {channelLabels[channel] ?? channel}</span> : '—'}</span>
          <span className="agent-stat">{d?.last_action ?? '—'}</span>
          <span className="agent-stat"><SourceBadge source={d?.last_source} /></span>
          <span className="agent-stat">{fmtLatency(d?.last_latency_wall_ms)}</span>
        </button>;
      })}
    </div>
    <div className="decision-section-title">决策流水<span>按请求分组 · 点击展开脱敏 JSON{selected ? ` · 已筛选 ${selected}` : ''}</span></div>
    {visibleRequests.length === 0 ? <p className="decision-empty">{selected ? '该居民本局尚无模型决策记录。' : '本局尚无模型决策记录（自动派发未开启或没有合法候选）。'}</p> :
      visibleRequests.map(row => <TimelineRow key={row.requestId} requestId={row.requestId} agentId={row.agentId} stages={row.stages} first={row.first} last={row.last} detail={agentDetail[row.agentId]} thinking={detail?.thinking_agent_id === row.agentId} />)}
    <div className="decision-legend"><SourceBadge source="llm" />=模型真实输出 · <SourceBadge source="fallback" />=规则回退 · <SourceBadge source="code" />=未调用模型 · <span className="channel-tag">⚔️ 物理</span><span className="channel-tag">🏛️ 治理</span><span className="channel-tag">💬 消息</span></div>
  </div>;
}
