/* Reproducible UI smoke test. Requires the ORIGINAL backend on 8765 and Vite preview on 5173.
 * No fixtures, world mutation, model calls, policy scheduling loop, or automatic alliance strategy.
 * UI selections below are explicit TEST steps; a natural-world no_action/rejection is a valid result.
 */
const { chromium } = require('./node-tooling/node_modules/playwright-core');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const out = path.resolve(__dirname, '../.artifacts/browser');
fs.mkdirSync(out, { recursive: true });
const report = { fixture: false, model: false, checks: [], errors: [], frames: [] };
let browser;
(async () => {
  browser = await chromium.launch({ executablePath: 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe', headless: true });
  const context = await browser.newContext({ viewport: { width: 1600, height: 1000 }, acceptDownloads: true });
  const page = await context.newPage();
  const posts = [];
  page.on('pageerror', error => report.errors.push(String(error)));
  page.on('request', req => { if (req.method() === 'POST') posts.push({ url: req.url(), body: req.postDataJSON() }); });
  page.on('websocket', ws => ws.on('framereceived', frame => { try { report.frames.push(JSON.parse(String(frame.payload)).type); } catch {} }));
  await page.addInitScript(() => {
    window.__testSockets = [];
    const Original = window.WebSocket;
    window.WebSocket = class extends Original { constructor(...args) { super(...args); window.__testSockets.push(this); } };
  });
  const waitBody = async (suffix, action) => {
    const pending = page.waitForResponse(r => r.url().endsWith(suffix) && r.request().method() === 'POST');
    await action();
    const response = await pending;
    assert.ok(response.ok(), `${suffix}: HTTP ${response.status()} ${await response.text()}`);
    return response.json();
  };
  const current = async () => {
    const response = await context.request.get('http://127.0.0.1:5173/api/runs/current');
    assert.ok(response.ok()); return response.json();
  };
  await page.goto('http://127.0.0.1:5173', { waitUntil: 'networkidle' });
  await page.getByRole('button', { name: '进入实验台 →', exact: true }).click();
  await page.getByRole('button', { name: '真实联机（手动 Mock）', exact: true }).click();
  const created = await waitBody('/api/runs', () => page.getByRole('button', { name: '创建真实联机新局 →', exact: true }).click());
  assert.equal(created.status, 'READY'); assert.equal(created.agents.length, 12);
  assert.equal(created.reference_groups, false); assert.equal(created.quota_mode, 'negotiated');
  const creation = posts.find(p => p.url.endsWith('/api/runs')).body;
  assert.deepEqual(Object.keys(creation).sort(), ['scenario','seed','quota_mode','drought','predator','personalities','reference_groups'].sort());
  await page.getByRole('heading', { name: /岛屿观察/ }).waitFor();
  report.checks.push('UI create full/12/negotiated/reference_groups=false; authoritative READY; no auto-start');
  const control = (name) => waitBody(`/api/runs/${created.run_id}/control`, () => page.getByRole('button', { name, exact: true }).click());
  assert.equal((await control('开始')).snapshot.status, 'RUNNING');
  assert.equal((await control('暂停')).snapshot.status, 'PAUSED');
  const paused = await current();
  await page.evaluate(() => new Promise(resolve => setTimeout(resolve, 350)));
  assert.equal((await current()).tick_id, paused.tick_id);
  report.checks.push('UI start/pause ACKs and actual backend tick remains frozen');
  await page.getByRole('button', { name: '手动 Mock', exact: true }).click();
  await page.getByLabel('选择后端居民', { exact: true }).selectOption(created.agents[0].id);
  await page.getByText(/^合法观察：/).waitFor();
  assert.equal(await page.locator('.backend-mock fieldset').evaluate(element => element.disabled), true);
  assert.ok(await page.locator('.backend-mock fieldset select').first().isDisabled());
  assert.equal((await control('继续')).snapshot.status, 'RUNNING');
  await page.waitForFunction(() => !document.querySelector('.backend-mock fieldset')?.disabled);
  assert.equal(await page.locator('.backend-mock fieldset select').first().inputValue(), '');
  await page.locator('.backend-mock fieldset select').first().selectOption('apply');
  const target = page.getByLabel(/观察内的目标 ID/);
  assert.equal(await target.inputValue(), '');
  const candidates = await target.locator('option').evaluateAll(items => items.map(o => o.value).filter(Boolean));
  let step = null;
  if (candidates.length) {
    await target.selectOption(candidates[0]);
    step = await waitBody('/api/agent-integration/steps', () => page.getByRole('button', { name: '仅执行本次明确指定的步骤', exact: true }).click());
    assert.equal(step.run_id, created.run_id); assert.equal(step.agent_id, created.agents[0].id);
    await page.locator('.backend-result pre').waitFor();
    report.naturalMockResult = step.result;
    report.checks.push('UI explicit local-observation apply -> MockPolicy -> original PolicyBridge -> original unmodified result');
  } else {
    report.naturalMockResult = 'No locally visible target: submit correctly disabled; no invented target or fixture';
    assert.ok(await page.getByRole('button', { name: '仅执行本次明确指定的步骤', exact: true }).isDisabled());
  }
  await control('暂停');
  if (step) {
    const body = posts.find(p => p.url.endsWith('/api/agent-integration/steps')).body;
    const replay = await context.request.post('http://127.0.0.1:5173/api/agent-integration/steps', { data: body });
    assert.equal(replay.status(), 200); assert.deepEqual(await replay.json(), step);
    report.checks.push('Same Mock request_id/body replays cached result while PAUSED');
  }
  const socketsBefore = await page.evaluate(() => window.__testSockets.length);
  await page.evaluate(() => window.__testSockets.at(-1).close());
  await page.waitForFunction(n => window.__testSockets.length > n && window.__testSockets.at(-1).readyState === WebSocket.OPEN, socketsBefore);
  await page.getByText('WebSocket 已连接 · 权威后端', { exact: true }).waitFor();
  report.checks.push('Actual WS close -> reconnect + HTTP resample, no demo fallback');
  await page.getByRole('button', { name: /^事件 \d+/ }).click();
  await page.getByText(/真实后端事件；不是 LLM 对话。按 event_id 去重。/).waitFor();
  assert.ok(report.frames.includes('snapshot'));
  const downloadPromise = page.waitForEvent('download');
  await page.getByRole('button', { name: '导出真实后端运行记录', exact: true }).click();
  const download = await downloadPromise;
  await download.saveAs(path.join(out, 'natural-run-export.json'));
  assert.equal(await download.failure(), null);
  assert.ok((await fs.promises.stat(path.join(out, 'natural-run-export.json'))).size > 0);
  assert.ok(await page.getByRole('button', { name: '回看（未接入，已禁用）', exact: true }).isDisabled());
  report.checks.push('Actual event stream and backend export; unsupported replay disabled');
  await page.screenshot({ path: path.join(out, 'live-paused.png'), fullPage: true });
  assert.equal((await control('结束')).snapshot.status, 'FINISHED');
  await page.locator('summary').filter({ hasText: '新局参数（创建才生效）' }).click();
  const replacement = await waitBody('/api/runs', () => page.getByRole('button', { name: '按以上参数创建新局', exact: true }).click());
  assert.notEqual(replacement.run_id, created.run_id); assert.equal(replacement.status, 'READY');
  assert.equal(await page.getByLabel('选择后端居民', { exact: true }).inputValue(), '');
  report.checks.push('UI finish + new run resets identity and selection; original backend owns lifecycle');
  await page.getByRole('button', { name: '返回入口（不会暂停或结束后端）', exact: true }).click();
  await page.getByRole('button', { name: '原独立演示（本地模拟）', exact: true }).click();
  await page.locator('.entry-form button.entry-primary').click();
  await page.locator('.app:not(.backend-app)').waitFor();
  await page.locator('.backend-app').waitFor({ state: 'detached' });
  assert.equal((await current()).run_id, replacement.run_id);
  report.checks.push('Original demo still launchable and does not replace live backend run');
  assert.deepEqual(report.errors, []);
  report.posts = posts;
  report.ok = true;
})().catch(error => { report.ok = false; report.failure = String(error.stack || error); process.exitCode = 1; }).finally(async () => {
  fs.writeFileSync(path.join(out, 'live-browser-result.json'), JSON.stringify(report, null, 2));
  console.log(JSON.stringify(report, null, 2));
  if (browser) await browser.close();
});
