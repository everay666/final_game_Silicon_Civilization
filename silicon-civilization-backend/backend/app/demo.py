"""Run the first milestone with `python -m backend.app.demo [--live]`."""

import argparse
import json
from time import monotonic_ns, sleep

from .engine.runner import Runner


class ManualTime:
    def __init__(self) -> None:
        self.ns = 0

    def __call__(self) -> int:
        return self.ns

    def advance(self, seconds: float) -> None:
        self.ns += round(seconds * 1_000_000_000)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="use the real clock")
    args = parser.parse_args()
    fake = ManualTime()
    runner = Runner(monotonic_ns if args.live else fake)

    def wait_and_pump(seconds: int) -> None:
        if args.live:
            deadline = monotonic_ns() + seconds * 1_000_000_000
            while True:
                remaining_ns = deadline - monotonic_ns()
                if remaining_ns <= 0:
                    runner.pump()
                    break
                sleep(min(0.05, remaining_ns / 1_000_000_000))
                runner.pump()
        else:
            for _ in range(seconds * 20):
                fake.advance(0.05)
                runner.pump()

    def show(label: str) -> None:
        snapshot = runner.snapshot()
        for agent in snapshot["agents"]:
            agent["position"] = [round(p, 4) for p in agent["position"]]
        print(label + " " + json.dumps(snapshot))

    runner.start()
    wait_and_pump(10)
    show("start + 10s:")
    runner.pause()
    wait_and_pump(2)
    show("pause + 2s:")
    runner.resume()
    wait_and_pump(1)
    show("resume + 1s:")
    runner.set_speed(2)
    wait_and_pump(2)
    show("speed 2x + 2s:")
    runner.reset()
    show("reset:")


if __name__ == "__main__":
    main()
