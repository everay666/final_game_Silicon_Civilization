"""One-shot backend scope acceptance. It never writes the active game or calls a model."""

import argparse
import asyncio
import json
from pathlib import Path
from time import perf_counter

from .demo import ManualTime
from .engine.full_runner import ActiveRunner, RunConfig, run_headless


def _require(condition, message):
    if not condition:
        raise AssertionError(message)


def run_checks():
    from .engine.simulation import create_world, observation, snapshot, step, submit_action, trigger_drought

    results = []

    def check(name, procedure):
        started = perf_counter()
        try:
            detail = procedure()
        except Exception as exc:
            results.append(dict(name=name, passed=False, detail=f"{type(exc).__name__}: {exc}"))
        else:
            results.append(dict(name=name, passed=True, detail=detail))
        results[-1]["elapsed_seconds"] = round(perf_counter() - started, 3)

    def clock():
        time = ManualTime()
        engine = ActiveRunner(RunConfig(scenario="demo"), time)
        first = engine.snapshot()
        engine.start()
        time.advance(.5)
        engine.pump()
        engine.pause()
        frozen = engine.snapshot()
        _require(frozen["tick_id"] == 10 and all(a["position"] != b["position"] for a, b in zip(first["agents"], frozen["agents"])), "移动或固定步错误")
        time.advance(10)
        engine.pump()
        _require(engine.snapshot() == frozen, "暂停期间有变化")
        engine.resume()
        engine.set_speed(.5)
        time.advance(.5)
        engine.pump()
        _require(engine.snapshot()["tick_id"] == 15, "0.5× 或恢复补跑错误")
        engine.set_speed(2)
        time.advance(.5)
        engine.pump()
        _require(engine.snapshot()["tick_id"] == 35, "2× 推进量错误")
        engine.reset()
        reset = engine.snapshot()
        _require(reset["run_id"] != first["run_id"] and reset["agents"] == first["agents"] and reset["status"] == "READY" and reset["tick_id"] == 0, "重置不完整")
        return "0.05 秒固定步；暂停 10 秒不推进；0.5×/2×、回原位、新 ID 均正确"

    def scenario():
        world = create_world("scenario", 6)
        view = snapshot(world)
        _require(len(view["agents"]) == 12 and len(view["resources"]) == 6 and len(view["animals"]) == 4, "默认场景实体数量错误")
        seen = observation(world, "a01")
        _require("water" in seen["self"] and seen["agents"] and all("water" not in a and "food" not in a for a in seen["agents"]), "私有库存过滤失败")
        events = [e for _ in range(240) for e in step(world)]
        _require(snapshot(world)["agents"] != view["agents"], "场景未运行")
        _require(any(e["kind"] == "resource_harvested" for e in events), "没有自然资源采集结算")
        return "12 智能体、6 资源点、4 草食动物；观察隔离，采集有真实事件"

    def conservation():
        world = create_world("water", 5, drought=False)
        world.auto_agents = False
        node = world.waters["w1"]
        world.agents["a01"].position = node.position
        world.agents["a02"].position = node.position
        before = world.agents["a01"].water
        submit_action(world, "a01", {"type": "FETCH_WATER", "target_id": node.id})
        events = [e for _ in range(30) for e in step(world)]
        _require(world.agents["a01"].water > before and any(e["kind"] == "resource_harvested" for e in events), "取水未到个人库存")
        submit_action(world, "a01", {"type": "GIVE", "target_id": "a02", "resource": "water", "amount": 1})
        before = world.agents["a02"].water
        events = [e for _ in range(10) for e in step(world)]
        _require(world.agents["a02"].water > before and any(e["kind"] == "resource_transferred" for e in events), "分享未实际转移")
        ledger = snapshot(world)["ledger"]
        _require(all(abs(item["balance_error"]) < 1e-6 for item in ledger.values()), "资源账本不闭合")
        return "取水、赠送、生存消耗均入账；水与食物账差 < 1e−6"

    def messages():
        from .engine.messages import send_message
        world = create_world("comms", 11, drought=False)
        before = snapshot(world)
        payload = {"scope": "local", "target_id": "a02", "text": "请帮忙观察附近水源"}
        receipt = send_message(world, "a01", payload)
        seen = observation(world, "a02")["messages"]
        _require(seen and seen[0]["event_id"] == receipt["message_id"] and seen[0]["text"] == payload["text"], "合法消息未到收件人")
        _require(not observation(world, "a04")["messages"] and snapshot(world) == before, "通信泄露正文或改动了物理状态")
        try:
            send_message(world, "a01", payload)
        except ValueError:
            pass
        else:
            raise AssertionError("同一时刻重复消息未限频")
        return "定向投递、消息与物理状态隔离、按模拟时间限频"

    def nature():
        world = create_world("drought", 9, drought=False)
        trigger_drought(world, 40)
        try:
            trigger_drought(world, 40)
        except ValueError:
            pass
        else:
            raise AssertionError("重叠旱灾未被拦截")
        events = list(step(world))
        _require(snapshot(world)["drought"] and all(n["regen_rate"] == .2 for n in snapshot(world)["resources"] if n["kind"] == "water"), "旱灾没有按设计降水源再生")
        events.extend(e for _ in range(40) for e in step(world))
        _require(not snapshot(world)["drought"] and all(n["regen_rate"] == .6 for n in snapshot(world)["resources"] if n["kind"] == "water"), "旱灾未恢复")
        _require({"drought_started", "drought_ended"} <= {e["kind"] for e in events}, "旱灾事件缺失")
        return "干预期间水源再生 .6→.2，结束自动恢复；禁止同类重叠"

    def simultaneous():
        world = create_world("conflict", 7, drought=False)
        world.auto_agents = False
        a, b = world.agents["a01"], world.agents["a02"]
        b.position = a.position
        a.hp = b.hp = 15
        submit_action(world, a.id, {"type": "ATTACK", "target_id": b.id})
        submit_action(world, b.id, {"type": "ATTACK", "target_id": a.id})
        events = [e for _ in range(10) for e in step(world)]
        _require(not a.alive and not b.alive and len(world.loot) == 2, "同时间戳动作或死亡遗留错误")
        _require(len([e for e in events if e["kind"] == "death"]) == 2, "死亡应各记录一次")
        for _ in range(2):
            _require(not any(e["kind"] == "death" for e in step(world)), "死亡事件重复")
        return "同 tick 双方动作均可结算；双死亡分别记录且遗留不重复"

    def governance():
        from .verify_governance import exercise_governance
        return exercise_governance(create_world, step)

    def rule_modes():
        from .verify_governance import form_alliance
        states = {}
        for mode in ("none", "fixed", "threshold"):
            world = create_world("modes", 17, quota_mode=mode, drought=False)
            world.auto_agents = False
            form_alliance(world)
            for _ in range(1211):
                step(world)
            states[mode] = world.governance.snapshot()[0]["quotas"].get("water")
        _require(states == {"none": None, "fixed": 4, "threshold": 8}, f"制度模式结果不符：{states}")
        return "同一资源条件下，无配额不限量、固定模式保持 4、阈值模式在议事点自动调至 8"

    def adapter_and_recording():
        from .policy_bridge import PolicyBridge
        from .service import Command, SimulationService

        async def run():
            time = ManualTime()
            service = SimulationService(time, RunConfig(quota_mode="negotiated", reference_groups=False))
            worker = asyncio.create_task(service.run())
            bridge = PolicyBridge(service, concurrency=1, per_run=2, timeout=1.0)
            release = asyncio.Event()
            run_id = service.snapshot["run_id"]

            async def command(action):
                state = service.snapshot
                return await service.submit(Command(state["run_id"], action, state["control_version"], action))

            async def adapter(observation):
                _require(observation["self"]["id"] == "a01", "适配器收到错误观察")
                await release.wait()
                return {"action": "apply", "target_id": "a02"}

            try:
                await command("start")
                task = bridge.schedule("a01", adapter)
                _require(task is not None and bridge.schedule("a02", adapter) is None, "并发限制失效")
                time.advance(0.5)
                for _ in range(50):
                    if service.snapshot["tick_id"] == 10:
                        break
                    await asyncio.sleep(0.01)
                _require(service.snapshot["tick_id"] == 10, "策略等待阻塞了世界")
                await command("pause")
                release.set()
                queued = await task
                _require(queued["type"] == "decision_queued", "暂停期间直接执行了策略结果")
                await command("resume")
                kinds = {e["kind"] for e in service.export(run_id)["events"]}
                _require({"decision_queued", "decision_applied"} <= kinds, "决策应用不能追溯")
                _require(len(service.replay(run_id)["frames"]) >= 3, "未保留控制时点快照")
                await command("reset")
                _require(service.snapshot["run_id"] != run_id and service.export(run_id)["summary"]["run_id"] == run_id, "旧运行记录不能追溯")
            finally:
                await bridge.close()
                worker.cancel()
                await asyncio.gather(worker, return_exceptions=True)

        asyncio.run(run())
        return "慢适配器不阻塞模拟；暂停时缓存、恢复后应用；事件和旧局回放可查询"

    def headless():
        cfg = RunConfig(seed=19, quota_mode="threshold", drought=True)
        phases = []
        final = run_headless(cfg, on_step=lambda w, events: phases.extend(e["kind"] for e in events if e["kind"].startswith("drought_")))
        repeat = run_headless(cfg)
        _require(final == repeat, "同配置同种子没有重现同一结果")
        _require(final["finished"] and final["tick_id"] > 0 and phases == ["drought_started", "drought_ended"], "默认场景未完整观察预设旱灾")
        _require(all(abs(item["balance_error"]) < 1e-6 for item in final["ledger"].values()), "整场资源账不闭合")
        return f"无前端、无模型运行至 {final['sim_time']:.0f} 模拟秒；预设旱灾、账本和同种子结果一致"

    for name, procedure in (("时钟、暂停、变速与重置", clock), ("默认世界及局部观察", scenario),
                            ("取水、赠送与资源账本", conservation), ("消息投递、隔离与限频", messages),
                            ("旱灾降再生并恢复", nature),
                            ("同时事件、死亡与遗留", simultaneous), ("联盟、配额、表决与违规记录", governance),
                            ("无配额、固定与阈值的真实差异", rule_modes),
                            ("异步决策隔离、回放与导出记录", adapter_and_recording),
                            ("整场无界面运行与确定性复现", headless)):
        check(name, procedure)
    return {"passed": all(item["passed"] for item in results), "checks": results,
            "scope": "易天瑞负责的权威后端；正式前端、真实 LLM 策略和科研结论不在本次验收范围。"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="also save a UTF-8 JSON acceptance report")
    args = parser.parse_args()
    report = run_checks()
    rendered = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output is not None:
        args.output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
