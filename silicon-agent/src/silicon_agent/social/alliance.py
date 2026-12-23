"""Local-only alliance A rules. The backend remains the membership authority."""
from copy import deepcopy
from math import dist

from ..contracts.observation import AgentObservation
from ..policies.personalities import DEFAULT_PROFILE, PERSONALITY_PROFILE

EPS = 1e-9


class AlliancePolicy:
    """Per-run/per-resident history; enumeration never records an attempt.

    A repeated observation is idempotent. Exit history requires observations at
    most 0.5 simulated seconds apart, not two endpoints or a background poller.
    """

    def __init__(self):
        self.reset()

    def reset(self):
        self._identity = None
        self._sample = None
        self._group = None
        self._negative_since = None
        self._last_time = None
        self._retry = {}
        self._low_rest = False

    def observe(self, obs: AgentObservation):
        if not isinstance(obs, AgentObservation):
            raise TypeError('expected AgentObservation')
        identity = (obs.run_id, obs.self_state.id)
        sample = (obs.tick_id, obs.sim_time)
        if (identity != self._identity or
                (self._sample is not None and
                 (sample[0] < self._sample[0] or sample[1] < self._sample[1]))):
            self.reset()
            self._identity = identity
        if sample == self._sample:
            return
        own, alliance = obs.self_state, obs.governance.alliance
        members = (() if alliance is None else
                   tuple(sorted(m for m in alliance.members if m != own.id)))
        group = None if alliance is None else (alliance.id, members)
        valid = (own.alive and alliance is not None and
                 own.alliance_id == obs.governance.alliance_id == alliance.id and
                 own.id in alliance.members and bool(members) and
                 all(own.trust.get(m, 0.0) < 0 for m in members))
        continuous = (self._last_time is not None and group == self._group and
                      0 <= obs.sim_time - self._last_time <= 0.5 + EPS)
        if not valid:
            self._negative_since = None
        elif not continuous or self._negative_since is None:
            self._negative_since = obs.sim_time
        if not own.alive or own.stamina >= 45:
            self._low_rest = False
        elif own.stamina < 12:
            self._low_rest = True
        self._group, self._last_time, self._sample = group, obs.sim_time, sample

    def _available(self, obs, key):
        return obs.sim_time + EPS >= self._retry.get(key, -float('inf'))

    def _violation(self, obs, target):
        """A resident is treated as an offender with a negative trust or evidence."""
        return (obs.self_state.trust.get(target, 0.0) < 0
                or any(e.offender_id == target for e in obs.governance.evidence))

    def noninstant_allowed(self, obs):
        self.observe(obs)
        own = obs.self_state
        return (own.alive and own.action in ('IDLE', 'REST') and not self._low_rest)

    def ranked_candidates(self, obs: AgentObservation) -> tuple[dict, ...]:
        self.observe(obs)
        own, gov, now = obs.self_state, obs.governance, obs.sim_time
        if not self.noninstant_allowed(obs):
            return ()
        if gov.alliance_id is not None:
            alliance = gov.alliance
            if (alliance is not None and own.alliance_id == alliance.id == gov.alliance_id
                    and own.id in alliance.members and self._negative_since is not None
                    and now - self._negative_since + EPS >= 10
                    and self._available(obs, ('leave', alliance.id))):
                return ({'action': 'leave'},)
            return ()
        if own.alliance_id is not None or now + EPS < gov.cooldown_until:
            return ()
        nearby = {a.id: a for a in obs.agents
                  if a.id != own.id and dist(own.position, a.position) <= 3 + EPS}
        live_apps = sorted((a for a in gov.applications if now < a.expires_at), key=lambda a: a.id)
        profile = PERSONALITY_PROFILE.get(own.personality, DEFAULT_PROFILE)
        cooperate = profile["cooperate"]
        joins, accepts, applies = [], [], []
        for app in live_apps:
            if app.applicant_id == own.id and app.approved:
                if own.trust.get(app.target_id, 0.0) < 0:
                    continue
                if app.alliance_id is None:
                    # Proximity was checked when the application was filed; the
                    # join itself must not need the pair to still be co-located.
                    legal = True
                else:
                    legal = any(a.alliance_id == app.alliance_id for a in nearby.values())
                if legal and self._available(obs, ('join', app.target_id)):
                    joins.append({'action': 'join', 'application_id': app.id})
            elif (app.target_id == own.id and app.alliance_id is None and not app.approved
                  and own.trust.get(app.applicant_id, 0.0) >= 0
                  and self._available(obs, ('accept', app.applicant_id))):
                # Answering does not require co-location: the application itself
                # already required it, and the backend re-checks the hard rules.
                if cooperate == "clean" and self._violation(obs, app.applicant_id):
                    continue  # a punisher will not admit a known violator
                accepts.append({'action': 'accept', 'application_id': app.id})
        if not any(a.applicant_id == own.id for a in live_apps):
            targets = sorted(nearby.values(), key=lambda a: (
                -own.trust.get(a.id, 0.0), dist(own.position, a.position), a.id))
            for target in targets:
                if (own.trust.get(target.id, 0.0) >= 0 and
                        (target.alliance_id is not None or own.id < target.id) and
                        self._available(obs, ('apply', target.id))):
                    if cooperate == "secure" and not (
                            own.hp >= 70 and own.food >= 5 and own.water >= 5):
                        break  # a selfish resident only allies once safe and stocked
                    if cooperate == "clean" and self._violation(obs, target.id):
                        continue  # a punisher never courts a known violator
                    applies.append({'action': 'apply', 'target_id': target.id})
        return tuple(deepcopy(joins + accepts + applies))

    legal_candidates = ranked_candidates

    def choose(self, obs):
        candidates = self.ranked_candidates(obs)
        return candidates[0] if candidates else None

    decide = choose

    def mark_attempt(self, obs, payload):
        self.observe(obs)
        action = payload.get('action')
        if action == 'apply':
            target = payload['target_id']
        elif action in ('accept', 'join'):
            app = next((a for a in obs.governance.applications
                        if a.id == payload['application_id']), None)
            if app is None:
                return
            target = app.target_id if action == 'join' else app.applicant_id
        elif action == 'leave':
            target = obs.governance.alliance_id
        else:
            return
        # Submission consumes the retry interval even when the backend rejects it.
        self._retry[(action, target)] = obs.sim_time + 5
