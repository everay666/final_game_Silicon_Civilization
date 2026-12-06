"""A local/ally message channel. Text is data, never an executable command."""

from .simulation import _near


def send_message(world, sender_id, payload):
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
