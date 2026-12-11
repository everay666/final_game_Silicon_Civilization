"""指标计算：存活人秒、基尼系数、联盟/冲突/合规统计与资源账本核对。

本模块只读世界与事件，不回写任何仿真状态。所有比率在样本不足时返回
``None``，避免把“穷人死光导致的公平”误读成分配改善。
"""

from __future__ import annotations

from collections import Counter
from typing import Any, Iterable

from ..engine.simulation import _stock
from .schema import (
    AllianceMetrics,
    ComplianceMetrics,
    ConflictMetrics,
    FairnessMetrics,
    LedgerEntry,
    LLMUsageMetrics,
    RunMetrics,
    SurvivalMetrics,
)

_AGENT_KILL_REASONS = {"attack", "robbery", "hunting", "predation"}
_RESOURCES = ("food", "water")


def gini(values: Iterable[float]) -> float:
    """标准基尼系数（0~1）。样本少于 2 或全部为 0 时返回 0。"""
    ordered = sorted(max(0.0, float(v)) for v in values)
    if len(ordered) < 2:
        return 0.0
    total = sum(ordered)
    if total <= 0.0:
        return 0.0
    cumulative = 0.0
    for index, value in enumerate(ordered, start=1):
        cumulative += index * value
    return float((2.0 * cumulative) / (len(ordered) * total) - (len(ordered) + 1) / len(ordered))


def reconcile_ledger(world) -> dict[str, LedgerEntry]:
    """按方案 §6.4 核对资源账本。

    恒等式：初始 + 自然再生 + 猎物转化 = 当前自然存量 + 个人库存 + 遗留物
    + 生存消耗 + 动物摄食 + 显式损耗。``balance_error`` 为左减右的差值，
    可信度底线是其绝对值在容差以内。
    """
    entries: dict[str, LedgerEntry] = {}
    for resource in _RESOURCES:
        book = world.ledger[resource]
        current = _stock(world, resource)
        total_supply = book["initial"] + book["regenerated"] + book["hunted"]
        accounted = current + book["consumed"] + book["animal_consumed"] + book["expired"]
        entries[resource] = LedgerEntry(
            initial=book["initial"],
            regenerated=book["regenerated"],
            hunted=book["hunted"],
            consumed=book["consumed"],
            animal_consumed=book["animal_consumed"],
            expired=book["expired"],
            current=current,
            balance_error=total_supply - accounted,
        )
    return entries


def _alive_agents(world) -> list[Any]:
    return [a for a in world.agents.values() if a.alive]


def _event_kind(event: dict[str, Any]) -> str:
    return str(event.get("kind", ""))


def compute_metrics(world, events: list[dict[str, Any]], series: list[dict[str, Any]],
                    llm_records: list[dict[str, Any]], dropped_events: int,
                    config=None, alliance_durations: list[float] | None = None,
                    llm_prices: dict[str, float] | None = None) -> RunMetrics:
    survival = _survival(world, events, series)
    fairness = _fairness(world)
    alliance = _alliance(world, events, series, alliance_durations or [])
    conflict = _conflict(world, events)
    compliance = _compliance(world, events)
    ledger = reconcile_ledger(world)
    llm = _llm_usage(llm_records, llm_prices or {})
    predator = any(a.kind == "predator" for a in world.animals.values())
    reference_groups = getattr(config, "reference_groups", True)
    scenario = getattr(config, "scenario", "full")

    return RunMetrics(
        run_id=world.run_id,
        seed=world.seed,
        quota_mode=world.governance.mode,
        scenario=scenario,
        drought=world.drought,
        predator=predator,
        reference_groups=reference_groups,
        finished=world.finished,
        end_tick=world.end_tick,
        sim_time=world.sim_time,
        survival=survival,
        fairness=fairness,
        alliance=alliance,
        conflict=conflict,
        compliance=compliance,
        ledger=ledger,
        llm=llm,
        series=series,
        dropped_events=dropped_events,
    )


def _survival(world, events: list[dict[str, Any]], series: list[dict[str, Any]]) -> SurvivalMetrics:
    agent_deaths = [e for e in events if _event_kind(e) == "death" and e.get("agent_id")]
    first = min((int(e["tick_id"]) for e in agent_deaths), default=None)
    reasons = Counter(str(e.get("reason") or "unknown") for e in agent_deaths)
    kills = sum(
        1 for e in agent_deaths
        if e.get("source_id") and str(e.get("reason")) in _AGENT_KILL_REASONS
    )
    alive = len(_alive_agents(world))
    # 存活人秒：按采样区间内的存活人数累计；采样节奏固定为 20 tick（1 模拟秒）。
    interval = 1.0
    person_seconds = sum(int(row.get("alive", 0)) for row in series) * interval
    return SurvivalMetrics(
        alive_at_end=alive,
        total_agents=len(world.agents),
        survival_person_seconds=person_seconds,
        duration_seconds=world.sim_time,
        first_death_tick=first,
        first_death_sim_time=(first / 20.0 if first is not None else None),
        deaths_by_reason=dict(reasons),
        kill_count=kills,
    )


def _fairness(world) -> FairnessMetrics:
    alive = _alive_agents(world)
    food = [a.food for a in alive]
    water = [a.water for a in alive]
    return FairnessMetrics(
        gini_food=gini(food),
        gini_water=gini(water),
        alive_count=len(alive),
        mean_food=(sum(food) / len(food)) if food else 0.0,
        mean_water=(sum(water) / len(water)) if water else 0.0,
    )


def _alliance(world, events: list[dict[str, Any]], series: list[dict[str, Any]],
              durations: list[float]) -> AllianceMetrics:
    formed = sum(1 for e in events if _event_kind(e) == "alliance_created")
    dissolved = sum(1 for e in events if _event_kind(e) == "alliance_dissolved")
    max_size = 0
    for row in series:
        sizes = row.get("alliance_sizes") or []
        if sizes:
            max_size = max(max_size, max(int(s) for s in sizes))

    removed = [e for e in events if _event_kind(e) == "alliance_member_removed"]
    expulsions = sum(1 for e in removed if str(e.get("reason")) == "expelled")
    amendments = sum(1 for e in events if _event_kind(e) == "alliance_quota_changed")
    proposals = sum(1 for e in events if _event_kind(e) == "governance_proposal_queued")
    votes_cast = sum(1 for e in events if _event_kind(e) == "governance_vote")
    eligible = sum(len(e.get("eligible") or []) for e in events
                   if _event_kind(e) == "governance_vote_opened")
    participation = (votes_cast / eligible) if eligible else None

    total_person_ticks = sum(int(row.get("alive", 0)) for row in series)
    alliance_person_ticks = sum(int(row.get("alliance_alive", 0)) for row in series)
    coverage = (alliance_person_ticks / total_person_ticks) if total_person_ticks else None

    avg_duration = (sum(durations) / len(durations)) if durations else None
    max_duration = max(durations) if durations else None

    return AllianceMetrics(
        alliances_formed=formed,
        alliances_dissolved=dissolved,
        max_alliance_size=max_size,
        alliance_person_ticks=alliance_person_ticks,
        total_person_ticks=total_person_ticks,
        alliance_coverage_ratio=coverage,
        avg_duration_seconds=avg_duration,
        max_duration_seconds=max_duration,
        members_removed=len(removed),
        expulsions=expulsions,
        amendments=amendments,
        proposals=proposals,
        votes_cast=votes_cast,
        eligible_votes=eligible,
        vote_participation=participation,
    )


def _conflict(world, events: list[dict[str, Any]]) -> ConflictMetrics:
    robber_attempts = 0
    robber_success = 0
    attacks = 0
    damage = 0.0
    agent_ids = set(world.agents)
    for e in events:
        kind = _event_kind(e)
        if kind in ("action_completed", "action_failed") and str(e.get("action")) == "ROB":
            robber_attempts += 1
        elif kind == "resource_transferred" and str(e.get("action")) == "ROB":
            robber_success += 1
        elif kind in ("action_completed", "action_failed") and str(e.get("action")) == "ATTACK":
            attacks += 1
        elif kind == "damage" and e.get("target_id") in agent_ids:
            damage += float(e.get("amount") or 0.0)
    shortage = sum(1 for e in events if _event_kind(e) == "shortfall" and e.get("active"))
    animal_deaths = sum(1 for e in events if _event_kind(e) == "death" and not e.get("agent_id"))
    kills = sum(
        1 for e in events
        if _event_kind(e) == "death" and e.get("source_id")
        and str(e.get("reason")) in _AGENT_KILL_REASONS
    )
    return ConflictMetrics(
        robbery_attempts=robber_attempts,
        robbery_successes=robber_success,
        attacks=attacks,
        damage_dealt=damage,
        kills=kills,
        shortage_events=shortage,
        animal_deaths=animal_deaths,
    )


def _compliance(world, events: list[dict[str, Any]]) -> ComplianceMetrics:
    harvest = sum(1 for e in events if _event_kind(e) == "resource_harvested")
    violations = sum(1 for e in events if _event_kind(e) == "quota_violation")
    rate = (1.0 - violations / harvest) if harvest else None
    shared_amount = 0.0
    share_actions = 0
    for e in events:
        if _event_kind(e) == "resource_transferred" and str(e.get("action")) == "GIVE":
            share_actions += 1
            shared_amount += float(e.get("amount") or 0.0)
    return ComplianceMetrics(
        harvest_actions=harvest,
        quota_violations=violations,
        compliance_rate=rate,
        shared_amount=shared_amount,
        share_actions=share_actions,
    )


def _llm_usage(records: list[dict[str, Any]], prices: dict[str, float]) -> LLMUsageMetrics:
    def _sum_int(field: str) -> int | None:
        values = [r.get(field) for r in records]
        if any(v is None for v in values):
            return None
        return sum(int(v) for v in values)

    input_tokens = _sum_int("input_tokens")
    output_tokens = _sum_int("output_tokens")
    # 单价按每 1K token 计；未配置价格时成本记 0，不臆造计费口径。
    price_in = float(prices.get("input_per_1k", 0.0))
    price_out = float(prices.get("output_per_1k", 0.0))
    estimated_cost = ((input_tokens or 0) / 1000.0 * price_in
                      + (output_tokens or 0) / 1000.0 * price_out)
    return LLMUsageMetrics(
        requests=len(records),
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        late=sum(1 for r in records if r.get("accepted_at_sim_time") is None),
        failed=sum(1 for r in records if r.get("error_code") is not None),
        fallback=sum(1 for r in records if r.get("fallback_reason") is not None),
        estimated_cost=estimated_cost,
    )
