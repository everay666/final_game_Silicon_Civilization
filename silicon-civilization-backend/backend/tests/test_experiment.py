"""实验记录与统计模块验收（翁琦凯负责部分）。

覆盖：单场产物齐全、账本闭合、基尼系数、跑批汇总与确定性、记录器容量兜底。
"""

import json
import tempfile
import unittest
from pathlib import Path

from backend.app.engine.full_runner import RunConfig
from backend.app.engine.simulation import create_world, snapshot, step
from backend.app.experiment.batch import ExperimentSpec, run_batch, run_single
from backend.app.experiment.metrics import gini, reconcile_ledger, _llm_usage
from backend.app.experiment.recorder import RunRecorder, summary_row


class ExperimentTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _spec(self, mode="fixed", seeds=(1,)):
        return ExperimentSpec(quota_mode=mode, seeds=seeds, drought=False)

    def test_single_run_writes_config_events_metrics_summary(self):
        result = run_single(self._spec("fixed"), 1, self.out, end_tick=600)
        self.assertEqual(result["status"], "ok", result["error"])
        run_dir = self.out / "runs" / result["run_id"]
        for name in ("config.json", "events.jsonl", "metrics.json", "summary.json"):
            self.assertTrue((run_dir / name).exists(), f"missing {name}")

        metrics = result["metrics"]
        self.assertEqual(metrics["run_id"], result["run_id"])
        self.assertGreater(len(metrics["events"] if "events" in metrics else metrics["series"]), 0)
        summary = result["summary"]
        self.assertEqual(summary["alive_at_end"], metrics["survival"]["alive_at_end"])
        # 未全灭时存活人秒必须为正；账本差值在容差以内。
        self.assertGreater(summary["survival_person_seconds"], 0)
        self.assertLess(summary["ledger_max_error"], 1e-6)

    def test_ledger_reconciliation_matches_engine_snapshot(self):
        world = create_world("ledger", 5, quota_mode="fixed", drought=False)
        for _ in range(400):
            step(world)
        ledger = reconcile_ledger(world)
        snap = snapshot(world)["ledger"]
        for resource, entry in ledger.items():
            self.assertAlmostEqual(entry.balance_error, snap[resource]["balance_error"], places=10)
            self.assertAlmostEqual(entry.current, snap[resource]["current"], places=10)

    def test_gini_known_values(self):
        self.assertEqual(gini([0, 0, 0]), 0.0)
        self.assertEqual(gini([10, 10, 10]), 0.0)
        # 两人无收入、一人 10：基尼系数为 2/3。
        self.assertAlmostEqual(gini([0, 0, 10]), 2 / 3, places=6)
        self.assertAlmostEqual(gini([1, 2, 3, 4]), 0.25, places=6)

    def test_batch_two_modes_seeds_and_determinism(self):
        specs = [self._spec(mode, (1, 2)) for mode in ("none", "fixed")]
        first = run_batch(specs, self.out, end_tick=600)
        self.assertEqual(len(first.runs), 4)
        self.assertEqual(len(first.failed()), 0)
        summary_csv = (self.out / "summary.csv").read_text(encoding="utf-8")
        self.assertEqual(summary_csv.count("\n"), 5)  # 表头 + 4 行
        comparison = first.comparison
        self.assertEqual(set(comparison["modes"]), {"none", "fixed"})
        for mode, block in comparison["modes"].items():
            self.assertEqual(block["runs"], 2)

        # 同配置同种子复现同一结果。
        second = run_batch(specs, self.out / "repeat", end_tick=600)
        by_seed = {(r["summary"]["quota_mode"], r["summary"]["seed"]): r["summary"]
                   for r in second.runs}
        for run in first.runs:
            key = (run["summary"]["quota_mode"], run["summary"]["seed"])
            again = by_seed[key]
            self.assertEqual(again["survival_person_seconds"], run["summary"]["survival_person_seconds"])
            self.assertEqual(again["alive_at_end"], run["summary"]["alive_at_end"])

    def test_recorder_drops_excess_events_without_blocking(self):
        config = RunConfig(seed=3, quota_mode="none", drought=False)
        recorder = RunRecorder(config, self.out / "tiny", max_events=10)
        world = config.create_world("recorder", end_tick=200)
        for _ in range(200):
            recorder.on_step(world.tick_id, step(world))
            recorder.sample(world)
        self.assertGreater(recorder.dropped_events, 0)
        metrics = recorder.finalize(world)
        self.assertEqual(metrics.dropped_events, recorder.dropped_events)
        self.assertLessEqual(len(recorder.events), 10)

    def test_summary_row_has_required_fields(self):
        result = run_single(self._spec("threshold"), 7, self.out, end_tick=300)
        row = summary_row(result["metrics"])
        required = {
            "run_id", "seed", "quota_mode", "alive_at_end", "survival_person_seconds",
            "gini_food", "gini_water", "alliance_coverage_ratio", "alliances_dissolved",
            "avg_alliance_duration_s", "max_alliance_duration_s", "amendments",
            "votes_cast", "robbery_attempts", "robbery_successes", "kills",
            "damage_dealt", "harvest_actions", "quota_violations", "compliance_rate",
            "shared_amount", "shortage_events", "animal_deaths", "llm_requests",
            "llm_estimated_cost", "ledger_max_error", "dropped_events",
        }
        self.assertTrue(required <= set(row))

    def test_llm_cost_estimation_uses_per_1k_prices(self):
        records = [
            {"input_tokens": 1000, "output_tokens": 500},
            {"input_tokens": 2000, "output_tokens": 1000},
        ]
        prices = {"input_per_1k": 0.01, "output_per_1k": 0.03}
        usage = _llm_usage(records, prices)
        # 输入 3k × 0.01 + 输出 1.5k × 0.03 = 0.03 + 0.045 = 0.075
        self.assertAlmostEqual(usage.estimated_cost, 0.075, places=6)
        self.assertEqual(usage.input_tokens, 3000)
        self.assertEqual(usage.output_tokens, 1500)
        # 未配置单价时成本记 0，不臆造计费。
        self.assertEqual(_llm_usage(records, {}).estimated_cost, 0.0)

    def test_alliance_duration_is_tracked_from_created_to_dissolved(self):
        config = RunConfig(seed=5, quota_mode="fixed", drought=False)
        recorder = RunRecorder(config, self.out / "alliance", sample_ticks=20)
        world = config.create_world("alliance", end_tick=400)
        recorder.on_step(0, [{"kind": "alliance_created", "alliance_id": "a1",
                              "tick_id": 0, "sim_time": 0.0, "event_id": "e1",
                              "run_id": "alliance", "members": []}])
        for _ in range(200):  # 推进 10 模拟秒（20 tick = 1 秒）
            step(world)
        recorder.on_step(world.tick_id, [{"kind": "alliance_dissolved", "alliance_id": "a1",
                                          "tick_id": world.tick_id, "sim_time": world.sim_time,
                                          "event_id": "e2", "run_id": "alliance",
                                          "remaining_members": []}])
        metrics = recorder.finalize(world)
        self.assertEqual(metrics.alliance.alliances_dissolved, 1)
        self.assertAlmostEqual(metrics.alliance.avg_duration_seconds, 10.0, places=4)
        self.assertAlmostEqual(metrics.alliance.max_duration_seconds, 10.0, places=4)

    def test_failure_summary_records_bad_config(self):
        spec = ExperimentSpec(quota_mode="fixed", seeds=(9,))
        # 构造一个 end_tick 非法的场景，验证失败被归因而不是中断整批。
        result = run_single(spec, 9, self.out, end_tick=-1)
        self.assertEqual(result["status"], "error")
        self.assertIn("error", result)
        self.assertIsNotNone(result["error"]["message"])


if __name__ == "__main__":
    unittest.main()
