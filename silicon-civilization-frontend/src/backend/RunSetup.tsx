import type { RunSettings, QuotaMode } from './dto';
import { roleKeys, roleLabels } from './dto';

export const liveModes: { value: QuotaMode; label: string; desc: string }[] = [
  { value: 'none', label: '无规则', desc: '自由采集；结果以实际运行记录为准' },
  { value: 'fixed', label: '固定配额', desc: '配额保持不变；结果以实际运行记录为准' },
  { value: 'threshold', label: '阈值调节', desc: '资源阈值触发配额调整' },
  { value: 'negotiated', label: '协商对话', desc: '议事投票；是否使用真实 LLM 取决于模型配置与运行状态' },
];
export function RunSetup({ settings, onChange, onCreate, busy, compact = false }: {
  settings: RunSettings; onChange: (settings: RunSettings) => void; onCreate: () => void; busy: boolean; compact?: boolean;
}) {
  const total = roleKeys.reduce((sum, role) => sum + settings.roles[role], 0);
  const invalidRoles = roleKeys.some(role => !Number.isInteger(settings.roles[role]) || settings.roles[role] < 0 || settings.roles[role] > 36);
  const invalidSeed = !Number.isInteger(settings.seed) || settings.seed < 0 || settings.seed > 4294967295;
  return <div className={`backend-setup ${compact ? 'backend-setup-compact' : 'entry-form'}`}>
    <div className="backend-disclaimer"><b>真实后端联机</b><br/>连接 8765 权威引擎；模型是否实际调用以模型设置/决策记录为准。居民数量 2~36 人可调；旱灾可开关。</div>
    <div className="entry-form-grid">
      <label>随机种子 <small>0 ～ 4294967295</small><input type="number" min="0" max="4294967295" step="1" value={settings.seed} disabled={busy} onChange={e => onChange({ ...settings, seed: Number(e.target.value) })}/></label>
      <label>治理模式<select value={settings.mode} disabled={busy} onChange={e => onChange({ ...settings, mode: e.target.value as QuotaMode })}>{liveModes.map(mode => <option key={mode.value} value={mode.value} title={mode.desc}>{mode.label}</option>)}</select></label>
      <label>模拟时长<input value="600 秒（固定）" disabled/></label>
    </div>
    <fieldset className="roles-fieldset"><legend>性格配比 · 合计 {total} 人（2~36）</legend><div className="roles-grid">{roleKeys.map(role => <label key={role}>{roleLabels[role]}<input type="number" min="0" max="36" step="1" disabled={busy} value={settings.roles[role]} onChange={e => onChange({ ...settings, roles: { ...settings.roles, [role]: Number(e.target.value) } })}/></label>)}</div></fieldset>
    <label className="backend-checkbox"><input type="checkbox" checked={settings.drought} disabled={busy} onChange={e => onChange({ ...settings, drought: e.target.checked })}/> 启用旱灾</label>
    <button className="entry-primary" disabled={busy || invalidSeed || invalidRoles || total < 2 || total > 36} onClick={onCreate}>{busy ? '等待后端确认…' : compact ? '按以上参数创建新局' : '创建真实联机新局 →'}</button>
  </div>;
}
