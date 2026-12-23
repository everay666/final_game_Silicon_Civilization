r"""Summarise a `experiment compare` batch for the rules baseline question.

Answers, per governance mode: how many life-seconds did the rules actually buy,
how equal was allocation (per-second Gini, not the terminal snapshot), and did
the built-in negotiation machinery ever act at all.

Usage (from silicon-civilization-backend):
    .\.venv\Scripts\python.exe -B tools\analyze_rules_baseline.py runs\rules
"""
from __future__ import annotations

import argparse
import json
import statistics
from pathlib import Path

MODES = ("none", "fixed", "threshold", "negotiated")
# create_world() schedules the drought on ticks 3600..6000; DT is 0.05s/tick.
DROUGHT = (180.0, 300.0)


def load_run(directory: Path) -> dict:
    summary = json.loads((directory / "summary.json").read_text(encoding="utf-8"))
    metrics = json.loads((directory / "metrics.json").read_text(encoding="utf-8"))
    return {"summary": summary, "metrics": metrics}


def mean(values):
    values = [item for item in values if item is not None]
    return statistics.fmean(values) if values else None


def median(values):
    values = [item for item in values if item is not None]
    return statistics.median(values) if values else None


def window_mean(series, key, low, high):
    picked = [row[key] for row in series if low <= row["sim_time"] < high]
    return mean(picked)


def per_mode(reports):
    rows = {}
    for mode in MODES:
        runs = reports.get(mode) or []
        if not runs:
            continue
        summaries = [item["summary"] for item in runs]
        series = [item["metrics"]["series"] for item in runs]
        rows[mode] = {
            "n": len(runs),
            "survival": mean(s["survival_person_seconds"] for s in summaries),
            "alive": mean(s["alive_at_end"] for s in summaries),
            "gini_food_all": mean(mean(row["gini_food"] for row in run) for run in series),
            "gini_food_drought": mean(window_mean(run, "gini_food", *DROUGHT) for run in series),
            "gini_water_all": mean(mean(row["gini_water"] for row in run) for run in series),
            "food_stock_all": mean(mean(row["food_stock"] for row in run) for run in series),
            "food_stock_drought": mean(window_mean(run, "food_stock", *DROUGHT) for run in series),
            "water_stock_drought": mean(window_mean(run, "water_stock", *DROUGHT) for run in series),
            "amendments": mean(s["amendments"] for s in summaries),
            "votes": mean(s["votes_cast"] for s in summaries),
            "violations": mean(s["quota_violations"] for s in summaries),
            "robberies": mean(s["robbery_attempts"] for s in summaries),
            "shared": mean(s["shared_amount"] for s in summaries),
            "harvests": mean(s["harvest_actions"] for s in summaries),
            "shortage": mean(s["shortage_events"] for s in summaries),
        }
    return rows


def paired(rows, left, right):
    """Paired per-seed deltas (right - left); seeds are the pairing key."""
    deltas = []
    for seed in sorted((rows[left] or {}).get("by_seed", {})):
        a = rows[left]["by_seed"].get(seed)
        b = rows[right]["by_seed"].get(seed)
        if a is None or b is None:
            continue
        deltas.append((seed, b["survival"] - a["survival"], b["gini_food"] - a["gini_food"]))
    return deltas


def fmt(value, digits=2):
    if value is None:
        return "—"
    return f"{value:,.{digits}f}"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch", nargs="?", default="runs/rules")
    parser.add_argument("--out", default=None)
    args = parser.parse_args(argv)
    root = Path(args.batch)
    runs_root = root / "runs"

    reports, by_seed = {}, {}
    for mode in MODES:
        directories = sorted(runs_root.glob(f"{mode}-seed*"))
        if not directories:
            continue
        reports[mode] = [load_run(item) for item in directories]
        by_seed[mode] = {}
        for directory in directories:
            report = load_run(directory)
            seed = report["summary"]["seed"]
            by_seed[mode][seed] = {
                "survival": report["summary"]["survival_person_seconds"],
                "gini_food": mean(row["gini_food"] for row in report["metrics"]["series"]),
            }

    rows = per_mode(reports)
    for mode, row in rows.items():
        row["by_seed"] = by_seed[mode]

    lines = ["# 治理规则基线：规则到底让群体多活了多少、公平了多少", ""]
    lines.append("配对种子 0–9，600 模拟秒，12 居民，旱灾窗口 180–300 秒，不使用任何 LLM（纯代码策略）。")
    lines.append("")
    header = ("模式", "存活人秒", "终局存活", "全程食物基尼", "旱灾期食物基尼",
              "旱灾期食物存量", "修规次数", "投票数", "违规", "抢夺", "分享量")
    lines.append("| " + " | ".join(header) + " |")
    lines.append("|" + "|".join(["---"] * len(header)) + "|")
    for mode in MODES:
        row = rows.get(mode)
        if not row:
            continue
        lines.append("| " + " | ".join([
            mode, fmt(row["survival"], 1), fmt(row["alive"], 2), fmt(row["gini_food_all"], 3),
            fmt(row["gini_food_drought"], 3), fmt(row["food_stock_drought"], 1),
            fmt(row["amendments"], 1), fmt(row["votes"], 1), fmt(row["violations"], 2),
            fmt(row["robberies"], 2), fmt(row["shared"], 2),
        ]) + " |")
    lines.append("")

    if "none" in rows:
        lines.append("## 相对「无规则」的配对增量（每种子差值，正数=更好）")
        lines.append("")
        lines.append("| 模式 | 平均存活人秒增量 | 中位增量 | 胜/平/负 | 平均逐秒食物基尼增量 |")
        lines.append("|---|---|---|---|---|")
        for mode in MODES:
            if mode == "none" or mode not in rows:
                continue
            pairs = paired(rows, "none", mode)
            survival = [item[1] for item in pairs]
            gini = [item[2] for item in pairs]
            wins = sum(1 for value in survival if value > 1e-9)
            ties = sum(1 for value in survival if abs(value) <= 1e-9)
            losses = len(survival) - wins - ties
            lines.append("| " + " | ".join([
                mode, fmt(mean(survival), 1), fmt(median(survival), 1),
                f"{wins}/{ties}/{losses}", fmt(mean(gini), 4),
            ]) + " |")
        lines.append("")

    if {"fixed", "negotiated"} <= set(rows):
        identical = sum(1 for seed in by_seed["fixed"]
                        if abs(by_seed["fixed"][seed]["survival"] - by_seed["negotiated"][seed]["survival"]) < 1e-9)
        lines.append(f"## 协商 vs 固定：{identical}/{len(by_seed['fixed'])} 个种子的存活人秒完全相同")
        lines.append("")
        lines.append("协商档在纯代码策略下的修规次数为 "
                     f"{fmt(rows['negotiated']['amendments'], 1)}、投票数 {fmt(rows['negotiated']['votes'], 1)}："
                     "议事机制存在但从未真正改动过任何配额。")
        lines.append("")

    text = "\n".join(lines) + "\n"
    print(text)
    target = Path(args.out) if args.out else root / "analysis.md"
    target.write_text(text, encoding="utf-8")
    print(f"[written] {target}")


if __name__ == "__main__":
    main()
