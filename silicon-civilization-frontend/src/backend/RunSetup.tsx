import type { RunSettings, QuotaMode } from './dto';
import { roleKeys, roleLabels } from './dto';

export const liveModes: { value: QuotaMode; label: string; desc: string }[] = [
  { value: 'none', label: '无规则', desc: '各自争夺 → 群体崩溃' },
  { value: 'fixed', label: '固定配额', desc: '僵化不变 → 群体崩溃' },
  { value: 'threshold', label: '阈值调节', desc: '被动调额 → 群体崩溃' },
  { value: 'negotiated', label: '协商对话（LLM）', desc: '子智能体对话投票 → 有效治理' },
];
export function RunSetup({ settings, onChange, onCreate, busy, compact = false }: {
  settings: RunSettings; onChange: (settings: RunSettings) => void; onCreate: () => void; busy: boolean; compact?: boolean;
}) {
  const total = roleKeys.reduce((sum, role) => sum + settings.roles[role], 0);
  return <div className={`backend-setup ${compact ? 'backend-setup-compact' : 'entry-form'}`}>
    <div className="backend-disclaimer"><b>真实后端联机</b><br/>连接 8765 权威引擎；协商模式启用 LLM 对话议事。居民数量 2~36 人可调；旱灾可开关。</div>
    <div className="entry-form-grid">
      <label>随机种子 <small>0 ～ 4294967295</small><input type="number" min="0" max="4294967295" step="1" value={settings.seed} disabled={busy} onChange={e => onChange({ ...settings, seed: Number(e.target.value) })}/></label>
      <label>治理模式<select value={settings.mode} disabled={busy} onChange={e => onChange({ ...settings, mode: e.target.value as QuotaMode })}>{liveModes.map(mode => <option key={mode.value} value={mode.value} title={mode.desc}>{mode.label}</option>)}</select></label>
      <label>模拟时长<input value="600 秒（固定）" disabled/></label>
    </div>
    <fieldset className="roles-fieldset"><legend>性格配比 · 合计 {total} 人（2~36）</legend><div className="roles-grid">{roleKeys.map(role => <label key={role}>{roleLabels[role]}<input type="number" min="0" max="36" step="1" disabled={busy} value={settings.roles[role]} onChange={e => onChange({ ...settings, roles: { ...settings.roles, [role]: Number(e.target.value) } })}/></label>)}</div></fieldset>
    <label className="backend-checkbox"><input type="checkbox" checked={settings.drought} disabled={busy} onChange={e => onChange({ ...settings, drought: e.target.checked })}/> 启用旱灾</label>
    <button className="entry-primary" disabled={busy || total < 2 || total > 36} onClick={onCreate}>{busy ? '等待后端确认…' : compact ? '按以上参数创建新局' : '创建真实联机新局 →'}</button>
  </div>;
}
