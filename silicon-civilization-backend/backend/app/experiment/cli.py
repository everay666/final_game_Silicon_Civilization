"""命令行入口：单场记录、多档对照跑批与账本核对。

示例（从 ``silicon-civilization-backend`` 目录运行）::

    python -m backend.app.experiment single --mode fixed --seed 42 --out runs/single
    python -m backend.app.experiment compare --modes none fixed threshold \\
        --seeds 10 --out runs/batch --plot
    python -m backend.app.experiment ledger --mode threshold --seed 42
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .batch import ALL_MODES, compare_modes, run_single, ExperimentSpec


def _parse_seeds(raw: str) -> tuple[int, ...]:
    raw = raw.strip()
    if "," in raw:
        seeds = tuple(int(part) for part in raw.split(",") if part.strip())
    else:
        count = int(raw)
        if count < 1:
            raise ValueError("seed count must be >= 1")
        seeds = tuple(range(count))
    for seed in seeds:
        if not 0 <= seed <= 2**32 - 1:
            raise ValueError("seed must be an unsigned 32-bit integer")
    return seeds


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    single = sub.add_parser("single", help="单场运行，输出 config/events/metrics/summary")
    single.add_argument("--mode", choices=ALL_MODES, default="fixed")
    single.add_argument("--seed", type=int, default=0)
    single.add_argument("--out", required=True, help="输出目录")
    single.add_argument("--end-tick", type=int, default=None)
    single.add_argument("--no-drought", action="store_true")
    single.add_argument("--predator", action="store_true")
    single.add_argument("--no-reference-groups", action="store_true")
    single.add_argument("--input-price", type=float, default=0.0,
                        help="每千输入 token 单价，用于成本估计（默认 0）")
    single.add_argument("--output-price", type=float, default=0.0,
                         help="每千输出 token 单价，用于成本估计（默认 0）")

    compare = sub.add_parser("compare", help="多规则档位 × 多种子对照跑批")
    compare.add_argument("--modes", nargs="+", choices=ALL_MODES, default=list(("none", "fixed", "threshold")))
    compare.add_argument("--seeds", default="10", help="种子数量或逗号分隔列表")
    compare.add_argument("--out", required=True)
    compare.add_argument("--end-tick", type=int, default=None)
    compare.add_argument("--plot", action="store_true", help="生成对照图表")
    compare.add_argument("--input-price", type=float, default=0.0,
                          help="每千输入 token 单价，用于成本估计（默认 0）")
    compare.add_argument("--output-price", type=float, default=0.0,
                         help="每千输出 token 单价，用于成本估计（默认 0）")

    ledger = sub.add_parser("ledger", help="跑一场并打印资源账本核对结果")
    ledger.add_argument("--mode", choices=ALL_MODES, default="threshold")
    ledger.add_argument("--seed", type=int, default=0)
    ledger.add_argument("--end-tick", type=int, default=None)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command == "single":
        spec = ExperimentSpec(
            quota_mode=args.mode, seeds=(args.seed,),
            drought=not args.no_drought, predator=args.predator,
            reference_groups=not args.no_reference_groups,
        )
        prices = {"input_per_1k": args.input_price, "output_per_1k": args.output_price}
        result = run_single(spec, args.seed, args.out, end_tick=args.end_tick,
                            llm_prices=prices)
        print(json.dumps({"status": result["status"], "run_id": result["run_id"],
                          "summary": result["summary"], "error": result["error"]},
                         ensure_ascii=False, indent=2))
        return 0 if result["status"] == "ok" else 1

    if args.command == "compare":
        seeds = _parse_seeds(args.seeds)
        prices = {"input_per_1k": args.input_price, "output_per_1k": args.output_price}
        batch = compare_modes(tuple(args.modes), seeds, args.out,
                              end_tick=args.end_tick, plot=args.plot, llm_prices=prices)
        print(json.dumps({"output_dir": str(batch.output_dir),
                          "total_runs": len(batch.runs),
                          "failed_runs": len(batch.failed()),
                          "comparison": batch.comparison},
                         ensure_ascii=False, indent=2))
        return 0 if not batch.failed() else 1

    if args.command == "ledger":
        spec = ExperimentSpec(quota_mode=args.mode, seeds=(args.seed,))
        # 账本核对在临时目录跑单场，避免留下一次性实验产物。
        import tempfile
        with tempfile.TemporaryDirectory(prefix="silicon-ledger-") as tmp:
            result = run_single(spec, args.seed, tmp, end_tick=args.end_tick)
        if result["status"] != "ok":
            print(json.dumps(result["error"], ensure_ascii=False, indent=2))
            return 1
        ledger = result["metrics"]["ledger"]
        print(json.dumps({"run_id": result["run_id"], "ledger": ledger},
                         ensure_ascii=False, indent=2))
        return 0

    parser.error(f"unknown command: {args.command}")
    return 2


if __name__ == "__main__":
    sys.exit(main())
