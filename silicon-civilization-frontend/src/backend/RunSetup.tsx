import type { RunSettings, QuotaMode } from './dto';
import { roleKeys, roleLabels } from './dto';

export const liveModes: { value: QuotaMode; label: string }[] = [
  { value: 'none', label: '无规则' }, { value: 'fixed', label: '固定配额' },
  { value: 'threshold', label: '阈值调节' }, { value: 'negotiated', label: '协商（negotiated）' },
];
export function RunSetup({ settings, onChange, onCreate, busy, compact = false }: {
  settings: RunSettings; onChange: (settings: RunSettings) => void; onCreate: () => void; busy: boolean; compact?: boolean;
}) {
  const total = roleKeys.reduce((sum, role) => sum + settings.roles[role], 0);
  return <div className={`backend-setup ${compact ? 'backend-setup-compact' : 'entry-form'}`}>
    <div className="backend-disclaimer"><b>真实后端联机 · 手动 Mock 验收</b><br/>非正式实验、非 LLM、无自动结盟策略。固定 full 场景 / 12 人 / 600 秒 / 后端默认生态；掠食者与 reference_groups 均关闭。</div>
    <div className="entry-form-grid">
      <label>随机种子 <small>0 ～ 4294967295</small><input type="number" min="0" max="4294967295" step="1" value={settings.seed} disabled={busy} onChange={e => onChange({ ...settings, seed: Number(e.target.value) })}/></label>
      <label>治理模式<select value={settings.mode} disabled={busy} onChange={e => onChange({ ...settings, mode: e.target.value as QuotaMode })}>{liveModes.map(mode => <option key={mode.value} value={mode.value}>{mode.label}</option>)}</select></label>
      {!compact && <><label>模拟时长<input value="600 秒（后端固定）" disabled/></label><label>居民数量<input value="12 人（后端固定）" disabled/></label></>}
    </div>
    <fieldset className="roles-fieldset"><legend>性格配比 · 合计 {total} / 12</legend><div className="roles-grid">{roleKeys.map(role => <label key={role}>{roleLabels[role]}<input type="number" min="0" max="12" step="1" disabled={busy} value={settings.roles[role]} onChange={e => onChange({ ...settings, roles: { ...settings.roles, [role]: Number(e.target.value) } })}/></label>)}</div></fieldset>
    <label className="backend-checkbox"><input type="checkbox" checked={settings.drought} disabled={busy} onChange={e => onChange({ ...settings, drought: e.target.checked })}/> 启用后端旱灾</label>
    <p className="hint">人数/时长/资源压力/初始量/再生倍率/旱灾时刻不可自定义，已禁用或隐藏。不推测旱灾倒计时。非协商模式可真实观察，但手动 Mock 禁用。</p>
    <button className="entry-primary" disabled={busy || total !== 12} onClick={onCreate}>{busy ? '等待后端确认…' : compact ? '按以上参数创建新局' : '创建真实联机新局 →'}</button>
  </div>;
}
