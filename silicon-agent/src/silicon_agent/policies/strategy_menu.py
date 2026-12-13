"""Read-only legal-candidate menu for the per-agent LLM strategy dispatcher.

Composes the SAME authorized policies as the W2-W4 rule chain (survival,
threat, governance, sharing, compliance), but each menu build uses FRESH
policy instances: the LLM decision is stateless, and the engine can legally
change an observation at the same tick (an applied decision mutates action
state) without tripping cross-call session guards. Repeated menu builds on
one observation are therefore idempotent; selection marking runs owner-side
mark_attempt against the fresh authorized observation, exactly like the
rule path.
"""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass

from ..contracts.observation import AgentObservation
from ..contracts.week2 import Week2Config
from ..contracts.week3 import HelpPayload
from ..social.compliance import CompliancePolicy
from ..social.governance import GovernancePolicy
from ..social.sharing import SharingPolicy
from ..social.threat import ThreatPolicy
from .survival import _State
from .week34 import EPS, _SurvivalTransaction

import json

CHANNELS = ("physical", "governance", "message")


def option_key(channel: str, payload: dict) -> tuple:
    """Stable semantic identity of one option across same-run observations.

    Governance payloads are tick-stable and compare exactly. Physical/message
    payloads may legitimately change amounts while the engine re-validates the
    action/target, so those compare on action/target/resource only.
    """
    if channel == "governance":
        return ("governance", json.dumps(payload, sort_keys=True, separators=(",", ":")))
    action = payload.get("type", payload.get("action"))
    target = payload.get("target_id")
    if target is None and isinstance(payload.get("target"), list):
        target = tuple(payload["target"])
    return (channel, action, target, payload.get("resource"))


@dataclass(frozen=True)
class StrategyOption:
    """One legal move. payload is what the bridge submits; intent is for marking."""
    channel: str
    payload: dict
    owner: str  # 'governance' | 'survival' | 'threat' | 'sharing'
    intent: object | None
    reason: str
    key: tuple


@dataclass
class _Markers:
    governance: GovernancePolicy
    threat: ThreatPolicy
    sharing: SharingPolicy
    survival: _SurvivalTransaction


class StrategyMenuBuilder:
    """Stateless-per-decision menu enumeration over the authorized policies."""

    def __init__(self, mode: str, config: Week2Config | None = None):
        GovernancePolicy(mode=mode)  # validate without guessing a backend mode
        self.mode = mode
        self.config = config or Week2Config()
        self.compliance = CompliancePolicy()

    def reset(self) -> None:
        pass  # No persistent per-agent state: every menu build is a fresh preview.

    def _build(self, observation: AgentObservation) -> tuple[tuple[StrategyOption, ...], _Markers]:
        obs = AgentObservation.model_validate(observation.model_dump(by_alias=True))
        own = obs.self_state
        if not own.alive or own.action == 'DEAD':
            return (), _Markers(GovernancePolicy(mode=self.mode), ThreatPolicy(),
                                SharingPolicy(), _SurvivalTransaction(self.config))
        key = (obs.run_id, own.id)
        governance = GovernancePolicy(mode=self.mode)
        threat = ThreatPolicy()
        sharing = SharingPolicy()
        survival = _SurvivalTransaction(self.config)
        options: list[StrategyOption] = []

        def add(channel, payload, owner, intent, reason):
            options.append(StrategyOption(channel, deepcopy(payload), owner, intent, reason,
                                          option_key(channel, payload)))

        # 1) Governance: full hard-safe model menu, narrowed to urgent votes only
        #    when a vote deadline is within 2 sim-seconds (same G priority).
        governance_candidates = list(governance.legal_candidates(obs))
        votes = [item for item in governance_candidates if item.get("action") == "vote"]
        alliance = obs.governance.alliance
        proposal = alliance.proposal if alliance else None
        urgent = bool(votes and proposal and proposal.deadline is not None
                      and 0 < proposal.deadline - obs.sim_time <= 2 + EPS)
        if urgent:
            governance_candidates = votes
        for payload in governance_candidates:
            add("governance", payload, "governance", None,
                "governance_" + str(payload.get("action", "unknown")))

        # 2) Survival (physical): a read-only transaction preview, like Week34.
        state = survival._states.setdefault(key, _State())
        state.low_rest = own.stamina < self.config.rest_below
        executable = survival.executable_resources(obs, low_rest=state.low_rest)
        proposed = survival.decide(obs)
        selected = self.compliance.decide(obs, proposed) if proposed is not None else None
        if selected is not None:
            add("physical", selected.payload.model_dump(mode="json"), "survival", selected,
                selected.reason)

        # 3) Threat (physical): peek is non-consuming.
        threat.observe(obs)
        threat_intent = threat.peek(obs, own_move=survival.owns_move(obs))
        if threat_intent is not None:
            add("physical", threat_intent.payload.model_dump(mode="json"), "threat",
                threat_intent, threat_intent.reason)

        # 4) Sharing: help goes on the message channel, give follows Week34 routing.
        help_intent = sharing.peek_help(obs, executable_resources=executable)
        if help_intent is not None:
            add("message", help_intent.payload.model_dump(mode="json"), "sharing",
                help_intent, help_intent.reason)
        give = sharing.peek_give(obs, executable_supply=bool(executable),
                                 low_rest=state.low_rest,
                                 threat_active=threat.is_active(obs))
        if give is not None:
            channel = "message" if isinstance(give.payload, HelpPayload) else "physical"
            add(channel, give.payload.model_dump(mode="json"), "sharing", give, give.reason)

        return tuple(options), _Markers(governance, threat, sharing, survival)

    def menu(self, observation: AgentObservation) -> tuple[StrategyOption, ...]:
        return self._build(observation)[0]

    def mark(self, observation: AgentObservation, channel: str, payload: dict) -> None:
        """Mark the selected option against the FRESH authorized observation.

        The menu is rebuilt at the fresh tick so owner-side tick-equality checks
        (threat/sharing mark_attempt) hold; the stale plan-time intent is never
        reused for bookkeeping.
        """
        obs = AgentObservation.model_validate(observation.model_dump(by_alias=True))
        options, markers = self._build(obs)
        selected = next((item for item in options
                         if item.key == option_key(channel, payload)), None)
        if selected is None:
            return  # Fresh menu no longer offers this option; guard will reject.
        if selected.owner == "governance":
            markers.governance.mark_attempt(obs, selected.payload)
        elif selected.owner == "threat":
            markers.threat.mark_attempt(selected.intent, obs.sim_time)
        elif selected.owner == "sharing":
            markers.sharing.mark_attempt(selected.intent, obs.sim_time)
        # 'survival' needs no mark: its state is engine-feedback driven, and the
        # LLM path rebuilds a fresh transaction for every decision.
