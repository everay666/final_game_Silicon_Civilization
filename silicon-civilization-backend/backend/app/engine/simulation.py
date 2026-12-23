"""Authoritative v2 simulation. All time is in fixed ticks; no I/O or wall clock."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from heapq import heappop, heappush
from math import cos, hypot, isfinite, sin
from random import Random

from .clock import DT
from .governance import Governance

TICKS = 20
SIZE = 24
EPS = 1e-9
RESOURCES = ('food', 'water')
CONSUMPTION = {'food': .05, 'water': .08}
SUFFER = {'food': .5, 'water': 1.0}
Position = tuple[float, float]
SPEC = {  # duration ticks, startup stamina, distance, startup-to-startup cooldown
    'HARVEST': (40, 4, 1.5, 0), 'FETCH_WATER': (30, 3, 1.5, 0),
    'GIVE': (10, 1, 1.5, 0), 'PICKUP': (20, 2, 1.5, 0),
    'ROB': (20, 8, 1.2, 80), 'ATTACK': (10, 10, 1.2, 40),
    'HUNT': (16, 8, 1.5, 56),
}
SUSTAINED = ('IDLE', 'REST', 'DEFEND')
INTERRUPTED = ('HARVEST', 'FETCH_WATER', 'REST', 'GIVE', 'PICKUP')


@dataclass(frozen=True)
class Obstacle:
    x: float
    y: float
    width: float
    height: float

    def intersects(self, a: Position, b: Position) -> bool:
        """Clipped segment vs. closed rectangle (including the boundary)."""
        low, high = 0., 1.
        for start, end, left, right in zip(a, b, (self.x, self.y),
                                           (self.x + self.width, self.y + self.height)):
            delta = end - start
            if delta == 0:
                if not left <= start <= right:
                    return False
                continue
            t1, t2 = sorted(((left - start) / delta, (right - start) / delta))
            low, high = max(low, t1), min(high, t2)
            if low > high:
                return False
        return True


@dataclass
class Action:
    kind: str
    start: int
    end: int | None = None
    target_id: str | None = None
    target: Position | None = None
    resource: str | None = None
    amount: float = 0.
    violate: bool = False
    path: list[Position] = field(default_factory=list)
    manual: bool = True


@dataclass
class Agent:
    id: str
    position: Position
    personality: str
    hp: float = 100.
    stamina: float = 80.
    food: float = 6.
    water: float = 6.
    alive: bool = True
    action: Action | None = None
    cooldown: dict[str, int] = field(default_factory=dict)
    retry_at: int = 0
    last_damage: int = -100
    governance_until: int = 0
    short: set[str] = field(default_factory=set)
    memory: list[dict] = field(default_factory=list)
    trust: dict[str, float] = field(default_factory=dict)
    seen_stock: dict[str, tuple[int, float]] = field(default_factory=dict, repr=False)


@dataclass
class Node:
    id: str
    kind: str
    position: Position
    amount: float
    capacity: float
    base_regen: float


@dataclass
class Animal:
    id: str
    kind: str
    position: Position
    hp: float
    alive: bool = True
    action: str = 'IDLE'
    target_id: str | None = None
    path: list[Position] = field(default_factory=list)
    hungry_ticks: int = 0
    flee_until: int = 0
    threat_id: str | None = None
    attack_due: int = 0
    cooldown_until: int = 0


@dataclass
class Loot:
    id: str
    position: Position
    food: float
    water: float
    expires_tick: int


@dataclass
class Offer:
    """A binding barter proposal. Settlement is atomic on acceptance."""

    id: str
    proposer: str
    target: str
    give_resource: str
    give_amount: float
    want_resource: str
    want_amount: float
    expires_at: float
    status: str = "open"

    def as_dict(self) -> dict:
        return dict(offer_id=self.id, proposer_id=self.proposer, target_id=self.target,
                    give_resource=self.give_resource, give_amount=self.give_amount,
                    want_resource=self.want_resource, want_amount=self.want_amount,
                    expires_at=self.expires_at, status=self.status)


@dataclass
class World:
    run_id: str
    seed: int
    governance: Governance
    plants: dict[str, Node]
    waters: dict[str, Node]
    agents: dict[str, Agent]
    animals: dict[str, Animal]
    obstacles: tuple[Obstacle, ...]
    end_tick: int
    tick_id: int = 0
    finished: bool = False
    auto_agents: bool = True
    drought: bool = False
    loot: dict[str, Loot] = field(default_factory=dict)
    drought_windows: list[tuple[int, int, str]] = field(default_factory=list)
    ledger: dict[str, dict[str, float]] = field(default_factory=dict)
    message_ready: dict[str, int] = field(default_factory=dict)
    message_inboxes: dict[str, list[dict]] = field(default_factory=dict)
    # Structured, binding offers: a proposal that is settled atomically the moment
    # the counterpart accepts, so "I give you X for Y" is an enforced contract and
    # not just chatter. Keyed by offer id.
    offers: dict[str, "Offer"] = field(default_factory=dict)
    _offer_seq: int = 0
    _pending: list[dict] = field(default_factory=list, repr=False)
    _event_seq: int = 0
    _loot_seq: int = 0
    _active_drought: tuple[int, int, str] | None = None
    contention: Random = field(init=False, repr=False)
    battle: Random = field(init=False, repr=False)
    wildlife: Random = field(init=False, repr=False)

    def __post_init__(self):
        self.contention = Random(f'{self.seed}:contention')
        self.battle = Random(f'{self.seed}:battle')
        self.wildlife = Random(f'{self.seed}:wildlife')
        self.ledger = {r: dict(initial=_stock(self, r), regenerated=0., hunted=0.,
                               consumed=0., animal_consumed=0., expired=0.) for r in RESOURCES}

    @property
    def sim_time(self) -> float:
        return self.tick_id / TICKS

    def emit(self, kind: str, **data) -> dict:
        self._event_seq += 1
        event = dict(data, kind=kind, run_id=self.run_id, tick_id=self.tick_id,
                     sim_time=self.sim_time, event_id=f'{self.run_id}:{self._event_seq}')
        self._pending.append(event)
        return event

    def lock_governance_action(self, agent_id: str, until_tick: int) -> None:
        agent = self.agents[agent_id]
        if (not agent.alive or agent.governance_until > self.tick_id or
                (agent.action and agent.action.kind not in ('IDLE', 'REST'))):
            raise ValueError('agent_busy')
        agent.action = None
        agent.governance_until = until_tick


def create_world(run_id, seed=0, quota_mode='fixed', drought=True, *, end_tick=12000,
                 predator=False, personalities: tuple[str, ...] | None = None) -> World:
    if type(end_tick) is not int or end_tick <= 0:
        raise ValueError('end_tick must be a positive integer')
    rng = Random(f'{seed}:scene')
    origins = ((5, 5), (18, 5), (5, 18), (18, 18))
    roles = ('selfish', 'generous', 'fair', 'punisher')
    if personalities is None:
        personalities = roles * 3
    elif (not isinstance(personalities, (tuple, list)) or not 2 <= len(personalities) <= 36 or
          any(role not in roles for role in personalities)):
        raise ValueError('personalities must contain 2-36 recognized roles')
    plants = {f'p{i}': Node(f'p{i}', 'plant', pos, 20., 30., .3)
              for i, pos in enumerate(((4., 4.), (20., 4.), (4., 20.), (20., 20.)), 1)}
    waters = {f'w{i}': Node(f'w{i}', 'water', pos, 30., 40., .6)
              for i, pos in enumerate(((5., 12.), (19., 12.)), 1)}
    # 居民均匀分布在资源点周围（与本地演示一致）
    agents = {}
    resource_positions = [node.position for node in (*plants.values(), *waters.values())]
    for i, personality in enumerate(personalities):
        aid = f'a{i+1:02d}'
        rx, ry = resource_positions[i % len(resource_positions)]
        angle = i * 2.399963229728653
        radius = 1.6 + (i % 2) * 0.6
        x = max(.6, min(23.4, rx + cos(angle) * radius + rng.uniform(-.4, .4)))
        y = max(.6, min(23.4, ry + sin(angle) * radius + rng.uniform(-.4, .4)))
        agents[aid] = Agent(aid, (x, y), personality)
    animals = {f'h{i}': Animal(f'h{i}', 'herbivore', (x + 2, y + 1), 30.)
               for i, (x, y) in enumerate(origins, 1)}
    if predator:
        animals['c1'] = Animal('c1', 'predator', (12., 20.), 50.)
    world = World(run_id, seed, Governance(quota_mode), plants, waters, agents, animals, (), end_tick)
    if drought:
        world.drought_windows.append((3600, 6000, 'scheduled'))
    return world


def trigger_drought(world: World, duration_ticks: int = 2400) -> None:
    if world.finished or type(duration_ticks) is not int or duration_ticks <= 0:
        raise ValueError('invalid drought duration or finished world')
    start, end = world.tick_id, world.tick_id + duration_ticks
    if any(start < other_end and other_start < end
           for other_start, other_end, _ in world.drought_windows):
        raise ValueError('drought overlaps an existing event')
    world.drought_windows.append((start, end, 'manual'))
    world.drought_windows.sort()


def _drought_boundary(world: World) -> None:
    active = next((entry for entry in world.drought_windows
                   if entry[0] <= world.tick_id < entry[1]), None)
    if active != world._active_drought:
        for kind, entry in (('drought_ended', world._active_drought), ('drought_started', active)):
            if entry:
                start, end, source = entry
                world.emit(kind, start_tick=start, end_tick=end, source=source)
        world._active_drought = active
        world.drought = active is not None


def _distance(a: Position, b: Position) -> float:
    return hypot(a[0] - b[0], a[1] - b[1])


def _clear(world: World, a: Position, b: Position) -> bool:
    return not any(ob.intersects(a, b) for ob in world.obstacles)


def _near(world: World, a: Position, b: Position, radius: float) -> bool:
    return _distance(a, b) <= radius + EPS and _clear(world, a, b)


def _route(world: World, start: Position, target: Position) -> list[Position]:
    if not _clear(world, target, target):
        raise ValueError('blocked_target')
    if _clear(world, start, target):
        return [target]
    # Virtual start/goal nodes connect to nearby grid centers by visible edges.
    def nearby(point):
        x, y = map(int, point)
        for i in range(max(0, x-2), min(SIZE, x+3)):
            for j in range(max(0, y-2), min(SIZE, y+3)):
                cell = (i+.5, j+.5)
                if _clear(world, point, cell):
                    yield cell

    goals = set(nearby(target))
    costs, parent, frontier = {}, {}, []
    for cell in nearby(start):
        cost = _distance(start, cell)
        costs[cell], parent[cell] = cost, None
        heappush(frontier, (cost + _distance(cell, target), cost, cell))
    while frontier:
        _, cost, cell = heappop(frontier)
        if cost != costs[cell]:
            continue
        if cell in goals:
            path = [target, cell]
            while (cell := parent[cell]) is not None:
                path.append(cell)
            return path[::-1]
        x, y = cell
        for dx, dy in ((0, 1), (1, 0), (0, -1), (-1, 0)):
            node = (x + dx, y + dy)
            if (0 <= node[0] < SIZE and 0 <= node[1] < SIZE and
                    cost + 1 < costs.get(node, float('inf')) and _clear(world, cell, node)):
                costs[node], parent[node] = cost + 1, cell
                heappush(frontier, (cost + 1 + _distance(node, target), cost + 1, node))
    raise ValueError('no_path')


def _move(entity, path: list[Position], budget: float) -> float:
    traveled = 0.
    while path and budget > EPS:
        target = path[0]
        distance = _distance(entity.position, target)
        if distance <= budget + EPS:
            entity.position = target
            path.pop(0)
            traveled += distance
            budget -= distance
        else:
            x, y = entity.position
            entity.position = (x + (target[0] - x) * budget / distance,
                               y + (target[1] - y) * budget / distance)
            traveled += budget
            break
    return traveled


def _target(world, kind, target_id):
    pools = {'HARVEST': world.plants, 'FETCH_WATER': world.waters, 'GIVE': world.agents,
             'ATTACK': world.agents, 'ROB': world.agents, 'HUNT': world.animals, 'PICKUP': world.loot}
    return pools[kind].get(target_id)


def _target_error(world, agent, kind, obj):
    if obj is None or obj is agent:
        return 'invalid_target'
    if not getattr(obj, 'alive', True):
        return 'target_dead'
    if not _near(world, agent.position, obj.position, SPEC[kind][2]):
        return 'out_of_reach'
    return None


def _number(value, minimum, maximum):
    if (type(value) not in (int, float) or not minimum <= value <= maximum or not isfinite(value)):
        raise ValueError('invalid_amount_or_coordinate')
    return float(value)


def submit_action(world, agent_id, payload):
    """Queue a validated single-agent action at the current safe boundary."""
    _submit(world, agent_id, payload, manual=True)


def _submit(world, agent_id, payload, *, manual):
    if world.finished:
        raise ValueError('world_finished')
    agent = world.agents.get(agent_id) if isinstance(agent_id, str) else None
    if agent is None or not agent.alive:
        raise ValueError('unknown_or_dead_agent')
    if not isinstance(payload, dict):
        raise ValueError('invalid_action_payload')
    kind = payload.get('type', payload.get('action'))
    if not isinstance(kind, str):
        raise ValueError('unknown_action')
    kind = kind.upper()
    keys = {'type', 'action'}
    if kind == 'MOVE':
        keys.update(('target', 'position'))
        if 'target' in payload and 'position' in payload:
            raise ValueError('ambiguous_position')
    if kind in SPEC:
        keys.update(('target_id', 'target'))
        if 'target_id' in payload and 'target' in payload:
            raise ValueError('ambiguous_target')
    if kind in ('HARVEST', 'FETCH_WATER'):
        keys.update(('amount', 'violate_quota'))
    if kind in ('GIVE', 'ROB', 'PICKUP'):
        keys.update(('amount', 'resource'))
    if set(payload) - keys or ('type' in payload and 'action' in payload):
        raise ValueError('unexpected_action_field')
    if kind == 'CANCEL':
        if agent.action is None:
            raise ValueError('no_action')
        _interrupt(world, agent, 'cancelled')
        return
    if (agent.governance_until > world.tick_id or world.tick_id < agent.retry_at or
            world.tick_id < agent.cooldown.get(kind, 0)):
        raise ValueError('busy_or_cooldown')
    # Direct inputs may override the default movement, but never replace an
    # unfinished physical action. Use CANCEL when deliberately interrupting it.
    if (agent.action and agent.action.kind not in SUSTAINED and
            not (manual and not agent.action.manual and agent.action.kind == 'MOVE')):
        raise ValueError('agent_busy')
    action = Action(kind, world.tick_id, manual=manual)
    if kind == 'MOVE':
        if agent.stamina < DT - EPS:
            raise ValueError('insufficient_stamina')
        target = payload.get('target', payload.get('position'))
        if not isinstance(target, (list, tuple)) or len(target) != 2:
            raise ValueError('invalid_position')
        action.target = tuple(_number(v, 0, SIZE) for v in target)
        action.path = _route(world, agent.position, action.target)
    elif kind in SPEC:
        duration, cost, _, cooldown = SPEC[kind]
        target_id = payload.get('target_id', payload.get('target'))
        if not isinstance(target_id, str):
            raise ValueError('invalid_target')
        obj = _target(world, kind, target_id)
        error = _target_error(world, agent, kind, obj)
        if error:
            raise ValueError(error)
        if agent.stamina < cost:
            raise ValueError('insufficient_stamina')
        if kind in ('HARVEST', 'FETCH_WATER'):
            action.resource = 'food' if kind == 'HARVEST' else 'water'
            cap = 3 if kind == 'HARVEST' else 4
            action.amount = _number(payload.get('amount', cap), EPS, cap)
            action.violate = payload.get('violate_quota', False)
            if type(action.violate) is not bool:
                raise ValueError('invalid_violate_quota')
            if getattr(agent, action.resource) >= 20 - EPS:
                raise ValueError('inventory_full')
        if kind in ('GIVE', 'ROB', 'PICKUP'):
            action.resource = payload.get('resource', 'food' if kind == 'PICKUP' else None)
            if action.resource not in RESOURCES:
                raise ValueError('invalid_resource')
            cap = 4 if kind == 'PICKUP' else 3
            action.amount = _number(payload.get('amount', cap), EPS, cap)
            holder = obj if kind == 'GIVE' else agent
            if (getattr(holder, action.resource) >= 20 - EPS and
                    (kind != 'PICKUP' or holder.food + holder.water >= 40 - EPS)):
                raise ValueError('inventory_full')
            if kind == 'GIVE' and getattr(agent, action.resource) <= EPS:
                raise ValueError('insufficient_resource')
        action.target_id, action.end = target_id, world.tick_id + duration
        agent.stamina -= cost
        if cooldown:
            agent.cooldown[kind] = world.tick_id + cooldown
    elif kind not in SUSTAINED:
        raise ValueError('unknown_action')
    elif kind == 'DEFEND' and agent.stamina < 2 * DT:
        raise ValueError('insufficient_stamina')
    agent.action = action
    world.emit('action_started', agent_id=agent.id, action=kind, target_id=action.target_id)


def _action_event(world, agent, action, reason=None):
    world.emit('action_failed' if reason else 'action_completed', agent_id=agent.id,
               action=action.kind, target_id=action.target_id, reason=reason)


def _interrupt(world, agent, reason):
    if agent.action:
        _action_event(world, agent, agent.action, reason)
        agent.action = None
        agent.retry_at = world.tick_id + 10


def _defends(agent):
    return isinstance(agent, Agent) and agent.action is not None and agent.action.kind == 'DEFEND'


def _stock(world, resource):
    nodes = world.plants if resource == 'food' else world.waters
    return (sum(node.amount for node in nodes.values()) +
            sum(getattr(agent, resource) for agent in world.agents.values()) +
            sum(getattr(loot, resource) for loot in world.loot.values()))


def _deposit(world, position, food, water):
    if food <= EPS and water <= EPS:
        # Even sub-display residual amounts remain accounted for.
        world.ledger['food']['expired'] += food
        world.ledger['water']['expired'] += water
        return
    world._loot_seq += 1
    item = Loot(f'l{world._loot_seq}', position, food, water, world.tick_id + 2400)
    world.loot[item.id] = item
    world.emit('loot_created', loot_id=item.id, position=list(position), food=food, water=water)


def _regen_rate(world, node):
    if node.kind == 'water':
        return .2 if world.drought else node.base_regen
    if node.amount < .2 * node.capacity:
        return 0. if world.drought else .05
    return .1 if world.drought else node.base_regen


def _move_agents(world):
    for a in world.agents.values():
        if not a.alive or not a.action:
            continue
        action = a.action
        if action.kind == 'MOVE':
            cost = _move(a, action.path, 2 * min(DT, a.stamina)) / 2
            a.stamina = max(0., a.stamina - cost)
            if not action.path:
                a.action = None
                _action_event(world, a, action)
            elif a.stamina < EPS:
                _interrupt(world, a, 'insufficient_stamina')
        elif action.kind == 'DEFEND' and a.stamina < 2 * DT - EPS:
            _interrupt(world, a, 'insufficient_stamina')
        elif action.kind == 'DEFEND':
            a.stamina = max(0., a.stamina - DT * 2)


def _transfer(world, source, destination, resource, limit, action, actor_id):
    value = min(limit, getattr(source, resource), 20. - getattr(destination, resource))
    if value <= 0:
        return 0.
    setattr(source, resource, getattr(source, resource) - value)
    setattr(destination, resource, getattr(destination, resource) + value)
    event = world.emit('resource_transferred', agent_id=actor_id, source_id=source.id,
                       target_id=destination.id, action=action, resource=resource, amount=value)
    if action in ('GIVE', 'ROB'):
        _social(world, source if action == 'ROB' else destination, actor_id, event,
                -20 if action == 'ROB' else 5, -5 if action == 'ROB' else 2)
    return value


def _social(world, recipient, actor_id, event, recipient_delta, witness_delta):
    actor = world.agents.get(actor_id)
    if actor is None:
        return
    for other in world.agents.values():
        if not other.alive or other is actor:
            continue
        if other is recipient:
            delta = recipient_delta
        elif (_near(world, other.position, recipient.position, 6) and
              _near(world, other.position, actor.position, 6)):
            delta = witness_delta
        else:
            continue
        other.trust[actor_id] = min(100, max(-100, other.trust.get(actor_id, 0) + delta))
        # Witnesses see the event, not the participants' private inventories.
        allowed = ('event_id', 'kind', 'sim_time', 'agent_id', 'source_id', 'target_id', 'action')
        memory = {k: event[k] for k in allowed if k in event}
        if other is recipient and 'amount' in event:
            memory['amount'] = event['amount']
        other.memory = (other.memory + [memory])[-20:]


def _settle_actions(world):
    transfers, strikes = [], []
    damage = defaultdict(list)
    for a in world.agents.values():
        act = a.action
        if not a.alive or act is None or act.end != world.tick_id:
            continue
        obj = _target(world, act.kind, act.target_id)
        error = _target_error(world, a, act.kind, obj)
        if error:
            a.action = None
            _action_event(world, a, act, error)
            continue
        row = (a, act, obj)
        (strikes if act.kind in ('ATTACK', 'HUNT') else transfers).append(row)
    # Simultaneous resource conflicts share a dedicated seeded RNG. The list is
    # canonically ordered before shuffling, independent of dictionary insertion.
    if len(transfers) > 1:
        transfers.sort(key=lambda row: row[0].id)
        world.contention.shuffle(transfers)
    for a, act, obj in transfers:
        reason = None
        if act.kind in ('HARVEST', 'FETCH_WATER'):
            r = act.resource
            requested = max(0., min(act.amount, obj.amount, 20. - getattr(a, r)))
            actual = world.governance.harvest_limit(world, a.id, r, requested, act.violate)
            actual = max(0., min(requested, actual))
            setattr(a, r, getattr(a, r) + actual)
            obj.amount -= actual
            world.governance.record_harvest(world, a.id, r, actual, act.violate)
            world.emit('resource_harvested', agent_id=a.id, target_id=obj.id, resource=r,
                       requested=act.amount, amount=actual, violate_quota=act.violate)
            if actual <= EPS:
                reason = ('resource_empty' if obj.amount <= EPS else
                          'inventory_full' if getattr(a, r) >= 20. - EPS else 'quota_exhausted')
        elif act.kind == 'GIVE':
            if not _transfer(world, a, obj, act.resource, act.amount, 'GIVE', a.id):
                reason = 'no_transfer'
        elif act.kind == 'PICKUP':
            other = 'water' if act.resource == 'food' else 'food'
            first = _transfer(world, obj, a, act.resource, act.amount, 'PICKUP', a.id)
            second = _transfer(world, obj, a, other, act.amount - first, 'PICKUP', a.id)
            if not first + second:
                reason = 'no_transfer'
        else:  # ROB: inventory transfer precedes simultaneous battle damage.
            if world.battle.random() < (.3 if _defends(obj) else .6):
                if _transfer(world, obj, a, act.resource, act.amount, 'ROB', a.id):
                    damage[obj.id].append((a.id, 5., 'robbery'))
                else:
                    reason = 'no_transfer'
            else:
                reason = 'robbery_failed'
        a.action = None
        _action_event(world, a, act, reason)
    for a, act, obj in strikes:
        a.action = None
        damage[obj.id].append((a.id, 10. if _defends(obj) else 20.,
                               'hunting' if act.kind == 'HUNT' else 'attack'))
        _action_event(world, a, act)
    for a in world.animals.values():
        if not a.alive or a.kind != 'predator' or a.attack_due != world.tick_id:
            continue
        target = world.animals.get(a.target_id) or world.agents.get(a.target_id)
        a.attack_due = 0
        if target and target.alive and _near(world, a.position, target.position, 1.2):
            damage[target.id].append((a.id, 7.5 if _defends(target) else 15., 'predation'))
    _settle_damage(world, damage)
    for lid, item in list(world.loot.items()):
        if item.food <= 0. and item.water <= 0.:
            del world.loot[lid]
    if world.offers:
        from .messages import expire_offers
        expire_offers(world)


def _settle_damage(world, damage):
    detached = []
    for target_id in sorted(damage):
        target = world.agents.get(target_id) or world.animals[target_id]
        rows = damage[target_id]
        total = sum(amount for _, amount, _ in rows)
        source, _, reason = min(rows, key=lambda row: (-row[1], row[0]))
        target.hp = max(0., target.hp - total)
        event = world.emit('damage', target_id=target_id, source_id=source, amount=total,
                           reason=reason, contributions=[dict(source_id=s, amount=n, reason=r) for s, n, r in rows])
        if isinstance(target, Agent):
            target.last_damage = world.tick_id
            for attacker, amount, cause in rows:
                if cause not in ('attack', 'robbery'):
                    continue
                evidence = event if len(rows) == 1 else world.emit(
                    'damage_contribution', source_id=attacker, target_id=target_id,
                    amount=amount, reason=cause, damage_event_id=event['event_id'])
                if cause == 'attack':
                    _social(world, target, attacker, evidence, -30, -10)
                world.governance.record_hostility(world, attacker, target.id, evidence['event_id'],
                                                  'attack' if cause == 'attack' else 'rob')
            if target.action and target.action.kind in INTERRUPTED:
                _interrupt(world, target, 'interrupted_by_damage')
        elif target.kind == 'herbivore' and source in world.agents:
            target.flee_until = world.tick_id + 100
            target.threat_id = source
            target.path.clear()
        if target.hp <= EPS:
            detached.append((target, source, reason))
    for target, source, reason in detached:
        _death(world, target, reason, source, damage[target.id])


def _death(world, target, reason, source=None, contributions=()):
    target.alive = False
    target.hp = 0.
    world.emit('death', entity_id=target.id, agent_id=target.id if isinstance(target, Agent) else None,
               source_id=source, reason=reason,
               contributions=[dict(source_id=s, amount=n, reason=r) for s, n, r in contributions])
    if isinstance(target, Agent):
        _interrupt(world, target, 'actor_dead')
        _deposit(world, target.position, target.food, target.water)
        target.food = target.water = 0.
        world.governance.member_removed(target.id, world)
    else:
        target.action = 'DEAD'
        target.path.clear()
        if reason == 'hunting':
            food = 6. if target.kind == 'herbivore' else 8.
            world.ledger['food']['hunted'] += food
            _deposit(world, target.position, food, 0.)
        elif reason == 'predation' and source in world.animals:
            world.animals[source].hungry_ticks = 0


def _survival(world):
    for a in world.agents.values():
        if not a.alive:
            continue
        health_loss, short = 0., set()
        for resource in RESOURCES:
            needed = DT * CONSUMPTION[resource]
            consumed = min(getattr(a, resource), needed)
            setattr(a, resource, max(0., getattr(a, resource) - consumed))
            world.ledger[resource]['consumed'] += consumed
            shortfall = needed - consumed
            if shortfall > EPS:
                health_loss += shortfall / CONSUMPTION[resource] * SUFFER[resource]
                short.add(resource)
        for r in sorted(short ^ a.short):
            world.emit('shortfall', agent_id=a.id, resource=r, active=r in short)
        a.short = short
        if short:
            a.hp -= health_loss
            a.last_damage = world.tick_id
            # A survivor must still be able to fetch a missing resource;
            # environmental attrition is not modeled as an impact interrupt.
        if a.hp <= EPS:
            reason = 'shortage_' + ('both' if len(short) == 2 else next(iter(short), 'unknown'))
            _death(world, a, reason)
            continue
        resting = a.action and a.action.kind == 'REST'
        if a.governance_until <= world.tick_id and (resting or not a.action or a.action.kind == 'IDLE'):
            a.stamina = min(100., a.stamina + DT * (5 if resting else 1))
        if resting and a.food > 0 and a.water > 0 and world.tick_id - a.last_damage >= 100:
            a.hp = min(100., a.hp + DT * .5)
        if world.tick_id % 1200 == 0:
            for aid, score in a.trust.items():
                a.trust[aid] = max(0, score-1) if score > 0 else min(0, score+1)


def _replan(world, animal, target):
    try:
        animal.path = _route(world, animal.position, target)
    except ValueError:
        animal.path.clear()


def _wildlife(world):
    for a in world.animals.values():
        if not a.alive:
            continue
        a.hungry_ticks += 1
        if a.kind == 'herbivore':
            if world.tick_id < a.flee_until:
                threat = world.agents[a.threat_id]
                if world.tick_id % 10 == 1 or not a.path:
                    x, y = a.position
                    tx, ty = threat.position
                    length = max(_distance(a.position, threat.position), EPS)
                    goal = (max(0., min(SIZE, x + (x-tx) * 3/length)),
                            max(0., min(SIZE, y + (y-ty) * 3/length)))
                    _replan(world, a, goal)
                a.action = 'FLEE'
            else:
                plants = [n for n in world.plants.values() if n.amount > EPS and
                          _near(world, a.position, n.position, 4.)]
                node = min(plants, key=lambda n: (_distance(a.position, n.position), n.id), default=None)
                if node and _distance(a.position, node.position) <= 1.5:
                    a.path.clear()
                    a.action = 'GRAZE'
                    drawn = min(node.amount, .05 * DT)
                    node.amount -= drawn
                    world.ledger['food']['animal_consumed'] += drawn
                    a.hungry_ticks = 0
                elif node:
                    if a.target_id != node.id or not a.path:
                        _replan(world, a, node.position)
                    a.target_id, a.action = node.id, 'MOVE'
                elif not a.path or a.action != 'WANDER':
                    x, y = a.position
                    _replan(world, a, (max(0., min(SIZE, x + world.wildlife.uniform(-4, 4))),
                                       max(0., min(SIZE, y + world.wildlife.uniform(-4, 4)))))
                    a.target_id, a.action = None, 'WANDER'
            _move(a, a.path, DT * 1.5)
            if a.hungry_ticks >= 2400:
                _death(world, a, 'animal_starvation')
        else:
            if not a.attack_due:
                prey = [p for p in (*world.animals.values(), *world.agents.values())
                        if p is not a and p.alive and getattr(p, 'kind', None) != 'predator'
                        and _near(world, a.position, p.position, 6.)]
                target = min(prey, key=lambda p: (isinstance(p, Agent), _distance(a.position, p.position), p.id), default=None)
                if target and _distance(a.position, target.position) <= 1.2:
                    a.path.clear()
                    if world.tick_id >= a.cooldown_until:
                        a.action, a.target_id = 'ATTACK', target.id
                        a.attack_due = world.tick_id + 12
                        a.cooldown_until = world.tick_id + 40
                    else:
                        a.action = 'IDLE'
                elif target:
                    if not a.path or world.tick_id % 10 == 0 or a.target_id != target.id:
                        _replan(world, a, target.position)
                    a.action, a.target_id = 'MOVE', target.id
                elif not a.path or a.action != 'WANDER':
                    x, y = a.position
                    _replan(world, a, (max(0., min(SIZE, x + world.wildlife.uniform(-5, 5))),
                                       max(0., min(SIZE, y + world.wildlife.uniform(-5, 5)))))
                    a.action, a.target_id = 'WANDER', None
                _move(a, a.path, DT * 2.2)
            if a.hungry_ticks >= 3600:
                _death(world, a, 'animal_starvation')


def _fallback(world):
    """Small deterministic foraging baseline, not an agent research policy."""
    for a in world.agents.values():
        if not a.alive or a.governance_until > world.tick_id:
            continue
        if world.governance.awaiting(world, a.id):
            continue  # hold position for an open formation handshake
        if a.action and (a.action.manual or a.action.kind not in ('REST', 'IDLE')):
            continue
        choices = []
        if a.stamina < 12 or (a.action and a.action.kind == 'REST' and a.stamina < 45):
            if a.action is None or a.action.kind != 'REST':
                choices.append({'type': 'REST'})
            else:
                continue
        else:
            resources = sorted(RESOURCES, key=lambda r: getattr(a, r) / CONSUMPTION[r])
            desired = 95. if a.personality == 'selfish' else 70.
            for r in resources:
                if getattr(a, r) / CONSUMPTION[r] >= desired:
                    continue
                nodes = world.waters if r == 'water' else world.plants
                # Static locations are the baseline's map prior. Node amounts are
                # remembered only when visible and used for at most 30 seconds.
                for n in nodes.values():
                    if _near(world, a.position, n.position, 6.):
                        a.seen_stock[n.id] = (world.tick_id, n.amount)

                def node_rank(node):
                    seen_at, stock = a.seen_stock.get(node.id, (-601, 0.))
                    depleted = world.tick_id - seen_at <= 600 and stock < .5
                    return depleted, _distance(a.position, node.position), node.id

                reachable = sorted(nodes.values(), key=node_rank)
                if reachable and all(node_rank(n)[0] for n in reachable):
                    continue
                action = 'FETCH_WATER' if r == 'water' else 'HARVEST'
                for n in reachable:
                    if _near(world, a.position, n.position, 1.5):
                        if n.amount > .1 and (getattr(a, r) < .5 or
                                world.governance.harvest_limit(world, a.id, r, 1., False) > EPS):
                            choices.append({'type': action, 'target_id': n.id,
                                            'violate_quota': a.personality == 'selfish' and getattr(a, r) < .5})
                    else:
                        choices.append({'type': 'MOVE', 'target': n.position})
                if choices:
                    break
            if not choices and (a.stamina < 90. or a.hp < 100.):
                if a.action is None or a.action.kind != 'REST':
                    choices.append({'type': 'REST'})
            elif not choices and a.action and a.action.kind == 'REST':
                a.action = None
        for payload in choices:
            try:
                _submit(world, a.id, payload, manual=False)
                break
            except ValueError:
                continue


def take_events(world) -> tuple[dict, ...]:
    events, world._pending = tuple(world._pending), []
    return events


def step(world) -> tuple[dict, ...]:
    if world.finished:
        return take_events(world)
    _drought_boundary(world)
    if world.auto_agents and world.tick_id % 10 == 0:
        _fallback(world)
    world.tick_id += 1
    _move_agents(world)
    _settle_actions(world)
    _wildlife(world)
    _survival(world)
    for node in (*world.plants.values(), *world.waters.values()):
        amount = min(node.capacity - node.amount, DT * _regen_rate(world, node))
        node.amount += amount
        world.ledger['food' if node.kind == 'plant' else 'water']['regenerated'] += amount
    for lid, loot in list(world.loot.items()):
        if loot.expires_tick <= world.tick_id:
            for resource in RESOURCES:
                world.ledger[resource]['expired'] += getattr(loot, resource)
            del world.loot[lid]
            world.emit('loot_expired', loot_id=lid, food=loot.food, water=loot.water)
    _drought_boundary(world)
    world.governance.advance(world)
    if world.tick_id >= world.end_tick or not any(a.alive for a in world.agents.values()):
        world.finished = True
        world.emit('world_finished', reason='duration' if world.tick_id >= world.end_tick else 'all_dead')
    return take_events(world)


def _node_view(world, node):
    return dict(id=node.id, kind=node.kind, position=list(node.position), amount=node.amount,
                capacity=node.capacity, regen_rate=_regen_rate(world, node))


def _agent_view(world, a):
    action = a.action
    progress = ((world.tick_id - action.start) / (action.end - action.start)
                if action and action.end else None)
    state = ('DEAD' if not a.alive else 'GOVERNANCE' if a.governance_until > world.tick_id
             else action.kind if action else 'IDLE')
    return dict(id=a.id, position=list(a.position), personality=a.personality, alive=a.alive,
                hp=a.hp, stamina=a.stamina, food=a.food, water=a.water,
                alliance_id=world.governance.membership(a.id),
                action=state, target_id=action.target_id if action else None,
                action_progress=progress)


def _animal_view(a):
    return dict(id=a.id, kind=a.kind, position=list(a.position), alive=a.alive, hp=a.hp,
                action=a.action, target_id=a.target_id)


def _loot_view(item):
    return dict(id=item.id, position=list(item.position), food=item.food, water=item.water,
                expires_at=item.expires_tick / TICKS)


def snapshot(world) -> dict:
    ledger = {}
    for resource, sums in world.ledger.items():
        current = _stock(world, resource)
        total = sums['initial'] + sums['regenerated'] + sums['hunted']
        accounted = current + sums['consumed'] + sums['animal_consumed'] + sums['expired']
        ledger[resource] = dict(sums, current=current, balance_error=total - accounted)
    gov = world.governance.snapshot()
    return dict(schema_version='1.0', run_id=world.run_id, seed=world.seed, tick_id=world.tick_id,
                sim_time=world.sim_time, finished=world.finished, end_tick=world.end_tick,
                width=SIZE, height=SIZE, drought=world.drought,
                agents=[_agent_view(world, a) for a in world.agents.values()],
                resources=[_node_view(world, n) for n in (*world.plants.values(), *world.waters.values())],
                animals=[_animal_view(a) for a in world.animals.values() if a.alive],
                loot=[_loot_view(item) for item in world.loot.values()],
                obstacles=[dict(x=o.x, y=o.y, width=o.width, height=o.height) for o in world.obstacles],
                ledger=ledger, governance=dict(mode=world.governance.mode, alliances=gov), alliances=gov)


def observation(world, agent_id) -> dict:
    agent = world.agents.get(agent_id) if isinstance(agent_id, str) else None
    if agent is None or not agent.alive:
        raise ValueError('unknown_or_dead_agent')
    visible = lambda position: _near(world, agent.position, position, 6.)
    n = lambda a: ('healthy' if a.hp > 70 else 'hurt' if a.hp > 30 else 'critical')
    # An agent gets its own exact values and recent memories, and only public
    # fields plus coarse health on nearby living neighbors.
    return dict(run_id=world.run_id, tick_id=world.tick_id, sim_time=world.sim_time,
                self=dict(_agent_view(world, agent), memory=[dict(item) for item in agent.memory],
                          trust=dict(agent.trust)),
                governance=world.governance.observation(world, agent_id),
                 messages=[dict(item) for item in world.message_inboxes.get(agent_id, ())],
                agents=[dict(id=a.id, position=list(a.position), health_band=n(a),
                             alliance_id=world.governance.membership(a.id))
                        for a in world.agents.values() if a is not agent and a.alive and visible(a.position)],
                resources=[_node_view(world, node) for node in (*world.plants.values(), *world.waters.values())
                           if visible(node.position)],
                animals=[dict(id=a.id, kind=a.kind, position=list(a.position), health_band=n(a))
                         for a in world.animals.values() if a.alive and visible(a.position)],
                loot=[_loot_view(item) for item in world.loot.values() if visible(item.position)])
