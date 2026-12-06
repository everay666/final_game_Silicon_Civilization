"use strict";

const byId = id => document.getElementById(id);
const svgNS = "http://www.w3.org/2000/svg";
const labels = {READY: "待开始", RUNNING: "运行中", PAUSED: "已暂停", FINISHED: "已结束"};
const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
const buttons = ["start", "pause", "resume", "finish", "reset", "speed", "verify", "load-full", "load-demo", "seed", "quota-mode", "drought", "include-clock", "inject-drought"];
const quotaLabels = {none: "无配额", fixed: "固定配额", threshold: "阈值调节", negotiated: "协商调节"};
let state = null, wsState = null, connected = false, busy = false, generation = 0;
const fmt = value => Number.isFinite(value) ? value.toFixed(2) : "—";
const list = value => Array.isArray(value) ? value : [];
const isFull = snapshot => snapshot.scenario === "full" || (!snapshot.scenario && Array.isArray(snapshot.resources));

function svg(tag, attrs) {
  const element = document.createElementNS(svgNS, tag);
  for (const [name, value] of Object.entries(attrs)) element.setAttribute(name, value);
  return element;
}

function textList(id, values, empty) {
  byId(id).replaceChildren(...(values.length ? values : [empty]).map(value => {
    const li = document.createElement("li");
    li.textContent = value;
    if (!values.length) li.className = "note";
    return li;
  }));
}

function renderLayer(id, entries, marker) {
  const layer = byId(id);
  const seen = new Set();
  const existing = new Map(Array.from(layer.children, element => [element.getAttribute("data-id"), element]));
  for (const [index, entry] of entries.entries()) {
    if (!Array.isArray(entry.position) || entry.position.length !== 2 || !entry.position.every(Number.isFinite)) continue;
    const key = String(entry.id ?? index);
    const [x, y] = entry.position;
    seen.add(key);
    let group = existing.get(key);
    if (!group) {
      group = svg("g", {"data-id": key});
      group.append(svg("title", {}), marker(entry));
      layer.append(group);
    }
    group.setAttribute("transform", `translate(${x} ${24-y})`);
    group.firstElementChild.textContent = key;
    group.style.opacity = entry.alive === false ? ".5" : "1";
    if (id === "dots") {
      const fill = entry.alive === false ? "#687979" : ({selfish:"#a53c42", generous:"#287543", fair:"#17679a", punisher:"#7753a0"})[entry.personality] || (entry.id === "a01" ? "#17679a" : "#bc5218");
      group.lastElementChild.setAttribute("fill", fill);
      group.lastElementChild.setAttribute("stroke", entry.alliance_id ? "#e4ae21" : "white");
    } else if (id === "animals") {
      group.lastElementChild.setAttribute("fill", entry.alive === false ? "#687979" : "#935021");
    }
  }
  for (const [key, group] of existing) if (!seen.has(key)) group.remove();
}

function updateButtons() {
  for (const id of buttons) byId(id).disabled = !connected || !state || busy;
  if (!connected || !state || busy) return;
  byId("start").disabled = state.status !== "READY";
  byId("pause").disabled = state.status !== "RUNNING";
  byId("resume").disabled = state.status !== "PAUSED";
  byId("speed").disabled = state.status === "FINISHED";
  byId("finish").disabled = !["RUNNING", "PAUSED"].includes(state.status);
  byId("inject-drought").disabled = !isFull(state) || state.status !== "RUNNING" || state.drought === true;
}

function render(next) {
  if (state && next.seq < state.seq) return;
  state = next;
  byId("state").textContent = `${labels[next.status]} · ${next.sim_time.toFixed(2)} 模拟秒 · tick ${next.tick_id} · ${next.speed}×`;
  byId("run-id").textContent = next.run_id;
  byId("export").href = `/api/runs/${encodeURIComponent(next.run_id)}/export`;
  byId("export").hidden = false;
  byId("speed").value = String(next.speed);
  const full = isFull(next);
  const activeDrought = next.drought_active ?? next.drought;
  const config = next.config ?? next;
  const quota = config.quota_mode ?? next.governance?.mode;
  const settings = [full ? "完整场景" : "双点演示"];
  if (full) {
    if (config.seed !== undefined) settings.push(`种子 ${config.seed}`);
    if (quota !== undefined) settings.push(quotaLabels[quota] ?? quota);
    if (typeof activeDrought === "boolean") settings.push(activeDrought ? "旱灾进行中" : "当前无旱灾");
  }
  byId("scenario").textContent = settings.join(" · ");
  byId("demo-paths").style.display = full ? "none" : "";
  const agents = list(next.agents);
  const resources = Array.isArray(next.resources) ? next.resources : [
    ...list(next.plants).map(item => ({...item, kind:"plant"})),
    ...list(next.waters).map(item => ({...item, kind:"water"})),
  ];
  const animals = list(next.animals), loot = list(next.loot);
  const alliances = list(next.alliances ?? next.governance?.alliances);
  byId("obstacles").replaceChildren(...list(next.obstacles).flatMap(({x,y,width,height}) =>
    [x,y,width,height].every(Number.isFinite) ? [svg("rect", {x, y:24-y-height, width, height, fill:"#bac5be"})] : []));
  renderLayer("resources", resources, entry => entry.kind === "water"
    ? svg("path", {d:"M0 -.59 L.59 0 0 .59 -.59 0 Z", fill:"#1477a9", stroke:"white", "stroke-width":.07})
    : svg("rect", {x:-.5,y:-.5,width:1,height:1,rx:.14,fill:"#458650", stroke:"white", "stroke-width":.07}));
  renderLayer("loot", loot, () => svg("path", {d:"M0 -.4 L.12 -.12 .4 0 .12 .12 0 .4 -.12 .12 -.4 0 -.12 -.12 Z", fill:"#804994"}));
  renderLayer("animals", animals, entry => svg("path", {d:"M0 -.42 L.42 .36 -.42 .36 Z", fill:entry.alive === false ? "#687979" : "#935021"}));
  renderLayer("dots", agents, () => svg("circle", {r:.43, "stroke-width":.12}));
  const living = agents.filter(agent => agent.alive === true).length;
  byId("agent-summary").textContent = full && agents.some(a => typeof a.alive === "boolean") ? `存活 ${living} / ${agents.length}` : `${agents.length} 名智能体`;
  textList("positions", agents.map(agent => {
    const [x, y] = list(agent.position);
    const detail = [agent.alive === false ? "死亡" : null, agent.action,
      agent.personality, agent.alliance_id ? `联盟 ${agent.alliance_id}` : null,
      Number.isFinite(agent.hp) ? `生命 ${fmt(agent.hp)}` : null,
      Number.isFinite(agent.stamina) ? `体力 ${fmt(agent.stamina)}` : null,
      Number.isFinite(agent.food) ? `食物 ${fmt(agent.food)}` : null,
      Number.isFinite(agent.water) ? `水 ${fmt(agent.water)}` : null].filter(Boolean);
    return `${agent.id}：(${fmt(x)}, ${fmt(y)})${detail.map(value => ` · ${value}`).join("")}`;
  }), "暂无智能体数据");
  byId("ecology").textContent = full ? `资源点 ${resources.length} · 动物 ${animals.length} · 遗留物 ${loot.length}` : "双点演示不含资源与动物。";
  textList("resource-state", [
    ...resources.map(({id, kind, amount, capacity, regen_rate}) =>
      `${kind === "water" ? "水源" : "植物"} ${id}：${fmt(amount)} / ${fmt(capacity)}${Number.isFinite(regen_rate) ? ` · 再生 ${fmt(regen_rate)}/秒` : ""}`),
    ...animals.map(({id, kind, alive, hp, action}) =>
      `动物 ${id}${kind ? `（${kind}）` : ""}${alive === false ? " · 死亡" : ""}${Number.isFinite(hp) ? ` · 生命 ${fmt(hp)}` : ""}${action ? ` · ${action}` : ""}`),
    ...loot.map(({id, food, water}) => `遗留物 ${id} · 食物 ${fmt(food)} · 水 ${fmt(water)}`),
  ], "暂无资源与生态数据");
  textList("alliance-state", alliances.map(({id, members, quotas, proposal, next_meeting_at}) =>
    `${id}：${list(members).join("、") || "未返回成员"} · 食物配额 ${quotas?.food ?? "—"} · 水配额 ${quotas?.water ?? "—"}${proposal ? " · 有提案" : ""}${Number.isFinite(next_meeting_at) ? ` · 下次议事 ${fmt(next_meeting_at)} 秒` : ""}`), "当前快照没有联盟");
  byId("ledger").textContent = next.ledger || next.governance ? JSON.stringify({ledger:next.ledger, governance:next.governance}, null, 2) : "当前快照未提供账本或治理字段。";
  updateButtons();
}

function connect() {
  const url = new URL("/ws/runs/current", window.location.href);
  url.protocol = location.protocol === "https:" ? "wss:" : "ws:";
  const ws = new WebSocket(url);
  ws.addEventListener("open", () => {
    generation += 1;
    state = wsState = null;
    connected = true;
    byId("connection").textContent = "WebSocket：已连接";
    byId("notice").textContent = "已连接本机后端，可手动操作或一键验收。";
    updateButtons();
  });
  ws.addEventListener("message", event => {
    const message = JSON.parse(event.data);
    if (message.type === "snapshot") {
      wsState = message.snapshot;
      render(wsState);
    }
  });
  ws.addEventListener("close", () => {
    connected = false;
    wsState = null;
    byId("connection").textContent = "WebSocket：断开，正在重连";
    updateButtons();
    setTimeout(connect, 1000);
  });
}

async function request(path, options = {}, timeout = 3500) {
  const response = await fetch(path, {cache: "no-store", signal: AbortSignal.timeout(timeout), ...options});
  const data = await response.json().catch(() => null);
  if (!response.ok) throw new Error(data?.message || (typeof data?.detail === "string" ? data.detail : `请求失败（HTTP ${response.status}）`));
  if (data === null) throw new Error("后端未返回有效的 JSON");
  return data;
}

const post = (path, body) => request(path, {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(body)});

async function loadScene(scenario) {
  const seed = byId("seed").valueAsNumber;
  if (scenario === "full" && !Number.isSafeInteger(seed)) throw new Error("请输入有效的整数种子");
  const epoch = generation;
  const snapshot = await post("/api/runs", scenario === "demo"
    ? {scenario, seed:0, quota_mode:"none", drought:false}
    : {scenario, seed, quota_mode:byId("quota-mode").value, drought:byId("drought").checked});
  if (epoch !== generation || !connected) throw new Error("连接已变更，请核对当前场景后再试");
  render(snapshot);
  return snapshot;
}

async function control(action, speed) {
  if (!state || !connected) throw new Error("后端未连接");
  const url = `/api/runs/${encodeURIComponent(state.run_id)}/${action === "reset" ? "reset" : "control"}`;
  const body = {command_id: crypto.randomUUID(), expected_version: state.control_version};
  if (action !== "reset") body.action = action;
  if (action === "set_speed") body.speed = speed;
  const epoch = generation;
  const ack = await post(url, body);
  if (epoch !== generation || !connected) throw new Error("连接已变更，请核对当前场景后再试");
  render(ack.snapshot);
  return ack.snapshot;
}

async function withControlsLocked(task) {
  busy = true;
  updateButtons();
  try { await task(); }
  catch (error) {
    byId("notice").textContent = error.message;
    try {
      const epoch = generation;
      const snapshot = await request("/api/runs/current");
      if (connected && epoch === generation) render(snapshot);
    } catch { /* reconnect will refresh */ }
  } finally {
    busy = false;
    if (state) byId("speed").value = String(state.speed);
    updateButtons();
  }
}

function manual(action, speed) {
  void withControlsLocked(async () => {
    const next = await control(action, speed);
    byId("notice").textContent = `已确认：${labels[next.status]} · ${next.speed}×`;
  });
}

function check(condition, message) {
  if (!condition) throw new Error(message);
}

const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const current = () => request("/api/runs/current");

async function waitForFrame(run, predicate) {
  const until = performance.now() + 3500;
  while (performance.now() < until) {
    if (!connected) throw new Error("验收期间 WebSocket 已断开");
    if (wsState?.run_id === run.run_id && wsState.seq >= run.seq && predicate(wsState)) return wsState;
    await delay(25);
  }
  throw new Error("未收到预期的实时快照");
}

async function measuredRate(speed) {
  await control("set_speed", speed);
  const before = await current();
  const time = performance.now();
  await delay(1000);
  const after = await current();
  check(after.status === "RUNNING" && after.run_id === before.run_id && after.speed === speed, "测量期间运行状态或倍速发生变化");
  return (after.sim_time - before.sim_time) / ((performance.now() - time) / 1000);
}

async function verifyClock() {
  const results = byId("clock-checks");
  async function item(label, task) {
    const li = document.createElement("li");
    li.textContent = `${label}：检查中`;
    results.append(li);
    try {
      const detail = await task();
      li.textContent = `${label}：通过${detail ? `（${detail}）` : ""}`;
      li.className = "pass";
    } catch (error) {
      li.textContent = `${label}：未通过（${error.message}）`;
      li.className = "fail";
      throw error;
    }
  }

  await item("加载双点时钟场景", async () => {
    const demo = await loadScene("demo");
    check(!isFull(demo) && demo.status === "READY" && demo.tick_id === 0 && demo.agents.length === 2, "双点场景初始状态不正确");
    await waitForFrame(demo, frame => frame.status === "READY");
  });
  const baseline = state;
  let paused;
    await item("开始后两个点都移动", async () => {
      const started = await control("start");
      await waitForFrame(started, frame =>
        frame.status === "RUNNING" && frame.tick_id >= 4 && frame.agents.length === 2 &&
        frame.agents.every((agent, i) => !same(agent.position, baseline.agents[i].position)));
      return "从 WebSocket 观察到坐标变化";
    });
    await item("暂停时位置和时间冻结", async () => {
      paused = await control("pause");
      await waitForFrame(paused, frame => frame.status === "PAUSED");
      await delay(1250);
      const held = await current();
      check(held.status === "PAUSED" && held.run_id === paused.run_id && held.tick_id === paused.tick_id && same(held.agents, paused.agents), "暂停期间状态仍在变化");
      return `停在 ${held.sim_time.toFixed(2)} 秒`;
    });
    await item("继续且不补跑暂停时间", async () => {
      const resumed = await control("resume");
      check(resumed.status === "RUNNING" && resumed.tick_id === paused.tick_id, "继续没有从暂停点起步");
      const time = performance.now();
      const advanced = await waitForFrame(resumed, frame => frame.tick_id > resumed.tick_id);
      check(advanced.sim_time - resumed.sim_time <= (performance.now() - time) / 1000 + 0.35, "继续后模拟时间异常跳跃");
    });
    await item("切换倍速并实测推进速率", async () => {
      const one = await measuredRate(1);
      const two = await measuredRate(2);
      check(one >= 0.70 && one <= 1.30 && two >= 1.50 && two <= 2.50 && two / one >= 1.55, "实测速率偏离预期；请保持页面在前台重试");
      return `1× 实测 ${one.toFixed(2)}，2× 实测 ${two.toFixed(2)} 模拟秒/真实秒`;
    });
    await item("重置回初始位置并换运行 ID", async () => {
      const reset = await control("reset");
      check(reset.run_id !== baseline.run_id && reset.status === "READY" && reset.tick_id === 0 && reset.speed === 1 && same(reset.agents, baseline.agents), "重置后状态不正确");
      await waitForFrame(reset, frame => frame.status === "READY" && frame.tick_id === 0);
    });
}

async function verify() {
  const verdict = byId("verdict");
  const scope = byId("scope");
  const results = byId("checks");
  const live = byId("include-clock").checked;
  results.replaceChildren();
  byId("clock-checks").replaceChildren();
  byId("clock-title").hidden = true;
  scope.hidden = true;
  verdict.className = "";
  verdict.textContent = "后端正在执行隔离检查……";
  let passed = false;
  let backendSummary;
  try {
    const report = await request("/api/acceptance", {}, 30000);
    check(typeof report.passed === "boolean" && Array.isArray(report.checks) && report.checks.length > 0 &&
      report.checks.every(item => typeof item?.name === "string" && typeof item.passed === "boolean"), "后端验收报告缺少有效检查项");
    const count = report.checks.filter(item => item.passed).length;
    passed = report.passed && count === report.checks.length;
    for (const item of report.checks) {
      const li = document.createElement("li");
      li.className = item.passed ? "pass" : "fail";
      li.textContent = `${item.name}：${item.passed ? "通过" : "未通过"}${item.detail ? ` — ${item.detail}` : ""}`;
      results.append(li);
    }
    scope.hidden = typeof report.scope !== "string" || !report.scope;
    scope.textContent = scope.hidden ? "" : `后端声明范围：${report.scope}`;
    backendSummary = `隔离检查 ${count}/${report.checks.length} 通过${!report.passed ? "（后端报告未通过）" : ""}`;
  } catch (error) {
    backendSummary = `隔离检查没有完成：${error.message}`;
  }
  let liveSummary = "";
  if (live) {
    verdict.textContent = `${backendSummary}。正在执行双点实时检查……`;
    byId("clock-title").hidden = false;
    try {
      await verifyClock();
      liveSummary = "；双点实时检查通过";
    } catch (error) {
      passed = false;
      liveSummary = `；双点实时检查未通过：${error.message}`;
      // Keep the failed run visible for inspection rather than overwrite it again.
    }
  }
  verdict.className = passed ? "pass" : "fail";
  verdict.textContent = `${passed ? "验收通过" : "验收未通过"}：${backendSummary}${liveSummary}。`;
}

function switchScene(scenario) {
  void withControlsLocked(async () => {
    const snapshot = await loadScene(scenario);
    byId("notice").textContent = `已加载${isFull(snapshot) ? "完整场景" : "双点演示"}。点「开始」观察运行。`;
  });
}

byId("scene-form").addEventListener("submit", event => { event.preventDefault(); switchScene("full"); });
byId("load-demo").addEventListener("click", () => switchScene("demo"));
for (const id of ["start", "pause", "resume", "finish", "reset"]) byId(id).addEventListener("click", () => manual(id));
byId("inject-drought").addEventListener("click", () => void withControlsLocked(async () => {
  const epoch = generation;
  const ack = await post(`/api/runs/${encodeURIComponent(state.run_id)}/events`, {
    command_id: crypto.randomUUID(), expected_version: state.control_version, duration_ticks: 300,
  });
  if (epoch !== generation || !connected) throw new Error("连接已变更，请核对当前场景后再试");
  render(ack.snapshot);
  byId("notice").textContent = "旱灾已排入下一仿真步，持续 15 模拟秒。此局含人工干预。";
}));
byId("speed").addEventListener("change", event => manual("set_speed", Number(event.target.value)));
byId("verify").addEventListener("click", () => void withControlsLocked(verify));
connect();
