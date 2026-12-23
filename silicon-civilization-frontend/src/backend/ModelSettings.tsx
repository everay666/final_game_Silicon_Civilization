import { useEffect, useState } from 'react';
import { ApiError, modelSettings, updateModelSettings } from './client';
import type { ModelSettings } from './client';
import { normalizeResponseFormat, responseFormatOptions, settingsPayload } from './dto';
import type { ResponseFormat } from './dto';

/**
 * Local-only model settings form. The API key is write-only: it is sent once,
 * never returned by any endpoint, never prefilled and cleared after saving.
 * The response format is configurable because many gateways reject
 * response_format={"type":"json_object"} (streaming 500 / non-streaming 400),
 * and the default must stay "text" (field omitted) for compatibility.
 */
export function ModelSettingsPanel() {
  const [status, setStatus] = useState<ModelSettings | null>(null);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);
  const [driver, setDriver] = useState('openai');
  const [provider, setProvider] = useState('');
  const [model, setModel] = useState('');
  const [baseUrl, setBaseUrl] = useState('');
  const [apiKey, setApiKey] = useState('');
  const [responseFormat, setResponseFormat] = useState<ResponseFormat>('text');

  async function load() {
    try { const next = await modelSettings(); setStatus(next); setError(''); }
    catch (cause) { setStatus(null); setError(String(cause)); }
  }
  useEffect(() => { void load(); }, []);
  useEffect(() => {
    if (status?.configured) {
      setDriver(status.driver ?? 'openai');
      setProvider(status.provider ?? '');
      setModel(status.model ?? '');
      setBaseUrl(status.base_url ?? '');
    }
  }, [status?.configured, status?.driver, status?.provider, status?.model, status?.base_url]);
  // Response format is independent of "configured": a saved choice must survive reloads.
  useEffect(() => { if (status) setResponseFormat(normalizeResponseFormat(status.response_format)); }, [status]);

  async function save() {
    setBusy(true); setError(''); setNotice('');
    const body = settingsPayload({ driver, provider, model, base_url: baseUrl, api_key: apiKey, response_format: responseFormat });
    try {
      const next = await updateModelSettings(body);
      setStatus(next); setApiKey('');
      setNotice(next.persisted ? '已保存：立即生效，并写入本机配置文件（重启后仍保留）。' : '已生效（仅本次运行内存内；后端未配置配置文件路径，未写文件）。');
    } catch (cause) {
      const hint = cause instanceof ApiError && cause.status === 422 ? '；后端可能尚未支持 response_format 字段（旧版后端），请更新后端后重试' : '';
      setError(`${String(cause)}${hint}`);
    }
    finally { setBusy(false); }
  }

  const currentFormat = normalizeResponseFormat(status?.response_format);
  return <div className="model-settings">
    <div className="backend-disclaimer"><b>模型设置 · 立即生效</b><br/>改动对运行中的后端立即生效并保存到本机 llm.local.toml（已被 .gitignore 忽略，不会提交）。API Key 只写不回显：任何查询接口都不会返回密钥值，输入框保存后即清空。</div>
    <div className="entry-form-grid">
      <label>driver<select value={driver} disabled={busy} onChange={e => setDriver(e.target.value)}>
        <option value="openai">openai</option>
        <option value="anthropic">anthropic</option>
        <option value="google-genai">google-genai</option>
      </select></label>
      <label>provider（可选标签）<input value={provider} disabled={busy} placeholder="如 ailab" onChange={e => setProvider(e.target.value)}/></label>
      <label>model<input value={model} disabled={busy} placeholder="gpt-6.1-sol" onChange={e => setModel(e.target.value)}/></label>
      <label>base_url<input value={baseUrl} disabled={busy} placeholder="https://…/v1" onChange={e => setBaseUrl(e.target.value)}/></label>
      <label>返回格式<select value={responseFormat} disabled={busy} onChange={e => setResponseFormat(normalizeResponseFormat(e.target.value))}>
        {responseFormatOptions.map(option => <option key={option.value} value={option.value} title={option.hint}>{option.label}</option>)}
      </select></label>
      <label>api_key（只写不回显）<input type="password" value={apiKey} disabled={busy} autoComplete="off" placeholder="粘贴后点保存" onChange={e => setApiKey(e.target.value)}/></label>
    </div>
    <p className="hint">返回格式 = 请求体里的 <code>response_format</code>。选「纯文本 JSON」时<b>不发送该字段</b>（默认，兼容多数网关）；选 json_object 时发送 <code>{'response_format={"type":"json_object"}'}</code>。<b>网关不支持 json_object 时会返回 500/400，表现为全部规则回退</b>（模型决策流水里 source 全是 fallback、没有 llm）。不确定时请保持默认。</p>
    <button className="entry-primary" disabled={busy} onClick={() => void save()}>{busy ? '保存中…' : '保存设置'}</button>
    {notice && <p className="hint">{notice}</p>}
    {error && <p className="backend-error" role="alert">{error}</p>}
    {status && <div className="backend-disclaimer">
      当前生效：driver={status.driver} · model={status.model} · base_url={status.base_url}<br/>
      返回格式：{currentFormat}{currentFormat === 'text' ? '（不发送 response_format 字段）' : '（发送 {"type":"json_object"}）'}<br/>
      Key 已设置：{status.has_key ? '是' : '否'} · 就绪：{status.ready ? '是' : `否（${status.reasons.join('、') || '未配置'}）`} · 自动提交：{status.automatic ? '开启' : '关闭'}
    </div>}
  </div>;
}
