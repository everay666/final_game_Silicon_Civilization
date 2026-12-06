"""Run the authority engine once and print a machine-readable result."""

import argparse
from collections import Counter
from dataclasses import asdict
import json

from .engine.full_runner import RunConfig, run_headless


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--quota-mode", choices=("none", "fixed", "threshold", "negotiated"), default="fixed")
    parser.add_argument("--no-drought", action="store_true")
    parser.add_argument("--predator", action="store_true")
    parser.add_argument("--no-reference-groups", action="store_true")
    args = parser.parse_args()
    config = RunConfig(seed=args.seed, quota_mode=args.quota_mode, drought=not args.no_drought,
                       predator=args.predator, reference_groups=not args.no_reference_groups)
    counts = Counter()
    final = run_headless(config, on_step=lambda tick, events: counts.update(e["kind"] for e in events))
    print(json.dumps({"config": asdict(config), "alive": sum(a["alive"] for a in final["agents"]),
                      "event_counts": counts, "final": final}, ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
