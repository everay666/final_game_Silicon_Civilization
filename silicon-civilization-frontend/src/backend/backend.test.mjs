import test from 'node:test';
import assert from 'node:assert/strict';
import { acceptsCreateResponse, acceptsSnapshot, clampCount, clampRatio, creationPayload, defaultRunSettings, eligibleReason, mergeEvents, mockPayload, normalizeAutomaticConcurrency, normalizeResponseFormat, normalizeSource, parseDeliberation, parseLanes, parsePerAgentEffect, parseSnapshot, responseFormatOptions, sameMockScope, settingsPayload, summarizeEffects } from './dto.ts';
import { ApiError, TransportError, controlRun, createRun, mockStep, observation, requestId, updateModelSettings } from './client.ts';

const snapshot = (overrides = {}) => ({ schema_version: '0.2', run_id: 'run_alpha', seq: 20, control_version: 3, scenario: 'full', status: 'RUNNING', quota_mode: 'negotiated', reference_groups: false, agents: [{ id: 'resident_string', position: [2, 4], hp: 100, stamina: 100, alive: true }], ...overrides });

test('creation sends exactly supported full scenario fields and 2-36 English personalities', () => {
  const body = creationPayload(defaultRunSettings);
  assert.deepEqual(Object.keys(body).sort(), ['scenario', 'seed', 'quota_mode', 'drought', 'predator', 'personalities', 'reference_groups'].sort());
  assert.equal(body.scenario, 'full'); assert.equal(body.quota_mode, 'negotiated'); assert.equal(body.personalities.length, 12);
  assert.deepEqual(body.personalities, ['selfish', 'selfish', 'selfish', 'generous', 'generous', 'generous', 'fair', 'fair', 'fair', 'punisher', 'punisher', 'punisher']);
  assert.equal(body.reference_groups, false); assert.equal(body.predator, false);
  assert.equal(creationPayload({ ...defaultRunSettings, roles: { ...defaultRunSettings.roles, fair: 4 } }).personalities.length, 13);
  assert.throws(() => creationPayload({ ...defaultRunSettings, roles: { ...defaultRunSettings.roles, fair: 28 } }), /2~36/);
  assert.throws(() => creationPayload({ ...defaultRunSettings, seed: -1 }));
});
test('wire IDs and positions are not converted to the standalone simulation contract', () => {
  const parsed = parseSnapshot(snapshot());
  assert.equal(parsed.agents[0].id, 'resident_string'); assert.deepEqual(parsed.agents[0].position, [2, 4]);
  assert.equal(parsed.agents[0].stamina, 100); assert.equal(parsed.agents[0].energy, undefined);
  assert.throws(() => parseSnapshot(snapshot({ agents: [{ id: 1, position: [2, 4] }] })));
  assert.throws(() => parseSnapshot(snapshot({ agents: [{ id: 'a', position: { x: 2, y: 4 } }] })));
  assert.throws(() => parseSnapshot(snapshot({ schema_version: '1.0' })));
});
test('missing fields remain absent rather than invented zero facts', () => {
  const parsed = parseSnapshot(snapshot({ agents: [{ id: 'a' }] }));
  assert.equal('hp' in parsed.agents[0], false); assert.equal('alive' in parsed.agents[0], false);
  assert.equal('resources' in parsed, false); assert.equal('governance' in parsed, false); assert.equal('sim_time' in parsed, false);
});
test('stream ordering uses seq, never control_version or tick', () => {
  const current = snapshot();
  assert.equal(acceptsSnapshot(current, snapshot({ seq: 21, control_version: 3, tick_id: 0 })), true);
  assert.equal(acceptsSnapshot(current, snapshot({ seq: 19, control_version: 99 })), false);
  assert.equal(acceptsSnapshot(current, snapshot({ seq: 20, control_version: 4 })), false);
  assert.equal(acceptsSnapshot(current, snapshot({ run_id: 'new_run', seq: 22 })), true);
});
test('resample allows true restart but never restores a slow old GET after WS/new-run ack', () => {
  const before = snapshot();
  const restarted = snapshot({ run_id: 'restart_run', seq: 1, control_version: 0 });
  assert.equal(acceptsSnapshot(before, restarted, before), true);
  const advancedByWS = snapshot({ run_id: 'new_run', seq: 25 });
  assert.equal(acceptsSnapshot(advancedByWS, snapshot({ seq: 21 }), before), false);
  assert.equal(acceptsSnapshot(advancedByWS, restarted, before), false);
  assert.equal(acceptsSnapshot(advancedByWS, snapshot({ seq: 30 }), before), true);
});
test('late creation response cannot replace a restarted or unrelated run despite its higher seq', () => {
  const created = snapshot({ run_id: 'created_by_old_process', seq: 501 });
  const restarted = snapshot({ run_id: 'new_server_run', seq: 1 });
  assert.equal(acceptsSnapshot(restarted, created), true); // seq alone is insufficient across processes.
  assert.equal(acceptsCreateResponse(restarted, 'initiating_old_run', created), false);
  assert.equal(acceptsCreateResponse(snapshot({ run_id: 'initiating_old_run', seq: 500 }), 'initiating_old_run', created), true);
  assert.equal(acceptsCreateResponse(snapshot({ run_id: created.run_id, seq: 500 }), 'initiating_old_run', created), true);
  assert.equal(acceptsCreateResponse(snapshot({ run_id: created.run_id, seq: 502 }), 'initiating_old_run', created), false);
  assert.equal(acceptsCreateResponse(snapshot({ run_id: 'other_viewer_run', seq: 100 }), 'initiating_old_run', created), false);
});
test('Mock result scope rejects changed run or changed selected resident', () => {
  const submitted = { run: 'run_1', selected: 'a' };
  assert.equal(sameMockScope({ ...submitted }, submitted), true);
  assert.equal(sameMockScope({ run: 'run_2', selected: 'a' }, submitted), false);
  assert.equal(sameMockScope({ run: 'run_1', selected: 'b' }, submitted), false);
  assert.equal(sameMockScope({ run: 'run_1', selected: null }, submitted), false);
});
test('events deduplicate across reconnect batches and reject another run', () => {
  const a = { event_id: 'e_1', run_id: 'run_alpha', kind: 'governance_application' };
  const b = { event_id: 'e_2', run_id: 'run_alpha', kind: 'governance_vote' };
  assert.deepEqual(mergeEvents([a], [a, b, { event_id: 'old', run_id: 'other' }], 'run_alpha'), [a, b]);
});
test('Mock requires explicit native payload, never propose or default IDs/vote', () => {
  assert.deepEqual(mockPayload('apply', 'real_neighbor', '', '', ''), { action: 'apply', target_id: 'real_neighbor' });
  assert.deepEqual(mockPayload('accept', '', 'real_app', '', ''), { action: 'accept', application_id: 'real_app' });
  assert.deepEqual(mockPayload('join', '', 'real_app', '', ''), { action: 'join', application_id: 'real_app' });
  assert.deepEqual(mockPayload('vote', '', '', 'real_proposal', 'abstain'), { action: 'vote', proposal_id: 'real_proposal', vote: 'abstain' });
  for (const args of [['', '', '', '', ''], ['apply', '', '', '', ''], ['propose', 'a', '', '', ''], ['vote', '', '', 'p', '']]) assert.throws(() => mockPayload(...args));
});
test('eligibility disables non-negotiated, paused, demo and reference groups', () => {
  assert.equal(eligibleReason(snapshot()), null);
  for (const override of [{ quota_mode: 'fixed' }, { status: 'PAUSED' }, { scenario: 'demo' }, { reference_groups: true }, { reference_groups: undefined }]) assert.ok(eligibleReason(snapshot(override)));
});
test('HTTP controls use exact command_id and control_version; no implicit retries', async () => {
  const saved = globalThis.fetch; const calls = [];
  try {
    globalThis.fetch = async (url, init) => { calls.push([url, JSON.parse(init.body)]); return new Response(JSON.stringify({ type: 'control_ack', snapshot: snapshot({ seq: 21, control_version: 4 }) }), { status: 200 }); };
    const body = { command_id: 'unique_same_id', expected_version: 3, action: 'pause' };
    assert.equal((await controlRun('run_alpha', body)).control_version, 4);
    assert.deepEqual(calls, [['/api/runs/run_alpha/control', body]]);
    globalThis.fetch = async () => { calls.push('conflict'); return new Response(JSON.stringify({ code: 'stale_version', message: 'stale' }), { status: 409 }); };
    await assert.rejects(controlRun('run_alpha', body), error => error instanceof ApiError && error.status === 409);
    assert.equal(calls.length, 2);
  } finally { globalThis.fetch = saved; }
});
test('network failure is distinguished and explicit retry can reuse exact command body', async () => {
  const saved = globalThis.fetch; const calls = [];
  const body = { command_id: 'retry_original_id', expected_version: 3, action: 'pause' };
  try {
    globalThis.fetch = async (_url, init) => { calls.push(JSON.parse(init.body)); throw new TypeError('network disconnected'); };
    await assert.rejects(controlRun('run_alpha', body), error => error instanceof TransportError);
    assert.equal(calls.length, 1);
    globalThis.fetch = async (_url, init) => { calls.push(JSON.parse(init.body)); return new Response(JSON.stringify({ type: 'control_ack', snapshot: snapshot() })); };
    await controlRun('run_alpha', body);
    assert.deepEqual(calls, [body, body]);
  } finally { globalThis.fetch = saved; }
});
test('Mock HTTP sends only native user payload, not viewer or policy inputs', async () => {
  const saved = globalThis.fetch; let captured;
  try {
    globalThis.fetch = async (url, init) => { captured = { url, body: JSON.parse(init.body) }; return new Response(JSON.stringify({ type: 'mock_step_result', run_id: 'r', agent_id: 'a', request_id: 'req_1', result: { type: 'adapter_no_action' } })); };
    await mockStep('r', 'a', 'req_1', { action: 'vote', proposal_id: 'actual', vote: 'no' });
    assert.deepEqual(captured, { url: '/api/agent-integration/steps', body: { run_id: 'r', agent_id: 'a', request_id: 'req_1', payload: { action: 'vote', proposal_id: 'actual', vote: 'no' }, ttl_ticks: 200 } });
    const id = requestId(); assert.match(id, /^[a-zA-Z0-9_-]{1,80}$/); assert.notEqual(id, requestId());
  } finally { globalThis.fetch = saved; }
});
test('observation uses explicit run and agent; 404 is surfaced, never demo fallback', async () => {
  const saved = globalThis.fetch; const calls = [];
  try {
    globalThis.fetch = async url => { calls.push(url); return new Response(JSON.stringify({ message: 'not installed' }), { status: 404 }); };
    await assert.rejects(observation('real/run', 'real agent'), error => error instanceof ApiError && error.status === 404);
    assert.deepEqual(calls, ['/api/runs/real%2Frun/agents/real%20agent/observation']);
    await assert.rejects(createRun(defaultRunSettings), error => error instanceof ApiError && error.status === 404);
    assert.equal(calls.length, 2);
  } finally { globalThis.fetch = saved; }
});
test('unknown decision sources become unknown instead of being guessed as code', () => {
  assert.equal(normalizeSource('llm'), 'llm');
  assert.equal(normalizeSource('fallback'), 'fallback');
  assert.equal(normalizeSource('code'), 'code');
  for (const value of [undefined, null, '', 'LLM', 'rules', 3, {}]) assert.equal(normalizeSource(value), 'unknown');
});
test('deliberation window parses defensively; older snapshots are simply not frozen', () => {
  assert.deepEqual(parseDeliberation(undefined), { enabled: false, frozen: false, stalls: 0, stalled_seconds: 0 });
  assert.deepEqual(parseDeliberation({ frozen: 'yes', stalls: 2.9, stalled_wall_seconds: '1.2' }),
    { enabled: false, frozen: false, stalls: 2, stalled_seconds: 0 });
  assert.deepEqual(parseDeliberation({ enabled: true, frozen: true, stalls: 7, stalled_wall_seconds: 12.34 }),
    { enabled: true, frozen: true, stalls: 7, stalled_seconds: 12.34 });
  // The snapshot keeps the raw block; the parser is the only place that decides.
  assert.equal(parseSnapshot(snapshot({ deliberation: { enabled: true, frozen: true } })).deliberation.frozen, true);
});
test('concurrency counters clamp and the legacy single thinking_agent_id is promoted', () => {
  assert.deepEqual(parseLanes({ busy: 3.9, max: 12.2 }), { busy: 3, max: 12 });
  assert.deepEqual(parseLanes({ busy: 99, max: 4 }), { busy: 4, max: 4 });
  assert.deepEqual(parseLanes({ busy: -5, max: 'x' }), { busy: 0, max: 0 });
  assert.deepEqual(parseLanes(undefined), { busy: 0, max: 0 });
  assert.equal(clampCount(-2.7), 0); assert.equal(clampCount(3.9, 3), 3);
  assert.equal(clampCount(Number.NaN), 0); assert.equal(clampCount('7'), 0);
  assert.equal(clampRatio(1.7), 1); assert.equal(clampRatio(-0.5), 0); assert.equal(clampRatio('0.4'), 0);
  const modern = normalizeAutomaticConcurrency({ thinking_agent_ids: ['a01', 'a02', 'a01'], lanes_busy: 2, max_lanes: 12, excluded_agents: ['a03', 4, 'a03'], thinking_agent_id: 'a09' });
  assert.deepEqual(modern.thinking_agent_ids, ['a01', 'a02']); // deduped; explicit list wins over the legacy field
  assert.deepEqual(modern.lanes, { busy: 2, max: 12 });
  assert.deepEqual(modern.excluded_agents, ['a03']);
  const legacy = normalizeAutomaticConcurrency({ thinking_agent_id: 'a05' });
  assert.deepEqual(legacy.thinking_agent_ids, ['a05']);
  assert.deepEqual(legacy.lanes, { busy: 0, max: 0 });
  assert.deepEqual(normalizeAutomaticConcurrency(null), { thinking_agent_ids: [], lanes: { busy: 0, max: 0 }, excluded_agents: [] });
});
test('per-agent effect parser keeps safe defaults, unknown sources and derived shares', () => {
  const report = parsePerAgentEffect({
    run_id: 'run_alpha', lanes: { busy: 2, max: 12 },
    agents: [
      { agent_id: 'a02', dispatches: 1, source_counts: { llm: 0, fallback: 1, code: 0 }, last_source: 'rules' },
      { agent_id: 'a01', dispatches: 4, completed: 3, source_counts: { llm: 3, fallback: 1, code: 0 }, applied: 2, rejected: 1, discarded: 1, diverged_from_fallback: 2, last_source: 'llm', last_action: 'join', last_channel: 'governance', last_latency_ms: 812, thinking: true, last_sim_time: 41.5 },
      { agent_id: 'a01', dispatches: 5, source_counts: { llm: 4, fallback: 1, code: 0 }, applied: 3, last_source: 'llm' }, // duplicate ID keeps the last row
      { agent_id: '', dispatches: 9 }, { dispatches: 2 }, 'not-an-object',
    ],
  });
  assert.equal(report.run_id, 'run_alpha');
  assert.deepEqual(report.lanes, { busy: 2, max: 12 });
  assert.deepEqual(report.agents.map(row => row.agent_id), ['a01', 'a02']); // dispatch-desc; malformed rows dropped
  const top = report.agents[0];
  assert.equal(top.dispatches, 5); assert.equal(top.applied, 3); assert.equal(top.completed, 0);
  assert.ok(Math.abs(top.llm_share - 0.8) < 1e-9); // derived 4/5, no invented share
  assert.ok(Math.abs(top.applied_rate - 0.6) < 1e-9);
  assert.equal(top.thinking, false); assert.equal(top.last_latency_ms, null); assert.equal(top.last_sim_time, null);
  const second = report.agents[1];
  assert.equal(second.last_source, 'unknown'); assert.equal(second.llm_share, 0);
  assert.equal(second.applied, 0); assert.equal(second.applied_rate, 0);
  assert.deepEqual(parsePerAgentEffect(null), { run_id: '', lanes: { busy: 0, max: 0 }, agents: [] });
  assert.deepEqual(parsePerAgentEffect({ agents: 'nope' }).agents, []);
});
test('effect summary aggregates counts without inventing rates', () => {
  const report = parsePerAgentEffect({ agents: [
    { agent_id: 'a01', dispatches: 4, source_counts: { llm: 3, fallback: 1 }, applied: 2, rejected: 1, diverged_from_fallback: 2 },
    { agent_id: 'a02', dispatches: 2, source_counts: { llm: 0, fallback: 1, code: 1 }, applied: 1, last_source: 'code' },
  ] });
  const summary = summarizeEffects(report);
  assert.deepEqual({ dispatches: summary.dispatches, applied: summary.applied, rejected: summary.rejected, llm: summary.llm, fallback: summary.fallback, code: summary.code, diverged: summary.diverged },
    { dispatches: 6, applied: 3, rejected: 1, llm: 3, fallback: 2, code: 1, diverged: 2 });
  assert.ok(Math.abs(summary.llm_share - 0.5) < 1e-9);
  assert.ok(Math.abs(summary.applied_rate - 0.5) < 1e-9);
  assert.equal(summarizeEffects(null).dispatches, 0);
  assert.equal(summarizeEffects(undefined).llm_share, 0);
});
test('response format defaults to text unless json_object was explicitly chosen', () => {
  for (const value of [undefined, null, '', 'text', 'TEXT', 'json', 'json_schema', 1, {}, []]) assert.equal(normalizeResponseFormat(value), 'text');
  assert.equal(normalizeResponseFormat('json_object'), 'json_object');
  assert.equal(normalizeResponseFormat(' JSON_OBJECT '), 'json_object');
  assert.deepEqual(responseFormatOptions.map(option => option.value), ['text', 'json_object']);
  assert.match(responseFormatOptions[0].label, /默认/); // text must stay the default option
  assert.match(responseFormatOptions[1].label, /json_object/);
});
test('model settings payload carries the response format choice into the POST body', async () => {
  assert.deepEqual(
    settingsPayload({ driver: 'openai', provider: '  ailab ', model: ' gpt-6.1-sol ', base_url: ' https://gw/v1 ', api_key: 'dummy-key', response_format: 'json_object' }),
    { driver: 'openai', provider: 'ailab', model: 'gpt-6.1-sol', base_url: 'https://gw/v1', api_key: 'dummy-key', response_format: 'json_object' });
  // Blank fields are omitted (never blanking stored values); the format is always submitted.
  assert.deepEqual(Object.keys(settingsPayload({})), ['response_format']);
  assert.equal(settingsPayload({}).response_format, 'text');
  assert.equal(settingsPayload({ response_format: 'unexpected' }).response_format, 'text');
  const saved = globalThis.fetch; let captured;
  try {
    globalThis.fetch = async (url, init) => {
      captured = { url, method: init.method, body: JSON.parse(init.body) };
      return new Response(JSON.stringify({ profile: 'default', configured: true, enabled: true, driver: 'openai', provider: null, model: null, base_url: null, has_key: true, ready: true, reasons: [], automatic: true, response_format: 'text' }));
    };
    const status = await updateModelSettings(settingsPayload({ response_format: 'json_object' }));
    assert.deepEqual(captured, { url: '/api/agent-integration/model-settings', method: 'POST', body: { response_format: 'json_object' } });
    assert.equal(normalizeResponseFormat(status.response_format), 'text');
  } finally { globalThis.fetch = saved; }
});
