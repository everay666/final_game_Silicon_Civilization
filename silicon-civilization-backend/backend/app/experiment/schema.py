"""事件与指标的字段定义。

这些结构是记录层与分析层之间的稳定契约：引擎事件只做归一化落盘，
统计计算不回写世界。未知字段保留在 ``extra`` 中，避免分析时丢失证据。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

# 引擎事件里已经属于规范字段的键；其余键进入 extra。
_CANONICAL = (
    "event_id", "run_id", "tick_id", "sim_time", "kind",
    "agent_id", "target_id", "source_id", "resource", "amount", "reason",
)


@dataclass(frozen=True)
class SimulationEvent:
    """一条权威结算事件的归一化记录。

    属性与引擎 ``world.emit`` 产出的 dict 一一对应；记录层不新增事件类型。
    """

    event_id: str
    run_id: str
    tick_id: int
    sim_time: float
    kind: str
    agent_id: str | None = None
    target_id: str | None = None
    source_id: str | None = None
    resource: str | None = None
    amount: float | None = None
    reason: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_engine(cls, event: dict[str, Any]) -> "SimulationEvent":
        if not isinstance(event, dict):
            raise TypeError("engine event must be a dict")
        missing = {"event_id", "run_id", "tick_id", "sim_time", "kind"}
        absent = missing - event.keys()
        if absent:
            raise ValueError(f"engine event missing fields: {sorted(absent)}")
        extra = {k: v for k, v in event.items() if k not in _CANONICAL}
        return cls(
            event_id=str(event["event_id"]),
            run_id=str(event["run_id"]),
            tick_id=int(event["tick_id"]),
            sim_time=float(event["sim_time"]),
            kind=str(event["kind"]),
            agent_id=_opt_str(event.get("agent_id")),
            target_id=_opt_str(event.get("target_id")),
            source_id=_opt_str(event.get("source_id")),
            resource=_opt_str(event.get("resource")),
            amount=_opt_float(event.get("amount")),
            reason=_opt_str(event.get("reason")),
            extra=extra,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "event_id": self.event_id,
            "run_id": self.run_id,
            "tick_id": self.tick_id,
            "sim_time": self.sim_time,
            "kind": self.kind,
            "agent_id": self.agent_id,
            "target_id": self.target_id,
            "source_id": self.source_id,
            "resource": self.resource,
            "amount": self.amount,
            "reason": self.reason,
            **self.extra,
        }


def _opt_str(value: Any) -> str | None:
    return None if value is None else str(value)


def _opt_float(value: Any) -> float | None:
    return None if value is None else float(value)


# ---- 指标分组 -------------------------------------------------------------


@dataclass
class SurvivalMetrics:
    alive_at_end: int
    total_agents: int
    survival_person_seconds: float
    duration_seconds: float
    first_death_tick: int | None
    first_death_sim_time: float | None
    deaths_by_reason: dict[str, int]
    kill_count: int


@dataclass
class FairnessMetrics:
    gini_food: float
    gini_water: float
    alive_count: int
    mean_food: float
    mean_water: float


@dataclass
class AllianceMetrics:
    alliances_formed: int
    alliances_dissolved: int
    max_alliance_size: int
    alliance_person_ticks: float
    total_person_ticks: float
    alliance_coverage_ratio: float | None
    avg_duration_seconds: float | None
    max_duration_seconds: float | None
    members_removed: int
    expulsions: int
    amendments: int
    proposals: int
    votes_cast: int
    eligible_votes: int
    vote_participation: float | None


@dataclass
class ConflictMetrics:
    robbery_attempts: int
    robbery_successes: int
    attacks: int
    damage_dealt: float
    kills: int
    shortage_events: int
    animal_deaths: int


@dataclass
class ComplianceMetrics:
    harvest_actions: int
    quota_violations: int
    compliance_rate: float | None
    shared_amount: float
    share_actions: int


@dataclass
class LedgerEntry:
    initial: float
    regenerated: float
    hunted: float
    consumed: float
    animal_consumed: float
    expired: float
    current: float
    balance_error: float


@dataclass
class LLMUsageMetrics:
    requests: int
    input_tokens: int | None
    output_tokens: int | None
    late: int
    failed: int
    fallback: int
    estimated_cost: float


@dataclass
class RunMetrics:
    run_id: str
    seed: int
    quota_mode: str
    scenario: str
    drought: bool
    predator: bool
    reference_groups: bool
    finished: bool
    end_tick: int
    sim_time: float
    survival: SurvivalMetrics
    fairness: FairnessMetrics
    alliance: AllianceMetrics
    conflict: ConflictMetrics
    compliance: ComplianceMetrics
    ledger: dict[str, LedgerEntry]
    llm: LLMUsageMetrics
    series: list[dict[str, Any]]
    dropped_events: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "seed": self.seed,
            "quota_mode": self.quota_mode,
            "scenario": self.scenario,
            "drought": self.drought,
            "predator": self.predator,
            "reference_groups": self.reference_groups,
            "finished": self.finished,
            "end_tick": self.end_tick,
            "sim_time": self.sim_time,
            "survival": _asdict(self.survival),
            "fairness": _asdict(self.fairness),
            "alliance": _asdict(self.alliance),
            "conflict": _asdict(self.conflict),
            "compliance": _asdict(self.compliance),
            "ledger": {k: _asdict(v) for k, v in self.ledger.items()},
            "llm": _asdict(self.llm),
            "series": self.series,
            "dropped_events": self.dropped_events,
        }


def _asdict(value: Any) -> dict[str, Any]:
    return {k: v for k, v in value.__dict__.items()}
