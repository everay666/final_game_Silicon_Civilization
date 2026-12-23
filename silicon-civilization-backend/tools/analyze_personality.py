r"""Per-persona behaviour breakdown for a rules-baseline batch.

The global ``analyze_rules_baseline.py`` answers "how much did the rules help".
This one answers the follow-up: *who* actually did the work. It reads each run's
``events.jsonl`` and aggregates, per persona, how often each behaviour fired, so
an experiment can see who forages, who trades, who hurts and who cooperates
instead of only seeing whole-group totals.

Usage (from silicon-civilization-backend):
    .\.venv\Scripts\python.exe -B tools\analyze_personality.py runs\rules
"""
from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

ROLES = ("selfish", "generous", "fair", "punisher")

# event kind -> (label, source field). action_started is treated specially because
# its meaning comes from the 'action' field, not the kind itself.
LABELS = {
    "offer_created": ("报价发起", "proposer_id"),
    "offer_settled": ("成交", "proposer_id"),
    "offer_rejected": ("拒报", "target_id"),
    "alliance_application": ("申请结盟", "applicant_id"),
    "alliance_application_approved": ("批准加入", "target_id"),
    "alliance_created": ("联盟成立", "agent_id"),
    "governance_vote": ("投票", "agent_id"),
    "governance_proposal_queued": ("提案", "proposer_id"),
    "damage": ("造成伤害", "source_id"),
}


def persona_map(config: dict) -> dict[str, str]:
    roles = config.get("personalities") or list(ROLES) * 3
    return {f"a{i:02d}": role for i, role in enumerate(roles, start=1)}


def load_run(directory: Path) -> tuple[dict, list[dict]]:
    config = json.loads((directory / "config.json").read_text(encoding="utf-8"))
    events = [json.loads(line) for line in
              (directory / "events.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    return config, events


def aggregate(run_dirs) -> dict[str, Counter]:
    """persona -> counter of behaviour labels (summed across every run)."""
    result = defaultdict(Counter)
    runs = 0
    for directory in run_dirs:
        config, events = load_run(directory)
        pmap = persona_map(config)
        runs += 1
        for event in events:
            kind = event.get("kind")
            if kind == "action_started":
                aid = event.get("agent_id")
                persona = pmap.get(aid)
                if persona:
                    result[persona]["动作:" + str(event.get("action"))] += 1
                continue
            if kind in LABELS:
                label, field = LABELS[kind]
                aid = event.get(field)
                persona = pmap.get(aid)
                if persona:
                    result[persona][label] += 1
    return result, runs


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch", nargs="?", default="runs/rules")
    parser.add_argument("--out", default=None)
    args = parser.parse_args(argv)
    root = Path(args.batch)
    run_dirs = sorted((root / "runs").glob("*"))
    if not run_dirs:
        run_dirs = sorted(root.glob("*"))  # tolerate being pointed straight at runs/
    counters, runs = aggregate(run_dirs)

    # Union of every behaviour label, in a stable order.
    labels = sorted({label for counter in counters.values() for label in counter})

    lines = ["# 人格行为分层：谁在稀缺与旱灾下做了什么", ""]
    lines.append(f"共 {runs} 局、12 居民/局（4 种人格 × 3）。行为按发起者的人格聚合。")
    lines.append("")
    header = ("人格", *labels, "合计")
    lines.append("| " + " | ".join(header) + " |")
    lines.append("|" + "|".join(["---"] * len(header)) + "|")
    for role in ROLES:
        counter = counters.get(role, Counter())
        cells = [str(counter.get(label, 0)) for label in labels]
        lines.append("| " + " | ".join([role, *cells, str(sum(counter.values()))]) + " |")
    lines.append("")
    lines.append("> 局限：`recorder` 目前只写全局指标（存活人秒、基尼），没有按人格拆分的时序序列，")
    lines.append("> 所以本表统计的是**行为次数**而非「每种人格的存活时长/分配公平度」。")
    lines.append("> 要得到后两者，需要在 `experiment/metrics.py` 里按人格维护序列并扩展 `summary_row`。")

    text = "\n".join(lines) + "\n"
    print(text)
    target = Path(args.out) if args.out else root / "personality.md"
    target.write_text(text, encoding="utf-8")
    print(f"[written] {target}")


if __name__ == "__main__":
    main()
