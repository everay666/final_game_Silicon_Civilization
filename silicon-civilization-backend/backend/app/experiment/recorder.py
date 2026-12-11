"""运行记录器：事件落盘、时序采样、结束刷盘。

记录器只做缓冲与序列化，不参与仿真结算。事件在内存队列中累积，结束时
统一刷盘；超出容量的事件计入 ``dropped_events``，不阻塞主循环。
"""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

from ..engine.simulation import snapshot
from .metrics import compute_metrics, gini
from .schema import RunMetrics, SimulationEvent

_KILL_REASONS = {"attack", "robbery", "hunting", "predation"}


class RunRecorder:
    """单场运行的记录入口，对接引擎 ``step`` 推进循环。"""

    def __init__(self, config, output_dir: str | Path, *,
                 sample_ticks: int = 20, max_events: int = 80_000,
                 llm_prices: dict[str, float] | None = None):
        if sample_ticks <= 0:
            raise ValueError("sample_ticks must be positive")
        if max_events <= 0:
            raise ValueError("max_events must be positive")
        self.config = config
        self.output_dir = Path(output_dir)
        self.sample_ticks = sample_ticks
        self.max_events = max_events
        self.llm_prices = dict(llm_prices or {})
        self.events: list[dict[str, Any]] = []
        self.series: list[dict[str, Any]] = []
        self.llm_records: list[dict[str, Any]] = []
        self.dropped_events = 0
        self._pending: list[dict[str, Any]] = []
        self._cum_damage = 0.0
        self._cum_kills = 0
        self._cum_robberies = 0
        self._last_sample_tick = -sample_ticks
        self._alliance_founded: dict[str, int] = {}
        self._alliance_durations: list[float] = []

    # ---- 引擎回调 ----

    def on_step(self, tick: int, events: list[dict[str, Any]]) -> None:
        """兼容引擎 ``on_step(tick, events)``：缓存事件，计数在采样点刷新。"""
        for event in events:
            if len(self.events) >= self.max_events:
                self.dropped_events += 1
                continue
            self.events.append(SimulationEvent.from_engine(event).to_dict())
            self._pending.append(event)

    def sample(self, world) -> None:
        """按固定节奏从权威快照采样一行时序数据（不修改世界）。"""
        self._flush_pending(world)
        if world.tick_id - self._last_sample_tick < self.sample_ticks:
            return
        self._last_sample_tick = world.tick_id
        view = snapshot(world)
        alive = [a for a in view["agents"] if a["alive"]]
        food = [a["food"] for a in alive]
        water = [a["water"] for a in alive]
        alliance_alive = sum(1 for a in alive if a["alliance_id"])
        alliance_sizes = [len(a["members"]) for a in view["alliances"]]
        food_stock = sum(r["amount"] for r in view["resources"] if r["kind"] == "plant")
        water_stock = sum(r["amount"] for r in view["resources"] if r["kind"] == "water")
        self.series.append({
            "tick_id": world.tick_id,
            "sim_time": world.sim_time,
            "alive": len(alive),
            "alliance_alive": alliance_alive,
            "alliance_sizes": alliance_sizes,
            "food_stock": food_stock,
            "water_stock": water_stock,
            "gini_food": gini(food),
            "gini_water": gini(water),
            "cumulative_damage": self._cum_damage,
            "cumulative_kills": self._cum_kills,
            "cumulative_robberies": self._cum_robberies,
        })

    def record_llm(self, record: dict[str, Any]) -> None:
        """接入陈致胜侧的模型调用记录（DecisionRecord / LLMCallRecord）。"""
        if not isinstance(record, dict):
            raise TypeError("llm record must be a dict")
        self.llm_records.append(dict(record))

    # ---- 结束刷盘 ----

    def finalize(self, world) -> RunMetrics:
        """计算指标、写入 config/events/metrics/summary，并返回指标对象。"""
        self._flush_pending(world)
        # 仍存续的联盟按到结束时刻计时长；已解散联盟已在 flush 中记录。
        for alliance_id, founded_tick in self._alliance_founded.items():
            self._alliance_durations.append((world.tick_id - founded_tick) / 20.0)
        metrics = compute_metrics(world, self.events, self.series,
                                  self.llm_records, self.dropped_events, self.config,
                                  alliance_durations=self._alliance_durations,
                                  llm_prices=self.llm_prices)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self._write_json("config.json", asdict(self.config))
        self._write_events_jsonl()
        self._write_json("metrics.json", metrics.to_dict())
        self._write_json("summary.json", summary_row(metrics))
        return metrics

    # ---- 内部 ----

    def _flush_pending(self, world) -> None:
        agent_ids = set(world.agents)
        for event in self._pending:
            kind = event.get("kind")
            if kind == "damage" and event.get("target_id") in agent_ids:
                self._cum_damage += float(event.get("amount") or 0.0)
            elif kind == "death" and event.get("source_id") and str(event.get("reason")) in _KILL_REASONS:
                self._cum_kills += 1
            elif kind == "resource_transferred" and str(event.get("action")) == "ROB":
                self._cum_robberies += 1
            elif kind == "alliance_created":
                self._alliance_founded[str(event["alliance_id"])] = int(event["tick_id"])
            elif kind == "alliance_dissolved":
                alliance_id = str(event["alliance_id"])
                founded = self._alliance_founded.pop(alliance_id, None)
                if founded is not None:
                    self._alliance_durations.append((int(event["tick_id"]) - founded) / 20.0)
        self._pending.clear()

    def _write_json(self, name: str, payload: Any) -> None:
        path = self.output_dir / name
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2,
                                   allow_nan=False) + "\n", encoding="utf-8")

    def _write_events_jsonl(self) -> None:
        path = self.output_dir / "events.jsonl"
        with path.open("w", encoding="utf-8", newline="\n") as handle:
            for event in self.events:
                handle.write(json.dumps(event, ensure_ascii=False, allow_nan=False) + "\n")


def summary_row(metrics: RunMetrics | dict[str, Any]) -> dict[str, Any]:
    """扁平化单行摘要，供 summary.csv 与跨运行对照使用。

    同时接受 :class:`RunMetrics` 对象或其 ``to_dict()`` 字典形式。
    """
    m = metrics.to_dict() if hasattr(metrics, "to_dict") else dict(metrics)
    ledger_max_error = max(
        (abs(entry["balance_error"]) for entry in m["ledger"].values()), default=0.0
    )
    survival, fairness, alliance = m["survival"], m["fairness"], m["alliance"]
    conflict, compliance, llm = m["conflict"], m["compliance"], m["llm"]
    return {
        "run_id": m["run_id"],
        "seed": m["seed"],
        "quota_mode": m["quota_mode"],
        "finished": m["finished"],
        "sim_time": round(m["sim_time"], 4),
        "alive_at_end": survival["alive_at_end"],
        "survival_person_seconds": round(survival["survival_person_seconds"], 4),
        "gini_food": round(fairness["gini_food"], 6),
        "gini_water": round(fairness["gini_water"], 6),
        "alliance_coverage_ratio": _round(alliance["alliance_coverage_ratio"]),
        "alliances_dissolved": alliance["alliances_dissolved"],
        "avg_alliance_duration_s": _round(alliance["avg_duration_seconds"]),
        "max_alliance_duration_s": _round(alliance["max_duration_seconds"]),
        "amendments": alliance["amendments"],
        "votes_cast": alliance["votes_cast"],
        "vote_participation": _round(alliance["vote_participation"]),
        "robbery_attempts": conflict["robbery_attempts"],
        "robbery_successes": conflict["robbery_successes"],
        "kills": conflict["kills"],
        "damage_dealt": round(conflict["damage_dealt"], 4),
        "harvest_actions": compliance["harvest_actions"],
        "quota_violations": compliance["quota_violations"],
        "compliance_rate": _round(compliance["compliance_rate"]),
        "shared_amount": round(compliance["shared_amount"], 4),
        "shortage_events": conflict["shortage_events"],
        "animal_deaths": conflict["animal_deaths"],
        "llm_requests": llm["requests"],
        "llm_input_tokens": llm["input_tokens"],
        "llm_output_tokens": llm["output_tokens"],
        "llm_late": llm["late"],
        "llm_failed": llm["failed"],
        "llm_estimated_cost": round(llm["estimated_cost"], 6),
        "ledger_max_error": ledger_max_error,
        "dropped_events": m["dropped_events"],
    }


def _round(value: float | None) -> float | None:
    return None if value is None else round(value, 6)
