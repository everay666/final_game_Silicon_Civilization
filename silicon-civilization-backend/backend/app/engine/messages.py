"""A local/ally message channel, plus binding barter offers.

Plain text is data, never an executable command. An OFFER is deliberately
different: it is a *structured contract* the engine settles atomically the
moment the addressee accepts, so the simulation can study trust, reciprocity and
fairness instead of measuring chatter. Nothing here lets a resident declare an
outcome; only the engine moves resources.
"""

from math import isfinite

from .simulation import EPS, RESOURCES, Offer, _near, _transfer

OFFER_TTL = 60.0        # two council periods: enough for a reply round
OFFER_CAP = 2.0         # per side, per contract
MAX_OFFERS = 240        # bounded memory, like every other engine collection


def send_message(world, sender_id, payload):
    if payload.get("kind") in ("offer", "accept", "reject"):
        return _deal(world, sender_id, payload)
    if set(payload) - {"text", "scope", "target_id"}:
        raise ValueError("unexpected message fields")
    sender = world.agents.get(sender_id)
    if sender is None or not sender.alive:
        raise ValueError("messages require a living sender")
    text, scope, target = payload.get("text"), payload.get("scope"), payload.get("target_id")
    if not isinstance(text, str) or not text.strip() or len(text) > 100:
        raise ValueError("message text must have 1–100 characters")
    if scope not in ("local", "alliance") or (target is not None and not isinstance(target, str)):
        raise ValueError("invalid message scope or target")
    if world.tick_id < world.message_ready.get(sender_id, 0):
        raise ValueError("only one message per 5 simulated seconds")
    alliance = world.governance.membership(sender_id)
    if scope == "alliance" and alliance is None:
        raise ValueError("sender is not in an alliance")
    recipients = [a.id for a in world.agents.values() if a.alive and a.id != sender_id
                  and (target is None or a.id == target)
                  and ((scope == "local" and _near(world, a.position, sender.position, 6))
                       or (scope == "alliance" and world.governance.membership(a.id) == alliance))]
    if not recipients:
        raise ValueError("no reachable recipients")
    world.message_ready[sender_id] = world.tick_id + 100
    event = world.emit("message_sent", agent_id=sender_id, scope=scope, recipient_ids=recipients)
    for aid in recipients:
        inbox = world.message_inboxes.setdefault(aid, [])
        inbox.append(dict(event_id=event["event_id"], sender_id=sender_id,
                          scope=scope, text=text, sim_time=world.sim_time))
        del inbox[:-20]
    return {"message_id": event["event_id"], "recipients": recipients}


def _amount(value):
    if type(value) not in (int, float) or not isfinite(value):
        raise ValueError("invalid offer amount")
    if not EPS < value <= OFFER_CAP:
        raise ValueError("offer amount must be within (0, %.1f]" % OFFER_CAP)
    return float(value)


def _deal(world, sender_id, payload):
    sender = world.agents.get(sender_id)
    if sender is None or not sender.alive:
        raise ValueError("messages require a living sender")
    kind = payload["kind"]
    if kind == "offer":
        return _open_offer(world, sender, payload)
    expected = {"kind", "offer_id"}
    if set(payload) != expected:
        raise ValueError("unexpected %s fields" % kind)
    offer = world.offers.get(payload["offer_id"])
    if offer is None or offer.status != "open" or world.sim_time >= offer.expires_at:
        raise ValueError("offer is missing, already closed or expired")
    if offer.target != sender_id:
        raise ValueError("only the addressee may answer an offer")
    if kind == "reject":
        offer.status = "rejected"
        world.emit("offer_rejected", offer_id=offer.id, proposer_id=offer.proposer,
                   target_id=offer.target)
        return {"offer_id": offer.id, "settled": False, "status": "rejected"}
    proposer = world.agents.get(offer.proposer)
    if proposer is None or not proposer.alive:
        offer.status = "failed"
        world.emit("offer_failed", offer_id=offer.id, reason="proposer_gone")
        raise ValueError("the proposer is no longer alive")
    if getattr(proposer, offer.give_resource) + EPS < offer.give_amount:
        offer.status = "failed"
        world.emit("offer_failed", offer_id=offer.id, reason="proposer_short")
        raise ValueError("the proposer can no longer honour the offer")
    if getattr(sender, offer.want_resource) + EPS < offer.want_amount:
        offer.status = "failed"
        world.emit("offer_failed", offer_id=offer.id, reason="addressee_short")
        raise ValueError("you cannot honour the requested side of this offer")
    _transfer(world, proposer, sender, offer.give_resource, offer.give_amount, "OFFER", proposer.id)
    _transfer(world, sender, proposer, offer.want_resource, offer.want_amount, "OFFER", sender.id)
    offer.status = "settled"
    world.emit("offer_settled", offer_id=offer.id, proposer_id=offer.proposer,
               target_id=offer.target, give_resource=offer.give_resource,
               give_amount=offer.give_amount, want_resource=offer.want_resource,
               want_amount=offer.want_amount)
    return {"offer_id": offer.id, "settled": True, "status": "settled"}


def _open_offer(world, sender, payload):
    expected = {"kind", "target_id", "give_resource", "give_amount",
                "want_resource", "want_amount"}
    if set(payload) != expected:
        raise ValueError("unexpected offer fields")
    target = payload["target_id"]
    other = world.agents.get(target) if isinstance(target, str) else None
    if other is None or not other.alive or target == sender.id:
        raise ValueError("invalid offer target")
    if not _near(world, other.position, sender.position, 6):
        raise ValueError("offer target is out of speaking range")
    if world.tick_id < world.message_ready.get(sender.id, 0):
        raise ValueError("only one message per 5 simulated seconds")
    for resource, size in ((payload["give_resource"], payload["give_amount"]),
                           (payload["want_resource"], payload["want_amount"])):
        if resource not in RESOURCES:
            raise ValueError("invalid offer resource")
        _amount(size)
    if len(world.offers) >= MAX_OFFERS:
        for stale in [key for key, item in world.offers.items() if item.status != "open"][:64]:
            world.offers.pop(stale, None)
        if len(world.offers) >= MAX_OFFERS:
            raise ValueError("too many open offers")
    world._offer_seq += 1
    item = Offer("offer-%d" % world._offer_seq, sender.id, target,
                 payload["give_resource"], float(payload["give_amount"]),
                 payload["want_resource"], float(payload["want_amount"]),
                 world.sim_time + OFFER_TTL)
    world.offers[item.id] = item
    world.message_ready[sender.id] = world.tick_id + 100
    event = world.emit("offer_created", agent_id=sender.id, **item.as_dict())
    inbox = world.message_inboxes.setdefault(target, [])
    inbox.append(dict(event_id=event["event_id"], sender_id=sender.id, scope="local",
                      text="OFFER:%s>%s" % (item.give_resource, item.want_resource),
                      sim_time=world.sim_time, offer=item.as_dict()))
    del inbox[:-20]
    return {"offer_id": item.id, "expires_at": item.expires_at, "status": "open"}


def expire_offers(world):
    """Close offers whose window elapsed. Called from the fixed-step boundary."""
    for key, item in tuple(world.offers.items()):
        if item.status == "open" and world.sim_time >= item.expires_at:
            item.status = "expired"
            world.emit("offer_expired", offer_id=item.id, proposer_id=item.proposer,
                       target_id=item.target)
