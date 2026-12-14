import test from 'node:test';
import assert from 'node:assert/strict';
import { createSimulation, stepSimulation, defaultConfig, validateConfig, formatShareEvent } from './simulation.ts';

test('分享事件只陈述实际转移的资源', () => {
  assert.equal(formatShareEvent('知夏', '慷慨', '青禾', 1.2, 0), '知夏（慷慨型）向青禾分享了1.2 单位食物');
  assert.equal(formatShareEvent('知夏', '慷慨', '青禾', 0, 1.2), '知夏（慷慨型）向青禾分享了1.2 单位水');
  assert.equal(formatShareEvent('知夏', '慷慨', '青禾', 0.02, 0), '知夏（慷慨型）向青禾分享了不足 0.1 单位食物');
  assert.equal(formatShareEvent('知夏', '慷慨', '青禾', 1.2, 0.8), '知夏（慷慨型）向青禾分享了1.2 单位食物和0.8 单位水');
  assert.equal(formatShareEvent('知夏', '慷慨', '青禾', 0, 0), '知夏（慷慨型）未向青禾分享资源');

  for (const scarce of ['food', 'water']) {
    let shareEvent;
    for (let seed = 1; seed <= 100 && !shareEvent; seed++) {
      const s = createSimulation(seed, 'fixed', 1, { population: 2, roles: { 自私: 0, 慷慨: 2, 公平: 0, 惩罚者: 0 } });
      s.animals = [];
      const [giver, needy] = s.agents;
      giver.food = giver.water = 10;
      needy.food = scarce === 'food' ? 2 : 4;
      needy.water = scarce === 'water' ? 2 : 4;
      needy.x = giver.x; needy.z = giver.z;
      const next = stepSimulation(s, .05);
      if (next.shares > 0) shareEvent = next.events.find(e => e.text.includes('分享了'));
    }
    assert.ok(shareEvent, `${scarce} 分享事件应被记录`);
    assert.match(shareEvent.text, scarce === 'food' ? /分享了[\d.]+ 单位食物$/ : /分享了[\d.]+ 单位水$/);
    assert.doesNotMatch(shareEvent.text, /未分享|0\.0 单位/);
  }
});

test('没有任何资源转移时不生成分享事件', () => {
  const s = createSimulation(7, 'fixed', 1, { population: 2, roles: { 自私: 0, 慷慨: 2, 公平: 0, 惩罚者: 0 } });
  s.animals = [];
  const [giver, needy] = s.agents;
  giver.food = giver.water = 0;
  needy.food = needy.water = 0;
  needy.x = giver.x; needy.z = giver.z;
  const next = stepSimulation(s, .05);
  assert.equal(next.shares, 0);
  assert.ok(next.events.every(e => !e.text.includes('分享了')));
});


test('初始地图有十二名居民和六处资源', () => {
  const s = createSimulation(2026);
  assert.equal(s.agents.length, 12);
  assert.equal(s.nodes.filter(n => n.type === 'food').length, 4);
  assert.equal(s.nodes.filter(n => n.type === 'water').length, 2);
});

test('同种子轨迹可重复，步进不修改原快照', () => {
  let a = createSimulation(2026), b = createSimulation(2026);
  const old = JSON.stringify(a);
  a = stepSimulation(a, .05);
  assert.equal(JSON.stringify(createSimulation(2026)), old);
  b = stepSimulation(b, .05);
  assert.deepEqual(a, b);
});

test('居民在整个演示轨迹中始终保持至少一个球直径的间距', () => {
  let s = createSimulation(2026);
  for (let tick = 0; tick < 6000; tick++) {
    s = stepSimulation(s, .05);
    if (tick % 20 !== 0) continue;
    for (let i = 0; i < s.agents.length; i++) for (let j = i + 1; j < s.agents.length; j++) {
      assert.ok(Math.hypot(s.agents[i].x-s.agents[j].x, s.agents[i].z-s.agents[j].z) >= 1.15,
        `tick ${tick}: ${s.agents[i].name} 与 ${s.agents[j].name} 重叠`);
    }
  }
});


test('参数范围与自定义人口/时长/旱灾有效', () => {
  assert.match(validateConfig({...defaultConfig,population:37}), /居民数量/);
  assert.match(validateConfig({...defaultConfig,duration:120,droughtStart:100,droughtDuration:30}), /旱灾持续/);
  const config={...defaultConfig,duration:120,population:8,roles:{自私:2,慷慨:2,公平:2,惩罚者:2},droughtStart:40,droughtDuration:30,pressure:1.4};
  let s=createSimulation(config.seed,config.mode,1,config);
  assert.equal(s.agents.length,8);
  for(let i=0;i<800;i++)s=stepSimulation(s,.05);
  assert.equal(s.drought,true);
  for(let i=800;i<2400;i++)s=stepSimulation(s,.05);
  assert.equal(s.time,120);
  assert.equal(s.drought,false);
  assert.equal(stepSimulation(s,.05),s);
});

test('角色数量严格匹配且同种子分配可复现', () => {
  const roles={自私:1,慷慨:0,公平:3,惩罚者:4};
  const config={...defaultConfig,population:8,roles};
  assert.equal(validateConfig(config),null);
  const a=createSimulation(27,'fixed',1,config),b=createSimulation(27,'fixed',1,config);
  assert.deepEqual(a.agents.map(x=>x.personality),b.agents.map(x=>x.personality));
  for(const kind of Object.keys(roles))assert.equal(a.agents.filter(x=>x.personality===kind).length,roles[kind]);
  assert.match(validateConfig({...config,roles:{...roles,自私:2}}),/之和/);
  assert.match(validateConfig({...config,roles:{...roles,惩罚者:-1}}),/角色数量/);
});

test('初始资源与再生倍率具有实际效果', () => {
  const normal=createSimulation(7),low=createSimulation(7,'fixed',1,{initialResources:.5,regeneration:.5});
  assert.equal(low.nodes[0].amount,normal.nodes[0].amount/2);
  assert.equal(low.nodes[4].amount,normal.nodes[4].amount/2);
  const steppedNormal=stepSimulation(normal,.05),steppedLow=stepSimulation(low,.05);
  assert.ok((steppedLow.nodes[0].amount-low.nodes[0].amount)<(steppedNormal.nodes[0].amount-normal.nodes[0].amount));
  assert.match(validateConfig({...defaultConfig,regeneration:2}),/再生倍率/);
});


test('模拟协商事件记录议事投票决议', () => {
  let s=createSimulation(2026,'council');
  for(let i=0;i<1201;i++)s=stepSimulation(s,.05);
  assert.ok(s.events.some(e=>e.type==='rule' && e.text.includes('配额调整')));
});


test('旱灾边界、终止边界与非负库存', () => {
  let s = createSimulation(42, 'threshold');
  let sawDrought = false;
  for (let i = 0; i < 12000; i++) { s = stepSimulation(s, .05); if (s.drought) sawDrought = true; }
  assert.equal(Math.round(s.time), 600);
  assert.equal(s.drought, false);
  assert.ok(sawDrought);
  for (const a of s.agents) {
    assert.ok(a.health >= 0 && a.food >= 0 && a.water >= 0);
    assert.ok(a.x >= 0 && a.x <= 24 && a.z >= 0 && a.z <= 24);
  }
  for (const n of s.nodes) assert.ok(n.amount >= 0 && n.amount <= n.capacity);
  assert.equal(stepSimulation(s, .05), s);
});
