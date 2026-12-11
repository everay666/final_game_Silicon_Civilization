"""无界面跑批：配置组合、种子列表、失败摘要与跨运行对照。

跑批直接复用权威引擎的 ``step`` 循环，不依赖网页、不调用在线模型。
同一配置同种子可复现；失败的运行记入 ``failure_summary.json``，不中断整批。
"""

from __future__ import annotations

import csv
import json
import statistics
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from ..engine.full_runner import RunConfig
from ..engine.simulation import observation, step, submit_action
from .recorder import RunRecorder, summary_row

# 方案 §6.1 四档规则；negotiated 需接入已登记模型，基线对照默认先跑前三档。
BASELINE_MODES = ("none", "fixed", "threshold")
ALL_MODES = ("none", "fixed", "threshold", "negotiated")

_MAIN_METRICS = (
    "survival_person_seconds", "gini_food", "gini_water", "alive_at_end",
    "alliance_coverage_ratio", "compliance_rate",
)


@dataclass(frozen=True)
class ExperimentSpec:
    """一组规则配置及其重复种子。"""

    quota_mode: str
    seeds: tuple[int, ...]
    scenario: str = "full"
    drought: bool = True
    predator: bool = False
    reference_groups: bool = True
    personalities: tuple[str, ...] | None = None

    def make_config(self, seed: int) -> RunConfig:
        return RunConfig(
            scenario=self.scenario,
            seed=seed,
            quota_mode=self.quota_mode,
            drought=self.drought,
            predator=self.predator,
            personalities=self.personalities,
            reference_groups=self.reference_groups,
        )


def baseline_specs(modes: tuple[str, ...] = BASELINE_MODES,
                   seeds: tuple[int, ...] = ()) -> list[ExperimentSpec]:
    """固定其余背景，只改变规则档位；性格配比、人口、地图、旱灾保持一致。"""
    unknown = [m for m in modes if m not in ALL_MODES]
    if unknown:
        raise ValueError(f"unknown quota modes: {unknown}")
    return [ExperimentSpec(quota_mode=mode, seeds=tuple(seeds)) for mode in modes]


@dataclass
class BatchResult:
    output_dir: Path
    runs: list[dict[str, Any]] = field(default_factory=list)
    comparison: dict[str, Any] = field(default_factory=dict)

    def successful(self) -> list[dict[str, Any]]:
        return [r for r in self.runs if r["status"] == "ok"]

    def failed(self) -> list[dict[str, Any]]:
        return [r for r in self.runs if r["status"] != "ok"]


def run_single(spec: ExperimentSpec, seed: int, output_dir: str | Path, *,
               end_tick: int | None = None,
               policy: Callable[[dict], Any] | None = None,
               llm_prices: dict[str, float] | None = None) -> dict[str, Any]:
    """跑单场运行并落盘 config/events/metrics/summary。

    返回 ``{status, run_id, summary, metrics, error}``；异常不向上抛出，
    由跑批汇总统一记录，保证一批里单场失败不拖垮其余种子。
    """
    run_id = f"{spec.quota_mode}-seed{seed}"
    run_dir = Path(output_dir) / "runs" / run_id
    config = spec.make_config(seed)
    end_tick = end_tick or 12000
    recorder = RunRecorder(config, run_dir, llm_prices=llm_prices)
    result: dict[str, Any] = {"status": "ok", "run_id": run_id, "summary": None,
                              "metrics": None, "error": None}
    try:
        world = config.create_world(run_id, end_tick=end_tick)
        while not world.finished:
            config.apply_reference(world)
            if policy is not None and world.tick_id % 10 == 0:
                _apply_policy(world, policy)
            events = step(world)
            recorder.on_step(world.tick_id, events)
            recorder.sample(world)
        metrics = recorder.finalize(world)
        result["summary"] = summary_row(metrics)
        result["metrics"] = metrics.to_dict()
    except Exception as exc:  # noqa: BLE001 - 跑批需要捕获并归因单场失败
        result["status"] = "error"
        result["error"] = {
            "type": type(exc).__name__,
            "message": str(exc),
            "traceback": traceback.format_exc(),
        }
    return result


def _apply_policy(world, policy: Callable[[dict], Any]) -> None:
    for agent in world.agents.values():
        if not agent.alive:
            continue
        view = observation(world, agent.id)
        for channel, payload in policy(view) or ():
            try:
                if channel == "governance":
                    world.governance.submit(world, agent.id, payload)
                elif channel == "physical":
                    submit_action(world, agent.id, payload)
                elif channel == "message":
                    from ..engine.messages import send_message
                    send_message(world, agent.id, payload)
                else:
                    raise ValueError(f"unknown decision channel: {channel}")
            except (ValueError, KeyError) as exc:
                world.emit("decision_rejected", agent_id=agent.id, channel=channel,
                           reason=str(exc))


def run_batch(specs: list[ExperimentSpec], output_dir: str | Path, *,
              end_tick: int | None = None,
              policy: Callable[[dict], Any] | None = None,
              llm_prices: dict[str, float] | None = None) -> BatchResult:
    """按配置 × 种子跑整批，写 summary.csv、failure_summary.json、comparison.json。"""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    batch = BatchResult(output_dir=out)

    for spec in specs:
        for seed in spec.seeds:
            batch.runs.append(run_single(spec, seed, out, end_tick=end_tick,
                                         policy=policy, llm_prices=llm_prices))

    _write_summary_csv(out, batch.runs)
    _write_failure_summary(out, batch.runs)
    batch.comparison = _compare(batch.runs)
    _write_json(out / "comparison.json", batch.comparison)
    return batch


def compare_modes(modes: tuple[str, ...], seeds: tuple[int, ...], output_dir: str | Path, *,
                  end_tick: int | None = None, plot: bool = False,
                  policy: Callable[[dict], Any] | None = None,
                  llm_prices: dict[str, float] | None = None) -> BatchResult:
    """命令行对照入口：固定背景，比较规则档位在多种子下的主指标分布。"""
    specs = baseline_specs(modes, seeds)
    batch = run_batch(specs, output_dir, end_tick=end_tick, policy=policy,
                      llm_prices=llm_prices)
    if plot:
        from .plots import render_batch_plots
        render_batch_plots(batch, Path(output_dir) / "figures")
    return batch


def _write_summary_csv(out: Path, runs: list[dict[str, Any]]) -> None:
    rows = [r["summary"] for r in runs if r["summary"] is not None]
    columns = list(rows[0].keys()) if rows else [
        "run_id", "seed", "quota_mode", "status"]
    with (out / "summary.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def _write_failure_summary(out: Path, runs: list[dict[str, Any]]) -> None:
    failures = [{k: r[k] for k in ("run_id", "status", "error")} for r in runs
                if r["status"] != "ok"]
    _write_json(out / "failure_summary.json", {
        "total_runs": len(runs),
        "failed_runs": len(failures),
        "failures": failures,
    })


def _compare(runs: list[dict[str, Any]]) -> dict[str, Any]:
    by_mode: dict[str, list[dict[str, Any]]] = {}
    for run in runs:
        if run["summary"] is not None:
            by_mode.setdefault(run["summary"]["quota_mode"], []).append(run["summary"])
    comparison: dict[str, Any] = {"modes": {}, "main_metrics": list(_MAIN_METRICS)}
    for mode, rows in sorted(by_mode.items()):
        per_metric: dict[str, Any] = {}
        for metric in _MAIN_METRICS:
            values = [r[metric] for r in rows if r[metric] is not None]
            per_metric[metric] = _distribution(values)
        comparison["modes"][mode] = {"runs": len(rows), "metrics": per_metric}
    return comparison


def _distribution(values: list[float]) -> dict[str, Any]:
    if not values:
        return {"n": 0}
    return {
        "n": len(values),
        "mean": round(statistics.fmean(values), 6),
        "median": round(statistics.median(values), 6),
        "stdev": round(statistics.stdev(values), 6) if len(values) > 1 else 0.0,
        "min": round(min(values), 6),
        "max": round(max(values), 6),
    }


def _write_json(path: Path, payload: Any) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                    encoding="utf-8")
