import { useMemo, useState } from 'react';
import type { AgentDecisionDetail, ModelRecordsExport, ModelStageRecord, ModelStatus } from './client';
import type { AgentEffect, BackendSnapshot, ModelSource, PerAgentEffect } from './dto';
import { clampRatio, normalizeAutomaticConcurrency, number, roleLabels, summarizeEffects } from './dto';
import { roleColors, displayName } from './WorldView';

/**
 * Read-only observability over /api/agent-integration: per-resident dispatches,
 * the 12-lane concurrency pool, the per-agent effect table, each resident's last
 * LLM decision (channel/action/source/latency) and the sanitized timeline.
 * Never sends prompts, keys or writes.
 */

const fmtClock = (n: unknown) => number(n) ? `${Math.floor(n / 60).toString().padStart(2, '0')}:${Math.floor(n % 60).toString().padStart(2, '0')}` : '未提供';
const fmtLatency = (ms: unknown) => number(ms) ? ms < 1000 ? `${Math.round(ms)}ms` : `${(ms / 1000).toFixed(1)}s` : '—';
const pct = (ratio: unknown) => `${Math.round(clampRatio(ratio) * 100)}%`;

const channelIcons: Record<string, string> = { physical: '⚔️', governance: '🏛️', message: '💬' };
const channelLabels: Record<string, string> = { physical: '物理', governance: '治理', message: '消息' };
const sourceLabels: Record<string, string> = { llm: '真实模型', fallback: '规则回退', code: '未调用', preview: '预览', unknown: '未提供' };
const sourceClasses: Record<string, string> = { llm: 'llm', fallback: 'fallback', code: 'code', preview: 'preview', unknown: 'unknown' };

function SourceBadge({ source }: { source: ModelSource | string | null | undefined }) {
  // Absent source keeps the historical "未调用" reading; an explicit unknown value is shown as 未提供.
  const key = source === 'llm' || source === 'fallback' || source === 'code' || source === 'preview' || source === 'unknown' ? source : 'code';
  return <span className={`decision-badge source-${sourceClasses[key] ?? 'code'}`}>{sourceLabels[key] ?? key}</span>;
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

function laneText(lanes: { busy: number; max: number }): string {
  if (lanes.max > 0) return `${lanes.busy}/${lanes.max}`;
  return lanes.busy > 0 ? `${lanes.busy} / 上限未提供` : '0 / 上限未提供';
}

function lastText(row: AgentEffect): string {
  const channel = row.last_channel ? `${channelIcons[row.last_channel] ?? '◈'} ${channelLabels[row.last_channel] ?? row.last_channel}` : '通道未提供';
  return `${row.last_action ?? '动作未提供'} · ${channel} · ${fmtLatency(row.last_latency_ms)}`;
}

/** Read-only per-agent effect table; excluded residents still appear, labelled. */
function EffectTable({ report, error, snapshot, selected, onSelect, thinkingIds, excluded }: {
  report: PerAgentEffect | null; error: string; snapshot: BackendSnapshot; selected: string | null;
  onSelect: (id: string) => void; thinkingIds: string[]; excluded: string[];
}) {
  const excludedSet = new Set(excluded);
  const summary = summarizeEffects(report);
  const byId = new Map((report?.agents ?? []).map(row => [row.agent_id, row] as const));
  // Residents keep the snapshot order; backend-only IDs are appended afterwards.
  const order = [...snapshot.agents.map(agent => agent.id), ...(report?.agents ?? []).map(row => row.agent_id), ...excluded]
    .filter((id, index, all) => all.indexOf(id) === index);
  const entries = order
    .map(id => ({ id, row: byId.get(id) ?? null }))
    .filter(entry => entry.row !== null || excludedSet.has(entry.id));
  if (!report && error) {
    return <p className="decision-empty">每智能体效应接口不可用：{error}。可能是后端尚未提供 /api/agent-integration/model-per-agent（404）或轮询中断；上方模型决策数据不受影响。</p>;
  }
  if (!report) return <p className="decision-empty">每智能体效应加载中…（等待后端首次返回 /api/agent-integration/model-per-agent）</p>;
  if (entries.length === 0) {
    return <p className="decision-empty">后端未返回任何每智能体效应记录：本局尚无派发（自动派发未开启或没有合法候选），也没有被排除的居民。{error && <><br />最近一次刷新失败：{error}（显示上一次成功数据）</>}</p>;
  }
  return <>
    <div className="decision-effect-summary">
      总派发 {summary.dispatches} · 实际模型 {summary.llm} 次（{pct(summary.llm_share)}） · 规则回退 {summary.fallback} · 采用 {summary.applied}（{pct(summary.applied_rate)}） · 拒绝 {summary.rejected} · 与兜底不同 {summary.diverged}
      {summary.unknown > 0 ? ` · 未知来源 ${summary.unknown}` : ''}
      {error ? <span className="decision-effect-stale"> · 最近一次刷新失败：{error}（显示上一次成功数据）</span> : null}
    </div>
    <div className="effect-table">
      <div className="effect-row head">
        <span>居民</span><span className="effect-num">派发</span><span>llm 占比</span>
        <span className="effect-num">fallback</span><span className="effect-num">采用</span>
        <span className="effect-num">拒绝</span><span className="effect-num">diverged</span><span>最近 动作 · 通道 · 耗时</span>
      </div>
      {entries.map(({ id, row }) => {
        const resident = snapshot.agents.find(item => item.id === id);
        const color = roleColors[resident?.personality ?? ''] ?? '#677887';
        const thinking = thinkingIds.includes(id) || row?.thinking === true;
        const title = row
          ? `完成 ${row.completed} · llm ${row.source_counts.llm} / fallback ${row.source_counts.fallback} / code ${row.source_counts.code} / 未知 ${row.source_counts.unknown} · 丢弃 ${row.discarded} · 采用率 ${pct(row.applied_rate)} · 最近模拟时间 ${row.last_sim_time === null ? '未提供' : row.last_sim_time}`
          : '后端未返回该居民的每智能体效应记录';
        return <button key={id} className={`effect-row${selected === id ? ' selected' : ''}`} onClick={() => onSelect(id)} title={title}>
          <span className="effect-who">
            <span className="agent-dot" style={{ background: color }}>{displayName(id).slice(0, 1)}</span>
            <span className="name">{displayName(id)}</span>
            {thinking && <span className="effect-tag thinking">思考中</span>}
            {excludedSet.has(id) && <span className="effect-tag excluded">未启用思考</span>}
          </span>
          <span className="effect-num">{row ? row.dispatches : '—'}</span>
          <span className="effect-share">{row ? <><b>{pct(row.llm_share)}</b><span className="effect-meter"><i style={{ width: `${Math.round(clampRatio(row.llm_share) * 100)}%` }} /></span></> : '—'}</span>
          <span className="effect-num">{row ? row.source_counts.fallback : '—'}</span>
          <span className="effect-num">{row ? row.applied : '—'}</span>
          <span className="effect-num">{row ? row.rejected : '—'}</span>
          <span className="effect-num">{row ? row.diverged_from_fallback : '—'}</span>
          <span className="effect-cell-last">{row ? <>{lastText(row)} <SourceBadge source={row.last_source} /></> : '未启用思考'}</span>
        </button>;
      })}
    </div>
  </>;
}

export function ModelDecisionPanel({ status, records, snapshot, selected, onSelect, error, perAgent, perAgentError }: {
  status: ModelStatus | null; records: ModelRecordsExport | null; snapshot: BackendSnapshot;
  selected: string | null; onSelect: (id: string) => void; error: string;
  perAgent: PerAgentEffect | null; perAgentError: string;
}) {
  const detail = status?.automatic_detail;
  const concurrency = useMemo(() => normalizeAutomaticConcurrency(detail), [detail]);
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
  // Concurrency comes from automatic_detail; the per-agent endpoint is a fallback source
  // for lanes and for "thinking" flags when the status payload predates the new fields.
  const thinkingIds = concurrency.thinking_agent_ids.length > 0
    ? concurrency.thinking_agent_ids
    : (perAgent?.agents ?? []).filter(row => row.thinking).map(row => row.agent_id);
  const lanes = concurrency.lanes.max > 0 || concurrency.lanes.busy > 0 ? concurrency.lanes : perAgent?.lanes ?? concurrency.lanes;
  const excludedSet = new Set(concurrency.excluded_agents);
  return <div className="decision-panel">
    <div className="model-disclaimer">只读观察 /api/agent-integration：source=llm 才是真实模型输出；fallback 为模型未选/失败后的规则回退。不显示密钥、提示词全文或任何凭据。</div>
    {!status && <div className="backend-disclaimer">模型决策状态加载中…{error && <p className="backend-error">{error}</p>}</div>}
    {status && <div className="decision-status">
      <div className="decision-chip"><small>自动派发</small><b>{detail?.enabled ? '开启' : '关闭'}</b></div>
      <div className="decision-chip"><small>状态</small><b>{detail?.state ?? '—'}</b></div>
      <div className="decision-chip"><small>并发通道 busy / max</small><b>{laneText(lanes)} <i>思考中 {thinkingIds.length} 人</i></b></div>
      <div className="decision-chip"><small>已派发 / 完成</small><b>{detail?.dispatched_steps ?? '—'} / {detail?.completed_steps ?? '—'} <i>（上限 {detail?.max_steps_per_run ?? '—'}）</i></b></div>
      <div className="decision-chip"><small>SDK 计费尝试</small><b>{status.budget_attempts ?? '—'}</b></div>
      <div className="decision-chip"><small>请求缓存</small><b>{status.request_cache}/{status.request_cache_limit}</b></div>
      <div className="decision-chip"><small>最近来源</small><b>{detail?.last_source ?? '—'}</b></div>
      {detail?.last_reason && <div className="decision-chip"><small>最近原因</small><b>{detail.last_reason}</b></div>}
      {detail?.stop_reason && <div className="decision-chip"><small>停止原因</small><b>{detail.stop_reason}</b></div>}
      {status.runtime_error && <div className="decision-chip"><small>运行时错误</small><b>{status.runtime_error}</b></div>}
    </div>}
    {status && !detail?.enabled && <div className="backend-disclaimer">自动模型提交未开启：请先在「模型设置」配置密钥并启用 SILICON_LLM_AUTO_SUBMIT=1 启动后端。本面板不会发起任何调用。</div>}
    <div className="decision-thinking">
      <span className="thinking-title">并发通道 {laneText(lanes)} · 同时思考</span>
      {thinkingIds.length > 0 ? thinkingIds.map(id => {
        const resident = snapshot.agents.find(item => item.id === id);
        const color = roleColors[resident?.personality ?? ''] ?? '#677887';
        return <span key={id} className="thinking-chip" title={`请求推理中的居民：${id}`}>
          <span className="agent-dot" style={{ background: color }}>{displayName(id).slice(0, 1)}</span>
          {displayName(id)}<i>{roleLabels[resident?.personality as keyof typeof roleLabels] ?? '性格未提供'}</i>
        </span>;
      }) : <span className="thinking-idle">{detail?.enabled ? '当前没有居民在思考（通道空闲或后端未报告）' : '自动派发未开启：不会有居民进入思考'}</span>}
    </div>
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
          <span className="agent-stat">{excludedSet.has(agent.id) ? <span className="effect-tag excluded" title="后端自动派发排除了该居民">未启用思考</span> : d?.thinking ? <span className="thinking-label">思考中…</span> : lastSim === null ? '未派发' : cooldown! > 0 ? `冷却中 ${cooldown!.toFixed(1)}s` : '可思考'}</span>
          <span className="agent-stat">{channel ? <span className="channel-tag">{channelIcons[channel] ?? '◈'} {channelLabels[channel] ?? channel}</span> : '—'}</span>
          <span className="agent-stat">{d?.last_action ?? '—'}</span>
          <span className="agent-stat"><SourceBadge source={d?.last_source} /></span>
          <span className="agent-stat">{fmtLatency(d?.last_latency_wall_ms)}</span>
        </button>;
      })}
    </div>
    <div className="decision-section-title">每智能体效应<span>点击行选中居民 · llm 占比 = 真实模型输出占已结算派发比 · 与兜底不同 = 模型结果偏离代码兜底</span></div>
    <EffectTable report={perAgent} error={perAgentError} snapshot={snapshot} selected={selected} onSelect={onSelect} thinkingIds={thinkingIds} excluded={concurrency.excluded_agents} />
    <div className="decision-section-title">决策流水<span>按请求分组 · 点击展开脱敏 JSON{selected ? ` · 已筛选 ${displayName(selected)}` : ''}</span></div>
    {visibleRequests.length === 0 ? <p className="decision-empty">{selected ? '该居民本局尚无模型决策记录。' : '本局尚无模型决策记录（自动派发未开启或没有合法候选）。'}</p> :
      visibleRequests.map(row => <TimelineRow key={row.requestId} requestId={row.requestId} agentId={row.agentId} stages={row.stages} first={row.first} last={row.last} detail={agentDetail[row.agentId]} thinking={thinkingIds.includes(row.agentId)} />)}
    <div className="decision-legend"><SourceBadge source="llm" />=模型真实输出 · <SourceBadge source="fallback" />=规则回退 · <SourceBadge source="code" />=未调用模型 · <SourceBadge source="unknown" />=来源未提供 · <span className="channel-tag">⚔️ 物理</span><span className="channel-tag">🏛️ 治理</span><span className="channel-tag">💬 消息</span></div>
  </div>;
}
