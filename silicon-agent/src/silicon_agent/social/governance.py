"""Week4 A/B/C/G local policy and separate hard-safe model choice enumeration.

No world, hidden queues, vote records, extra observation fields or tally authority.
User-confirmed: expel shares the per-person/per-meeting attempt budget, but
NOT quota's pre-meeting 10s/min-ID gate. Native backend validation still applies.
"""
from copy import deepcopy

from ..contracts.observation import AgentObservation
from ..contracts.week4 import native_payload
from .alliance import AlliancePolicy, EPS

QUOTAS = {'food': (2, 4, 6), 'water': (2, 4, 8)}

# Mirror of the backend RULES registry. 'resource' marks a rule that is really a
# quota amendment (votes recommend by local scarcity); the others have no local
# preference and are left to the model.
RULES = {
    'food_quota': {'choices': (2, 4, 6), 'default': 4, 'resource': 'food'},
    'water_quota': {'choices': (2, 4, 8), 'default': 4, 'resource': 'water'},
    'meeting_period': {'choices': (30, 60, 120), 'default': 60, 'resource': None},
    'vote_rule': {'choices': ('majority', 'two_thirds'), 'default': 'majority', 'resource': None},
}


def expected_quota(obs: AgentObservation, resource: str) -> int | None:
    """Current *local* amount/capacity, not backend threshold's global ratio."""
    kinds = ('plant', 'food') if resource == 'food' else ('water',)
    nodes = [node for node in obs.resources if node.kind in kinds]
    capacity = sum(node.capacity for node in nodes)
    if capacity <= 0:
        return None
    ratio = sum(node.amount for node in nodes) / capacity
    low, middle, high = QUOTAS[resource]
    return low if ratio < .25 else high if ratio > .60 else middle


class GovernancePolicy:
    """One session; reset explicitly when a fixed run-id is reused for a new world.

    observe/choose/ranked_candidates/legal_candidates are attempt-idempotent.
    Only mark_attempt consumes a selected command, including rejected submissions.
    Model choices vary preference but cannot bypass the handoff's hard conditions.
    """

    def __init__(self, *, mode='none'):
        if mode not in ('none', 'fixed', 'threshold', 'negotiated'):
            raise ValueError('unknown governance mode')
        self.mode = mode
        self.reset()

    def reset(self):
        self.alliance = AlliancePolicy()
        self._identity = None
        self._sample = None
        self._votes = set()
        self._meetings = set()
        self._next_attempt = -float('inf')

    def observe(self, obs: AgentObservation):
        if not isinstance(obs, AgentObservation):
            raise TypeError('expected AgentObservation')
        identity, sample = (obs.run_id, obs.self_state.id), (obs.tick_id, obs.sim_time)
        if (identity != self._identity or
                (self._sample is not None and
                 (sample[0] < self._sample[0] or sample[1] < self._sample[1]))):
            self.reset()
            self._identity = identity
        self.alliance.observe(obs)
        self._sample = sample

    @staticmethod
    def _member(obs):
        own, gov, alliance = obs.self_state, obs.governance, obs.governance.alliance
        return (alliance is not None and own.id in alliance.members and
                own.alliance_id == gov.alliance_id == alliance.id)

    @staticmethod
    def _evidence(obs, target):
        alliance = obs.governance.alliance
        if alliance is None:
            return ()
        return tuple(e for e in obs.governance.evidence
                     if e.alliance_id == alliance.id and e.offender_id == target)

    def _vote(self, obs, *, model):
        if not self._member(obs):
            return []
        own, alliance, now = obs.self_state, obs.governance.alliance, obs.sim_time
        prop = alliance.proposal
        if (prop is None or prop.deadline is None or now >= prop.deadline or
                own.id not in prop.eligible or (alliance.id, prop.id) in self._votes or
                prop.kind not in ('admit', 'quota', 'expel', 'rule')):
            return []
        if prop.kind == 'admit':
            matched = any(app.applicant_id == prop.target_id and
                          app.alliance_id == alliance.id and not app.approved and
                          now < app.expires_at for app in obs.governance.applications)
            safe_yes = (matched and prop.target_id is not None and
                        prop.target_id not in alliance.members and
                        own.trust.get(prop.target_id, 0.0) >= 0 and
                        not self._evidence(obs, prop.target_id))
            recommendation = 'yes' if safe_yes else 'no'
        elif prop.kind == 'expel':
            safe_yes = (prop.target_id is not None and prop.target_id != own.id and
                        prop.target_id in alliance.members and
                        bool(self._evidence(obs, prop.target_id)))
            # The projection cannot verify the proposal's exact evidence reference.
            recommendation = 'yes' if safe_yes else 'abstain'
        elif prop.kind == 'rule':
            spec = RULES.get(prop.rule)
            if spec is None or prop.value not in spec['choices']:
                safe_yes, recommendation = False, 'abstain'
            elif spec['resource'] is not None:
                resource = spec['resource']
                current = alliance.quotas.get(resource)
                desired = expected_quota(obs, resource)
                safe_yes = True
                if desired is None or current is None:
                    recommendation = 'abstain'
                else:
                    before, after = abs(current - desired), abs(prop.value - desired)
                    recommendation = 'yes' if after < before else 'no' if after > before else 'abstain'
            else:
                # meeting_period / vote_rule: no local preference; the model decides.
                safe_yes, recommendation = True, 'abstain'
        else:
            safe_yes = (prop.resource in QUOTAS and
                        type(prop.quota) is int and prop.quota in QUOTAS[prop.resource])
            desired = expected_quota(obs, prop.resource) if prop.resource in QUOTAS else None
            current = alliance.quotas.get(prop.resource)
            if not safe_yes or desired is None or current is None:
                recommendation = 'abstain'
            else:
                before, after = abs(current - desired), abs(prop.quota - desired)
                recommendation = 'yes' if after < before else 'no' if after > before else 'abstain'
        opinions = [recommendation]
        if model:
            opinions += [v for v in ('yes', 'no', 'abstain')
                         if v != recommendation and (v != 'yes' or safe_yes)]
        return [{'action': 'vote', 'proposal_id': prop.id, 'vote': vote} for vote in opinions]

    def _proposals(self, obs, *, model):
        if not self._member(obs) or not self.alliance.noninstant_allowed(obs):
            return []
        own, alliance, now = obs.self_state, obs.governance.alliance, obs.sim_time
        meeting = (alliance.id, alliance.next_meeting_at)
        if meeting in self._meetings:
            return []
        candidates = []
        if own.personality == 'punisher':
            evidence = sorted((e for e in obs.governance.evidence
                               if e.alliance_id == alliance.id and
                               e.offender_id != own.id and e.offender_id in alliance.members),
                              key=lambda e: ({'attack': 0, 'rob': 1, 'quota': 2}[e.kind],
                                             own.trust.get(e.offender_id, 0.0),
                                             e.offender_id, e.event_id))
            candidates += [dict(action='propose', kind='expel', target_id=e.offender_id,
                                evidence_id=e.event_id) for e in evidence]
        if (self.mode == 'negotiated' and own.id == min(alliance.members)
                and 0 < alliance.next_meeting_at - now <= 10 + EPS):
            for resource in ('water', 'food'):
                current = alliance.quotas.get(resource)
                if current is None:
                    continue
                desired = expected_quota(obs, resource)
                tiers = ([desired] if not model else
                         ([desired] if desired is not None else []) +
                         [q for q in QUOTAS[resource] if q != desired])
                candidates += [dict(action='propose', kind='quota', resource=resource, quota=q)
                               for q in tiers if q is not None and q != current]
            # Rule sovereignty: only the model proposes non-quota rule changes
            # (meeting cadence and vote threshold). The code fallback never does,
            # so these levers belong to the LLM.
            rules = dict(alliance.rules) if alliance.rules else {}
            for rule in ('meeting_period', 'vote_rule'):
                spec = RULES[rule]
                current = rules.get(rule, spec['default'])
                if model:
                    candidates += [dict(action='propose', kind='rule', rule=rule, value=value)
                                   for value in spec['choices'] if value != current]
        return candidates

    def _candidates(self, obs, *, model):
        self.observe(obs)
        own = obs.self_state
        if (not own.alive or own.action in ('DEAD', 'GOVERNANCE') or
                obs.sim_time + EPS < self._next_attempt):
            return ()
        # All native votes are instantaneous and cannot interrupt finite actions.
        candidates = self._vote(obs, model=model)
        candidates += list(self.alliance.ranked_candidates(obs))
        candidates += self._proposals(obs, model=model)
        return tuple(deepcopy(candidates))

    def ranked_candidates(self, obs: AgentObservation) -> tuple[dict, ...]:
        """G: vote, leave, approved join, accept, apply, expel, water/food quota."""
        return self._candidates(obs, model=False)

    def legal_candidates(self, obs: AgentObservation) -> tuple[dict, ...]:
        """Full hard-safe model menu, not merely the rule recommendation."""
        return self._candidates(obs, model=True)

    def choose(self, obs: AgentObservation) -> dict | None:
        candidates = self.ranked_candidates(obs)
        return candidates[0] if candidates else None

    decide = choose

    def mark_attempt(self, obs: AgentObservation, payload: dict):
        """Call at actual submission, not enumeration or backend acknowledgement.

        Late marking after a backend rejection still consumes the selected attempt.
        The caller must use the authorized observation from selection/submission.
        """
        self.observe(obs)
        payload = native_payload(payload)
        self._next_attempt = max(self._next_attempt, obs.sim_time + .5)
        alliance = obs.governance.alliance
        if payload['action'] == 'vote' and alliance is not None:
            self._votes.add((alliance.id, payload['proposal_id']))
        elif payload['action'] == 'propose' and alliance is not None:
            self._meetings.add((alliance.id, alliance.next_meeting_at))
        self.alliance.mark_attempt(obs, payload)
