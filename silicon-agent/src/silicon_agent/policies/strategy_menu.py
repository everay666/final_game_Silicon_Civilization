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
from math import dist

from ..contracts.observation import AgentObservation
from ..contracts.week2 import (AttackPayload, HarvestPayload, HuntPayload, MovePayload,
                               PickupPayload, RobPayload, WaterPayload, Week2Config)
from ..contracts.week3 import DealResponsePayload, GivePayload, HelpPayload, OfferPayload
from ..social.compliance import CompliancePolicy
from ..social.governance import GovernancePolicy
from ..social.sharing import SharingPolicy
from ..social.threat import ThreatPolicy
from .survival import _State
from .personalities import PERSONALITY_PROFILE, DEFAULT_PROFILE
from .week34 import EPS, _SurvivalTransaction

import json

CHANNELS = ("physical", "governance", "message")

_CONSUMPTION = {"food": 0.05, "water": 0.08}


def _survival_seconds(resource: str, amount: float) -> float:
    """How long `amount` of `resource` keeps a resident alive."""
    return amount / _CONSUMPTION[resource]


def option_key(channel: str, payload: dict) -> tuple:
    """Stable semantic identity of one option across same-run observations.

    Governance payloads are tick-stable and compare exactly. Physical/message
    payloads may legitimately change amounts while the engine re-validates the
    action/target, so those compare on action/target/resource only.
    """
    if channel == "governance":
        return ("governance", json.dumps(payload, sort_keys=True, separators=(",", ":")))
    action = payload.get("type", payload.get("action") or payload.get("kind"))
    target = payload.get("target_id")
    if target is None and isinstance(payload.get("target"), list):
        target = tuple(payload["target"])
    if target is None:
        target = payload.get("offer_id")  # barter replies are keyed by contract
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

        seen: set[tuple] = set()

        def add(channel, payload, owner, intent, reason):
            key = option_key(channel, payload)
            if key in seen:
                return
            seen.add(key)
            options.append(StrategyOption(channel, deepcopy(payload), owner, intent, reason, key))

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

        # 5) Breadth (L1): the rule chain emits at most ONE physical suggestion
        #    per source, so the model could only accept or ignore it. Enumerate
        #    the OTHER legal targets so it can actually choose where to walk and
        #    whom to supply. Every payload is still an engine-revalidated legal
        #    action (owner="extra" skips the owner-side mark, see mark()).
        for payload, reason in self._extra_physical(obs, executable, state):
            add("physical", payload, "extra", None, reason)
        for payload, reason in self._extra_give(obs, executable):
            add("physical", payload, "extra", None, reason)
        for payload, reason in self._extra_conflict(obs, threat):
            add("physical", payload, "extra", None, reason)
        for payload, reason in self._extra_deal(obs):
            add("message", payload, "extra", None, reason)

        return tuple(options), _Markers(governance, threat, sharing, survival)

    def _extra_physical(self, obs: AgentObservation, executable, state, limit: int = 3):
        """Legal harvest/water/move alternatives to the single survival pick."""
        own = obs.self_state
        if not executable or own.action not in ("IDLE", "REST"):
            return []
        avoided = frozenset(k for k, until in state.avoided_nodes.items()
                            if until > obs.sim_time)
        out = []
        for resource in ("food", "water"):
            if resource not in executable:
                continue
            # Food nodes are authored as 'plant' by the engine; accept both
            # spellings so a future rename cannot silently empty the menu.
            kinds = ("plant", "food") if resource == "food" else ("water",)
            nodes = [n for n in obs.resources
                     if n.kind in kinds and n.amount > EPS and n.id not in avoided]
            nodes.sort(key=lambda n: (dist(tuple(own.position), tuple(n.position)), n.id))
            for node in nodes[:limit]:
                distance = dist(tuple(own.position), tuple(node.position))
                try:
                    if distance > 1.5 + EPS:
                        payload = MovePayload(target=(float(node.position[0]),
                                                      float(node.position[1])))
                        reason = "go_" + resource
                    else:
                        cap = 3.0 if resource == "food" else 4.0
                        # Mirror the owner rule: never ask for more than the
                        # node holds or the resident can still carry (20 total),
                        # so the engine has no reason to reject the choice.
                        ceiling = max(0.0, 20.0 - getattr(own, resource))
                        amount = round(min(cap, node.amount, ceiling), 3)
                        if amount <= EPS:
                            continue
                        if resource == "food":
                            payload = HarvestPayload(target_id=node.id, amount=amount)
                        else:
                            payload = WaterPayload(target_id=node.id, amount=amount)
                        reason = "take_" + resource
                except (ValueError, TypeError):
                    continue
                out.append((payload.model_dump(mode="json"), reason))
        return out

    def _extra_conflict(self, obs: AgentObservation, threat, limit: int = 3):
        """Conflict moves the engine always supported but never offered.

        Deliberately narrow (the operator chose "justified targets only"): HUNT
        on an animal in range and PICKUP from loot are always legal; ROB/ATTACK
        are only offered against a resident who recently damaged us, who is the
        target of an open expel proposal, or (when our own supplies are gone) an
        outsider. Alliance members are never targeted: the alliance charter is
        the built-in peace treaty.
        """
        own = obs.self_state
        if own.action not in ("IDLE", "REST", "DEFEND"):
            return []
        position = tuple(own.position)
        out: list[tuple[dict, str]] = []

        # HUNT: any visible animal inside the engine's 1.5 m reach.
        for animal in obs.animals:
            if dist(position, tuple(animal.position)) > 1.5 + EPS:
                continue
            try:
                out.append((HuntPayload(target_id=animal.id).model_dump(mode="json"), "hunt"))
            except (ValueError, TypeError):
                continue

        # PICKUP: loot inside reach; take the resource the cache is richest in.
        for item in obs.loot:
            if dist(position, tuple(item.position)) > 1.5 + EPS:
                continue
            resource = "food" if item.food >= item.water else "water"
            amount = round(min(4.0, getattr(item, resource)), 3)
            if amount <= EPS:
                continue
            try:
                payload = PickupPayload(target_id=item.id, resource=resource, amount=amount)
            except (ValueError, TypeError):
                continue
            out.append((payload.model_dump(mode="json"), "pickup"))

        # ROB/ATTACK: justified targets, gated by the resident's personality.
        levers = PERSONALITY_PROFILE.get(own.personality)
        if levers is None:
            return out  # unknown persona never sees violence options
        reasons: dict[str, str] = {}
        for source in threat._damage_sources(obs):  # damaged us within 5 sim-seconds
            reasons[source] = "retaliate"
        alliance = obs.governance.alliance
        proposal = alliance.proposal if alliance else None
        if proposal is not None and proposal.kind == "expel" and proposal.target_id:
            reasons.setdefault(proposal.target_id, "expel_target")
        starving = own.food < 2.0 or own.water < 2.0
        need = "water" if own.water / 0.08 <= own.food / 0.05 + EPS else "food"
        attack_mode = levers.get("attack")
        rob_mode = levers.get("rob")

        for other in obs.agents:
            if other.id == own.id:
                continue
            if own.alliance_id is not None and other.alliance_id == own.alliance_id:
                continue  # alliance charter = peace between members
            if dist(position, tuple(other.position)) > 1.2 + EPS:
                continue
            reason = reasons.get(other.id) or ("starving" if starving else None)
            if reason is None:
                continue
            if attack_mode:
                if attack_mode == "offender":
                    # A punisher only strikes a proven violator (retaliation or
                    # an open expel), never an innocent neighbour out of hunger.
                    if reason in ("retaliate", "expel_target"):
                        try:
                            out.append((AttackPayload(target_id=other.id).model_dump(mode="json"),
                                        "attack_" + reason))
                        except (ValueError, TypeError):
                            pass
                else:
                    try:
                        out.append((AttackPayload(target_id=other.id).model_dump(mode="json"),
                                    "attack_" + reason))
                    except (ValueError, TypeError):
                        pass
            if rob_mode and getattr(own, need) + EPS < 20.0:
                if rob_mode == "needy" and not starving:
                    continue  # a selfish resident only robs when actually short
                amount = round(min(3.0, 20.0 - getattr(own, need)), 3)
                if amount > EPS:
                    try:
                        payload = RobPayload(target_id=other.id, resource=need, amount=amount)
                        out.append((payload.model_dump(mode="json"), "rob_" + reason))
                    except (ValueError, TypeError):
                        pass
        return out[:limit * 3]

    def _extra_deal(self, obs: AgentObservation, limit: int = 3):
        """Binding barter: answer open offers, or propose a swap.

        Unlike the two fixed help strings, an offer is a contract the engine
        settles atomically, so accepting one cannot be reneged on. Only offers
        this resident can actually honour are offered as candidates.
        """
        own = obs.self_state
        position = tuple(own.position)
        now = obs.sim_time
        levers = PERSONALITY_PROFILE.get(own.personality, DEFAULT_PROFILE)
        out: list[tuple[dict, str]] = []
        for message in obs.messages:
            offer = message.offer
            if offer is None or offer.status != "open" or now >= offer.expires_at:
                continue
            if offer.target_id != own.id or offer.proposer_id == own.id:
                continue
            if getattr(own, offer.want_resource) + EPS < offer.want_amount:
                continue  # answering would deterministically fail
            accept_margin = levers.get("accept_margin", 0)
            if accept_margin == "offender":
                # A punisher refuses to trade with a known violator.
                if (own.trust.get(offer.proposer_id, 0.0) < 0
                        or any(e.offender_id == offer.proposer_id
                               for e in obs.governance.evidence)):
                    continue
            else:
                gain = _survival_seconds(offer.give_resource, offer.give_amount)
                cost = _survival_seconds(offer.want_resource, offer.want_amount)
                ratio = gain / cost if cost > EPS else float("inf")
                if accept_margin < 0 and ratio <= 1.0 + 0.05:
                    continue  # selfish: only a clear profit
                if accept_margin == 0 and abs(ratio - 1.0) >= 0.05:
                    continue  # fair: only an even trade
            try:
                payload = DealResponsePayload(kind="accept", offer_id=offer.offer_id)
            except (ValueError, TypeError):
                continue
            out.append((payload.model_dump(mode="json"), "accept_offer"))
        if len(out) >= limit:
            return out[:limit]

        need = "water" if own.water / 0.08 <= own.food / 0.05 + EPS else "food"
        spare = "food" if need == "water" else "water"
        stock = getattr(own, spare)
        amount = round(min(1.0, (stock - 2.0) / 2.0, 2.0), 2)
        if amount <= EPS:
            return out
        peers = [other for other in obs.agents
                 if other.id != own.id and dist(position, tuple(other.position)) <= 3.0 + EPS]
        rank = {"critical": 0, "hurt": 1, "healthy": 2}
        peers.sort(key=lambda other: (rank.get(other.health_band, 3),
                                      dist(position, tuple(other.position)), other.id))
        give_seconds = _survival_seconds(spare, amount)
        margin = levers.get("offer_margin", 0)
        if margin < 0:
            want_seconds = give_seconds * 1.5   # selfish asks for a profit
        elif margin > 0:
            want_seconds = give_seconds * 0.7   # generous accepts a small loss
        else:
            want_seconds = give_seconds         # fair trades even
        want_amount = round(min(2.0, max(0.01, want_seconds * _CONSUMPTION[need])), 2)
        for other in peers[:limit - len(out)]:
            try:
                payload = OfferPayload(target_id=other.id, give_resource=spare,
                                       give_amount=amount, want_resource=need,
                                       want_amount=want_amount)
            except (ValueError, TypeError):
                continue
            out.append((payload.model_dump(mode="json"), "offer_" + spare))
        return out

    def _extra_give(self, obs: AgentObservation, executable, limit: int = 3):
        """GIVE alternatives to the single sharing pick (never while needy)."""
        own = obs.self_state
        if executable or own.personality == "selfish" or own.stamina < 12.0:
            return []
        neighbours = [a for a in obs.agents
                      if a.id != own.id and a.alliance_id == own.alliance_id
                      and dist(tuple(own.position), tuple(a.position)) <= 6.0 + EPS]
        if not neighbours:
            return []
        rank = {"critical": 0, "hurt": 1, "healthy": 2}
        neighbours.sort(key=lambda a: (rank.get(a.health_band, 3),
                                       dist(tuple(own.position), tuple(a.position)), a.id))
        out = []
        for other in neighbours[:limit]:
            resource = "water" if own.water / 0.08 <= own.food / 0.05 + EPS else "food"
            stock = getattr(own, resource)
            if stock + EPS < 2.0:
                continue
            amount = round(min(1.0, stock - 1.0), 3)
            if amount <= EPS:
                continue
            try:
                payload = GivePayload(target_id=other.id, resource=resource, amount=amount)
            except (ValueError, TypeError):
                continue
            out.append((payload.model_dump(mode="json"), "give_" + resource))
        return out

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
