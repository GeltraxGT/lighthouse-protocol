#!/usr/bin/env python3
"""Standalone benchmark runner: `python3 bench/benchmark.py`.

Runs lighthouse.sim.benchmark(), writes bench/results.json next to this
file, and prints a table. Exit codes match bin/lighthouse: 0 success,
2 if the simulation core is absent (refusing to fabricate results),
1 on runtime error. See SPEC.md §10-11.
"""
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _fmt(value, digits=2):
    if value is None:
        return "n/a"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def format_table(results):
    lines = [
        f"{'scenario':<18} {'strategy':<18} {'arrive':>7} {'wreck':>7} "
        f"{'ticks':>8} {'path':>8} {'fix err':>8}"
    ]
    for scenario, strategies in results.items():
        for strategy, agg in strategies.items():
            lines.append(
                f"{scenario:<18} {strategy:<18} "
                f"{_fmt(agg.get('arrival_rate')):>7} "
                f"{_fmt(agg.get('wreck_rate')):>7} "
                f"{_fmt(agg.get('mean_ticks'), 1):>8} "
                f"{_fmt(agg.get('mean_path_length'), 1):>8} "
                f"{_fmt(agg.get('mean_fix_error')):>8}"
            )
    return "\n".join(lines)


def main(argv):
    if len(argv) != 1:
        print("usage: python3 bench/benchmark.py", file=sys.stderr)
        return 2
    try:
        spec = importlib.util.find_spec("lighthouse.sim")
    except (ImportError, ValueError):
        spec = None
    if spec is None:
        print(
            "error: simulation core absent: lighthouse.sim not found "
            "(Slice A core is not in this checkout). "
            "Refusing to fabricate results.",
            file=sys.stderr,
        )
        return 2
    try:
        from lighthouse import sim

        results = sim.benchmark()
        if not isinstance(results, dict) or not results:
            raise RuntimeError("benchmark() returned no results")
        out = Path(__file__).resolve().parent / "results.json"
        out.write_text(json.dumps(results, indent=2, sort_keys=True) + "\n")
        print(format_table(results))
        print(f"\nWrote bench/results.json")
        return 0
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
