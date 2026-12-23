"""Finite alliance rules and soft quotas on the simulation clock (proposal v2 §6)."""

from dataclasses import dataclass, field
from math import dist, isfinite


QUOTAS = {"food": (2, 4, 6), "water": (2, 4, 8)}
INITIAL_QUOTAS = {"food": 4, "water": 4}
# Mutable rules an alliance may amend by vote. Quotas remain the authoritative
# harvest limit (alliance.quotas) and are mirrored here; meeting_period and
# vote_rule change the governance loop itself. Choices are closed sets so a
# proposal can never reach an unsupported value.
RULES = {
    "food_quota": {"choices": (2, 4, 6), "default": 4},
    "water_quota": {"choices": (2, 4, 8), "default": 4},
    "meeting_period": {"choices": (30, 60, 120), "default": 60},
    "vote_rule": {"choices": ("majority", "two_thirds"), "default": "majority"},
}
DEFAULT_RULES = {name: spec["default"] for name, spec in RULES.items()}
EPS = 1e-9
# How long a formation application stays actionable. It used to be 30 s, which
# is exactly one council period: the recipient only re-decides 30 s later, so
# every application expired before anyone could ever accept it and no alliance
# could form from scratch. Three periods give both sides a real window.
FORMATION_WINDOW = 90.0


@dataclass
class Application:
    id: str
    applicant: str
    target: str
    alliance: str | None
    expires_at: float
    approved: bool = False


@dataclass
class Proposal:
    id: str
    kind: str
    proposer: str
    target: str | None = None
    application: str | None = None
    resource: str | None = None
    quota: int | None = None
    rule: str | None = None
    value: int | str | None = None
    evidence: str | None = None
    deadline: float | None = None
    eligible: set[str] = field(default_factory=set)
    votes: dict[str, str] = field(default_factory=dict)


@dataclass
class Alliance:
    id: str
    members: set[str]
    founded_at: float
    next_meeting_at: float
    quotas: dict[str, int]
    waiting: list[Proposal] = field(default_factory=list)
    discarded: list[Proposal] = field(default_factory=list)
    current: Proposal | None = None
    used: dict[tuple[str, str], float] = field(default_factory=dict)
    usage_window: int = 0
    rules: dict = field(default_factory=lambda: dict(DEFAULT_RULES))


@dataclass(frozen=True)
class PendingAction:
    agent: str
    kind: str
    end_tick: int
    reference: str


class Governance:
    """The world remains owner of physical effects; this class owns institutions."""

    def __init__(self, mode: str):
        if mode not in ("none", "fixed", "threshold", "negotiated"):
            raise ValueError("unknown governance mode")
        self.mode = mode
        self._next_id = 0
        self._alliances: dict[str, Alliance] = {}
        self._members: dict[str, str] = {}
        self._applications: dict[str, Application] = {}
        self._cooldown: dict[str, float] = {}
        self._actions: dict[str, PendingAction] = {}
        self._evidence: dict[str, tuple[dict, frozenset[str]]] = {}

    def _id(self, kind):
        self._next_id += 1
        return f"{kind}-{self._next_id}"

    @staticmethod
    def _alive(world, agent_id):
        agent = world.agents.get(agent_id)
        return agent is not None and agent.alive

    @classmethod
    def _near(cls, world, a, b, radius=3):
        return (cls._alive(world, a) and cls._alive(world, b)
                and dist(world.agents[a].position, world.agents[b].position) <= radius + EPS)

    def membership(self, agent_id):
        return self._members.get(agent_id)

    def _alliance(self, agent_id):
        return self._alliances.get(self.membership(agent_id))

    def _window(self, alliance, t):
        return int((max(0, t - alliance.founded_at) + EPS) // 10)

    def _remaining(self, world, alliance, agent_id, resource):
        used = (alliance.used.get((agent_id, resource), 0)
                if alliance.usage_window == self._window(alliance, world.sim_time) else 0)
        return max(0, alliance.quotas[resource] - used)

    @staticmethod
    def _check_quantity(resource, quantity, violate):
        if resource not in QUOTAS or type(violate) is not bool:
            raise ValueError("invalid harvest resource or violation flag")
        if type(quantity) not in (int, float) or not isfinite(quantity) or quantity < 0:
            raise ValueError("harvest quantity must be finite and nonnegative")

    def harvest_limit(self, world, agent_id, resource, requested, violate):
        self._check_quantity(resource, requested, violate)
        alliance = self._alliance(agent_id)
        if violate or alliance is None or resource not in alliance.quotas:
            return requested
        return min(requested, self._remaining(world, alliance, agent_id, resource))

    def record_harvest(self, world, agent_id, resource, actual, violate):
        self._check_quantity(resource, actual, violate)
        alliance = self._alliance(agent_id)
        if alliance is None or resource not in alliance.quotas or not actual:
            return
        remaining = self._remaining(world, alliance, agent_id, resource)
        excess = actual - remaining
        if excess > EPS and not violate:
            raise ValueError("non-violating harvest was not limited first")
        window = self._window(alliance, world.sim_time)
        if alliance.usage_window != window:
            alliance.used.clear()
            alliance.usage_window = window
        key = (agent_id, resource)
        alliance.used[key] = alliance.used.get(key, 0) + actual
        if excess > EPS:
            witnesses = self._witnesses(world, alliance, agent_id)
            event = world.emit("quota_violation", alliance_id=alliance.id, agent_id=agent_id,
                               resource=resource, actual=actual, excess=excess,
                               quota=alliance.quotas[resource], window=window,
                               witness_ids=sorted(witnesses))
            self._store_evidence(event["event_id"], alliance, agent_id, "quota", witnesses)

    def _witnesses(self, world, alliance, actor):
        return {member for member in alliance.members if member != actor
                and self._near(world, actor, member, 6)}

    def _store_evidence(self, event_id, alliance, offender, kind, witnesses):
        self._evidence[event_id] = ({"event_id": event_id, "alliance_id": alliance.id,
                                    "offender_id": offender, "kind": kind}, frozenset(witnesses))

    def record_hostility(self, world, attacker_id, victim_id, event_id, kind):
        """Called by the physical system for a real, resolved attack or robbery."""
        if kind not in ("attack", "rob") or not isinstance(event_id, str) or not event_id:
            raise ValueError("invalid hostility evidence")
        alliance = self._alliance(attacker_id)
        if (alliance is None or victim_id not in alliance.members or victim_id == attacker_id
                or event_id in self._evidence):
            return
        witnesses = self._witnesses(world, alliance, attacker_id) | {victim_id}
        self._store_evidence(event_id, alliance, attacker_id, kind, witnesses)
        world.emit("alliance_violation", evidence_id=event_id, alliance_id=alliance.id,
                   agent_id=attacker_id, victim_id=victim_id, violation=kind,
                   witness_ids=sorted(witnesses))

    @staticmethod
    def _application_dict(app):
        return {"id": app.id, "applicant_id": app.applicant, "target_id": app.target,
                "alliance_id": app.alliance, "approved": app.approved, "expires_at": app.expires_at}

    @staticmethod
    def _proposal_dict(prop):
        if prop is None:
            return None
        return {"id": prop.id, "kind": prop.kind, "proposer_id": prop.proposer,
                "deadline": prop.deadline, "target_id": prop.target, "resource": prop.resource,
                "quota": prop.quota, "rule": prop.rule, "value": prop.value,
                "eligible": sorted(prop.eligible), "votes_cast": len(prop.votes)}

    def _alliance_dict(self, alliance):
        return {"id": alliance.id, "members": sorted(alliance.members),
                "quotas": dict(alliance.quotas), "founded_at": alliance.founded_at,
                "next_meeting_at": alliance.next_meeting_at, "proposal": self._proposal_dict(alliance.current),
                "rules": dict(alliance.rules), "no_attack": True, "no_rob": True}

    def snapshot(self):
        return [self._alliance_dict(a) for a in self._alliances.values()]

    def observation(self, world, agent_id):
        alliance = self._alliance(agent_id)
        memberships = None if alliance is None else self._alliance_dict(alliance)
        if memberships is not None:
            memberships["remaining_quota"] = {resource: self._remaining(world, alliance, agent_id, resource)
                                              for resource in alliance.quotas}
        return {"alliance_id": self.membership(agent_id), "alliance": memberships,
                "applications": [self._application_dict(a) for a in self._applications.values()
                                 if a.expires_at > world.sim_time and (agent_id in (a.applicant, a.target)
                                     or (alliance is not None and a.alliance == alliance.id))],
                "evidence": [dict(item) for item, seen in self._evidence.values()
                             if alliance is not None and item["alliance_id"] == alliance.id and agent_id in seen],
                "cooldown_until": self._cooldown.get(agent_id, 0)}

    @staticmethod
    def _args(payload, *fields):
        if set(payload) != {"action", *fields}:
            raise ValueError("unexpected or missing governance fields")
        return [payload[key] for key in fields]

    @staticmethod
    def _string(value):
        if not isinstance(value, str) or not value:
            raise ValueError("expected a nonempty identifier")
        return value

    def awaiting(self, world, agent_id):
        """True while this resident has an open (pending or approved) application.

        The baseline forager must not walk an applicant away from the spot: the
        approve/join handshake has to complete before the resident wanders off,
        and a resident that leaves strands its own application until it expires.
        """
        return any(app.applicant == agent_id and world.sim_time < app.expires_at
                   for app in self._applications.values())

    def _free(self, world, agent_id):
        return (self._alive(world, agent_id) and self.membership(agent_id) is None
                and world.sim_time + EPS >= self._cooldown.get(agent_id, 0))

    def _queue_action(self, world, agent_id, kind, reference):
        if agent_id in self._actions:
            raise ValueError("agent already has a pending governance action")
        end_tick = world.tick_id + 10  # 0.5 simulated seconds at the engine's fixed 20 Hz
        lock = getattr(world, "lock_governance_action", None)
        if lock is not None:
            lock(agent_id, end_tick)
        elif getattr(world.agents[agent_id], "action", None) is not None:
            raise ValueError("governance action requires an idle agent")
        self._actions[agent_id] = PendingAction(agent_id, kind, end_tick, reference)
        world.emit("governance_action_started", agent_id=agent_id, action=kind,
                   reference_id=reference, ends_tick=end_tick)
        return {"pending": True, "ends_tick": end_tick}

    def submit(self, world, agent_id, payload):
        self._string(agent_id)
        if not self._alive(world, agent_id):
            raise ValueError("governance requires a living actor")
        if not isinstance(payload, dict):
            raise ValueError("governance payload must be an object")
        action = self._string(payload.get("action"))
        if action == "apply":
            target, = self._args(payload, "target_id")
            return self._apply(world, agent_id, self._string(target))
        if action in ("accept", "join"):
            app_id, = self._args(payload, "application_id")
            app = self._applications.get(self._string(app_id))
            if app is None or world.sim_time >= app.expires_at:
                raise ValueError("application is missing or expired")
            if action == "accept":
                # Proximity was required when the application was FILED; answering
                # it later must not need the pair to still be co-located, or an
                # applicant who walked off to forage can never be admitted.
                if (app.target != agent_id or app.alliance is not None or app.approved
                        or not self._free(world, agent_id) or not self._free(world, app.applicant)):
                    raise ValueError("this formation application cannot be accepted")
                app.approved = True
                app.expires_at = world.sim_time + FORMATION_WINDOW
                world.emit("alliance_application_approved", application_id=app.id, agent_id=agent_id,
                           applicant_id=app.applicant, expires_at=app.expires_at)
                return {"application_id": app.id, "approved": True}
            if app.applicant != agent_id or not self._join_possible(world, app):
                raise ValueError("applicant is not eligible to join")
            return self._queue_action(world, agent_id, "join", app.id)
        alliance = self._alliance(agent_id)
        if alliance is None:
            raise ValueError("action requires alliance membership")
        if action == "leave":
            self._args(payload)
            return self._queue_action(world, agent_id, "leave", alliance.id)
        if action == "propose":
            return self._propose(world, agent_id, alliance, payload)
        if action == "vote":
            prop_id, vote = self._args(payload, "proposal_id", "vote")
            prop = alliance.current
            if (prop is None or self._string(prop_id) != prop.id or world.sim_time >= prop.deadline
                    or agent_id not in prop.eligible or agent_id in prop.votes):
                raise ValueError("agent cannot vote on this proposal now")
            if vote not in ("yes", "no", "abstain"):
                raise ValueError("vote must be yes, no, or abstain")
            prop.votes[agent_id] = vote
            world.emit("governance_vote", alliance_id=alliance.id, proposal_id=prop.id,
                       agent_id=agent_id, vote=vote)
            return {"proposal_id": prop.id, "vote": vote}
        raise ValueError("unknown governance action")

    def _apply(self, world, agent_id, target):
        if (target == agent_id or not self._free(world, agent_id)
                or not self._near(world, agent_id, target)):
            raise ValueError("application requires a free, living actor and nearby target")
        alliance = self._alliance(target)
        if (alliance is not None and len(alliance.members) >= 6
                or alliance is None and not self._free(world, target)):
            raise ValueError("target cannot accept a member")
        if any(a.applicant == agent_id and world.sim_time < a.expires_at
               and ((alliance is None and a.target == target) or
                    (alliance is not None and a.alliance == alliance.id))
               for a in self._applications.values()):
            raise ValueError("application already pending")
        expires = (world.sim_time + FORMATION_WINDOW if alliance is None
                   else alliance.next_meeting_at + 10 + EPS)
        app = Application(self._id("application"), agent_id, target,
                          alliance.id if alliance else None, expires)
        self._applications[app.id] = app
        if alliance is not None:
            self._enqueue(world, alliance, Proposal(self._id("proposal"), "admit", agent_id,
                                                    target=agent_id, application=app.id))
        world.emit("alliance_application", application_id=app.id, applicant_id=agent_id,
                   target_id=target, alliance_id=app.alliance, expires_at=app.expires_at)
        return {"application_id": app.id, "expires_at": expires}

    def _join_possible(self, world, app):
        if not app.approved or not self._free(world, app.applicant) or world.sim_time >= app.expires_at:
            return False
        if app.alliance is None:
            # Formation: proximity was already required when the application was
            # filed, so the final join is not re-gated on distance. Re-checking it
            # made every approved pair fail once either side walked off to forage,
            # which is why zero alliances ever formed from scratch.
            return self._free(world, app.target)
        alliance = self._alliances.get(app.alliance)
        return (alliance is not None and len(alliance.members) < 6
                and any(self._near(world, app.applicant, m) for m in alliance.members))

    def _enqueue(self, world, alliance, proposal):
        alliance.waiting.append(proposal)
        world.emit("governance_proposal_queued", alliance_id=alliance.id,
                   proposal_id=proposal.id, proposal_kind=proposal.kind, proposer_id=proposal.proposer,
                   target_id=proposal.target, resource=proposal.resource, quota=proposal.quota,
                   evidence_id=proposal.evidence, application_id=proposal.application)
        return {"proposal_id": proposal.id}

    def _propose(self, world, agent_id, alliance, payload):
        kind = payload.get("kind")
        if kind == "quota":
            _, resource, quota = self._args(payload, "kind", "resource", "quota")
            if (self.mode != "negotiated" or self._string(resource) not in QUOTAS
                    or type(quota) is not int or quota not in QUOTAS[resource]):
                raise ValueError("unsupported quota amendment")
            prop = Proposal(self._id("proposal"), kind, agent_id, resource=resource, quota=quota)
        elif kind == "rule":
            _, rule, value = self._args(payload, "kind", "rule", "value")
            rule = self._string(rule)
            spec = RULES.get(rule)
            if (self.mode != "negotiated" or spec is None or value not in spec["choices"]
                    or value == alliance.rules.get(rule, spec["default"])):
                raise ValueError("unsupported rule amendment")
            prop = Proposal(self._id("proposal"), kind, agent_id, rule=rule, value=value)
        elif kind == "expel":
            _, target, event_id = self._args(payload, "kind", "target_id", "evidence_id")
            target, event_id = self._string(target), self._string(event_id)
            evidence = self._evidence.get(event_id)
            if (target == agent_id or target not in alliance.members or not self._alive(world, target)
                    or evidence is None or evidence[0]["alliance_id"] != alliance.id
                    or evidence[0]["offender_id"] != target or agent_id not in evidence[1]):
                raise ValueError("expulsion requires accessible evidence against a living ally")
            prop = Proposal(self._id("proposal"), kind, agent_id, target=target, evidence=event_id)
        else:
            raise ValueError("unsupported governance proposal")
        return self._enqueue(world, alliance, prop)

    def member_removed(self, agent_id, world):
        """World death hook. Does not add a voluntary departure cooldown."""
        self._actions.pop(agent_id, None)
        self._remove_member(world, agent_id, "death")
        for app_id, app in tuple(self._applications.items()):
            if app.applicant == agent_id or (app.alliance is None and app.target == agent_id):
                self._expire_application(world, app_id, "death")

    def _remove_member(self, world, agent_id, reason):
        alliance = self._alliance(agent_id)
        if alliance is None:
            return
        del self._members[agent_id]
        alliance.members.remove(agent_id)
        if alliance.current:
            alliance.current.eligible.discard(agent_id)
            alliance.current.votes.pop(agent_id, None)
        if reason != "death":
            self._cooldown[agent_id] = world.sim_time + 20
        world.emit("alliance_member_removed", agent_id=agent_id, alliance_id=alliance.id,
                   reason=reason, cooldown_until=self._cooldown.get(agent_id))
        if len(alliance.members) < 2:
            for survivor in alliance.members:
                self._members.pop(survivor, None)
            del self._alliances[alliance.id]
            for app_id, app in tuple(self._applications.items()):
                if app.alliance == alliance.id:
                    self._expire_application(world, app_id, "alliance_dissolved")
            for event_id, (item, _) in tuple(self._evidence.items()):
                if item["alliance_id"] == alliance.id:
                    del self._evidence[event_id]
            world.emit("alliance_dissolved", alliance_id=alliance.id,
                       remaining_members=sorted(alliance.members))

    def _expire_application(self, world, app_id, reason):
        app = self._applications.pop(app_id, None)
        if app is not None:
            world.emit("alliance_application_expired", application_id=app.id, reason=reason)

    def _complete_action(self, world, action):
        agent = action.agent
        if not self._alive(world, agent):
            return
        if action.kind == "leave":
            if self.membership(agent) == action.reference:
                self._remove_member(world, agent, "left")
                return
        else:
            app = self._applications.get(action.reference)
            if app is not None and self._join_possible(world, app):
                del self._applications[app.id]
                if app.alliance is None:
                    alliance = Alliance(self._id("alliance"), {agent, app.target}, world.sim_time,
                                        world.sim_time + 60, dict(INITIAL_QUOTAS) if self.mode != "none" else {},
                                        rules=dict(DEFAULT_RULES) if self.mode != "none" else {})
                    self._alliances[alliance.id] = alliance
                    for member in alliance.members:
                        self._members[member] = alliance.id
                    world.emit("alliance_created", alliance_id=alliance.id, members=sorted(alliance.members),
                               quotas=dict(alliance.quotas), application_id=app.id)
                else:
                    alliance = self._alliances[app.alliance]
                    alliance.members.add(agent)
                    self._members[agent] = alliance.id
                    world.emit("alliance_member_joined", alliance_id=alliance.id, agent_id=agent,
                               application_id=app.id)
                return
        world.emit("governance_action_failed", action=action.kind, agent_id=agent,
                   reference_id=action.reference, reason="eligibility_changed")

    @staticmethod
    def _quota_change(world, alliance, resource, quota, source, proposal_id=None):
        old = alliance.quotas[resource]
        if old != quota:
            alliance.quotas[resource] = quota
            alliance.rules[f"{resource}_quota"] = quota
            world.emit("alliance_quota_changed", alliance_id=alliance.id, resource=resource,
                       old_quota=old, new_quota=quota, source=source, proposal_id=proposal_id,
                       effective_sim_time=world.sim_time)

    @staticmethod
    def _rule_change(world, alliance, rule, value, source, proposal_id=None):
        """Apply an amended rule; quota rules keep alliance.quotas authoritative."""
        old = alliance.rules.get(rule, DEFAULT_RULES.get(rule))
        if old == value:
            return
        if rule in ("food_quota", "water_quota"):
            Governance._quota_change(world, alliance, rule.split("_")[0], value, source, proposal_id)
        else:
            alliance.rules[rule] = value
        world.emit("alliance_rule_changed", alliance_id=alliance.id, rule=rule,
                   old_value=old, new_value=value, source=source, proposal_id=proposal_id,
                   effective_sim_time=world.sim_time)

    def _threshold(self, world, alliance):
        # One deterministic check on the existing meeting cadence; no access to private inventories.
        for resource, nodes in (("food", world.plants), ("water", world.waters)):
            capacity = sum(node.capacity for node in nodes.values())
            if not capacity:
                continue
            ratio = sum(node.amount for node in nodes.values()) / capacity
            low, normal, high = QUOTAS[resource]
            quota = low if ratio < 0.25 else high if ratio > 0.60 else normal
            self._quota_change(world, alliance, resource, quota, "threshold")

    def _start_meeting(self, world, alliance):
        opened_at = alliance.next_meeting_at
        alliance.next_meeting_at += alliance.rules.get("meeting_period", 60)
        if self.mode == "threshold":
            self._threshold(world, alliance)
        if not alliance.waiting:
            return
        # Insertion order is submission time, with a deterministic ID for equal ticks.
        prop, *unselected = alliance.waiting
        alliance.discarded = unselected
        alliance.waiting = []
        prop.deadline = opened_at + 10
        prop.eligible = {m for m in alliance.members if self._alive(world, m)}
        if prop.kind == "expel":
            prop.eligible.discard(prop.target)
        alliance.current = prop
        world.emit("governance_vote_opened", alliance_id=alliance.id, proposal_id=prop.id,
                   proposal_kind=prop.kind, deadline=prop.deadline, eligible=sorted(prop.eligible))

    def _close_meeting(self, world, alliance):
        prop = alliance.current
        alliance.current = None
        eligible = {m for m in prop.eligible if m in alliance.members and self._alive(world, m)}
        yes = sum(prop.votes.get(m) == "yes" for m in eligible)
        if alliance.rules.get("vote_rule", "majority") == "two_thirds":
            passed = bool(eligible) and yes * 3 > len(eligible) * 2
        else:
            passed = bool(eligible) and yes * 2 > len(eligible)
        reason = "passed" if passed else "no_majority"
        if passed and prop.kind == "admit":
            app = self._applications.get(prop.application)
            if app is None or not self._free(world, app.applicant) or len(alliance.members) >= 6:
                passed, reason = False, "admission_ineligible"
        if passed and prop.kind == "expel" and prop.target not in alliance.members:
            passed, reason = False, "target_not_member"
        world.emit("governance_vote_closed", alliance_id=alliance.id, proposal_id=prop.id,
                   proposal_kind=prop.kind, eligible=sorted(eligible), yes=yes, passed=passed, reason=reason)
        for discarded in alliance.discarded:
            self._expire_application(world, discarded.application, "not_selected")
            world.emit("governance_proposal_expired", alliance_id=alliance.id,
                       proposal_id=discarded.id, reason="not_selected")
        alliance.discarded.clear()
        if not passed:
            self._expire_application(world, prop.application, reason)
        elif prop.kind == "admit":
            app.approved, app.expires_at = True, world.sim_time + FORMATION_WINDOW
            world.emit("alliance_application_approved", alliance_id=alliance.id,
                       application_id=app.id, applicant_id=app.applicant, expires_at=app.expires_at)
        elif prop.kind == "quota":
            self._quota_change(world, alliance, prop.resource, prop.quota, "vote", prop.id)
        elif prop.kind == "rule":
            self._rule_change(world, alliance, prop.rule, prop.value, "vote", prop.id)
        elif prop.kind == "expel":
            self._remove_member(world, prop.target, "expelled")

    def advance(self, world):
        """Called once at the fixed-step safe boundary, never while paused."""
        for agent in tuple(self._members):
            if not self._alive(world, agent):
                self.member_removed(agent, world)
        for agent, action in tuple(self._actions.items()):
            if world.tick_id >= action.end_tick:
                del self._actions[agent]
                self._complete_action(world, action)
        for alliance in tuple(self._alliances.values()):
            # If a headless fixture jumps ticks, process elapsed deadlines in their original order.
            while alliance.id in self._alliances:
                if alliance.current and world.sim_time + EPS >= alliance.current.deadline:
                    self._close_meeting(world, alliance)
                elif alliance.current is None and world.sim_time + EPS >= alliance.next_meeting_at:
                    self._start_meeting(world, alliance)
                else:
                    break
        for app_id, app in tuple(self._applications.items()):
            if world.sim_time >= app.expires_at:
                self._expire_application(world, app_id, "deadline")
