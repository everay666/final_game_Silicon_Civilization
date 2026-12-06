"""Small deterministic integration policy, not the team's research policy or an LLM."""

from math import dist

from .simulation import observation


def form_local_alliances(world):
    """Use only currently observable neighbors to demonstrate ordinary alliance formation.

    A legal local handshake is sent by its respective actors at one safe boundary;
    actual membership changes only after the authoritative join action completes.
    There is deliberately no simulated negotiation or fabricated text here.
    """
    gov = world.governance
    reserved = set()
    for agent in world.agents.values():
        if not agent.alive or gov.membership(agent.id) or agent.id in reserved:
            continue
        seen = observation(world, agent.id)
        if seen["governance"]["applications"] or seen["governance"]["cooldown_until"] > world.sim_time:
            continue
        position = seen["self"]["position"]
        for peer in seen["agents"]:
            peer_id = peer["id"]
            if peer["alliance_id"] or peer_id in reserved or dist(position, peer["position"]) > 3:
                continue
            peer_seen = observation(world, peer_id)["governance"]
            if peer_seen["applications"] or peer_seen["cooldown_until"] > world.sim_time:
                continue
            try:
                application = gov.submit(world, agent.id, {"action": "apply", "target_id": peer_id})
                payload = {"application_id": application["application_id"]}
                gov.submit(world, peer_id, dict(payload, action="accept"))
                gov.submit(world, agent.id, dict(payload, action="join"))
            except ValueError:
                continue
            reserved.update((agent.id, peer_id))
            break
