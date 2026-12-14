import test from 'node:test';
import assert from 'node:assert/strict';
import { acceptsCreateResponse, acceptsSnapshot, creationPayload, defaultRunSettings, eligibleReason, mergeEvents, mockPayload, parseSnapshot, sameMockScope } from './dto.ts';
import { ApiError, TransportError, controlRun, createRun, mockStep, observation, requestId } from './client.ts';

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
