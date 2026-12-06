"""Cross-system governance acceptance fixture: no artificial event injection."""


def form_alliance(world):
    gov = world.governance
    application = gov.submit(world, "a01", {"action": "apply", "target_id": "a02"})
    request = {"application_id": application["application_id"]}
    gov.submit(world, "a02", dict(request, action="accept"))
    gov.submit(world, "a01", dict(request, action="join"))


def exercise_governance(create_world, step):
    from .engine.simulation import submit_action

    world = create_world("governance-check", 19, "negotiated", False)
    world.auto_agents = False
    for member in ("a01", "a02"):
        world.agents[member].position = world.waters["w1"].position
    form_alliance(world)
    for _ in range(10):
        step(world)
    gov = world.governance
    member_id = gov.membership("a01")
    if member_id is None or member_id != gov.membership("a02"):
        raise AssertionError("联盟成立没有完成")
    proposal = gov.submit(world, "a01", {"action": "propose", "kind": "quota",
                                         "resource": "water", "quota": 2})["proposal_id"]
    meeting = round(gov.snapshot()[0]["next_meeting_at"] * 20)
    while world.tick_id < meeting:
        step(world)
    active = gov.snapshot()[0]["proposal"]
    if not active or active["id"] != proposal:
        raise AssertionError("未在模拟时间打开对应的表决")
    for member in ("a01", "a02"):
        gov.submit(world, member, {"action": "vote", "proposal_id": proposal, "vote": "yes"})
    deadline = round(active["deadline"] * 20)
    events = []
    while world.tick_id <= deadline:
        events.extend(step(world))
    if gov.snapshot()[0]["quotas"]["water"] != 2 or not any(e["kind"] == "alliance_quota_changed" for e in events):
        raise AssertionError("通过的配额未按时生效")

    action = {"type": "FETCH_WATER", "target_id": "w1", "amount": 4}
    submit_action(world, "a01", action)
    events = [e for _ in range(30) for e in step(world)]
    if not any(e["kind"] == "resource_harvested" and abs(e["amount"] - 2) < 1e-8 for e in events):
        raise AssertionError("配额未真正限制取水")
    submit_action(world, "a01", dict(action, violate_quota=True))
    events = [e for _ in range(30) for e in step(world)]
    evidence = [e for e in events if e["kind"] == "quota_violation"]
    seen = gov.observation(world, "a02")["evidence"]
    if not evidence or not any(record["event_id"] == evidence[0]["event_id"] for record in seen):
        raise AssertionError("超采没有生成真实可见证据")
    try:
        gov.submit(world, "a02", {"action": "propose", "kind": "expel", "target_id": "a01", "evidence_id": "invented"})
    except ValueError:
        pass
    else:
        raise AssertionError("接受了未发生的证据")
    return "成立盟约→模拟时间表决→配额落实到实物取水；主动违规可见，虚假证据不接受"
