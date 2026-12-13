#!/usr/bin/env python3
"""Benchmark runner for the Kaleidoscope Protocol.

Imports ``kaleidoscope.core.run_benchmark`` and writes ``bench/results.json``.

Refusal contract (SPEC.md section 7.5): if the core is absent this script
exits 2 with a clear message and writes nothing. It never fabricates,
interpolates, or hand-writes numbers. ``bench/results.json`` is generated
only by running the real core (at integration, once slice A has landed).

Exit codes: 0 success, 2 usage error or core-absent refusal,
1 runtime failure after the core was found.
"""
import argparse
import json
import os
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_OUT = os.path.join(REPO_ROOT, "bench", "results.json")
DEFAULT_SCENARIOS = [
    "small_input",
    "many_mirrors",
    "corruption",
    "heavy_corruption",
    "drift",
]


def load_run_benchmark():
    """Return run_benchmark, or None if the core is absent."""
    if REPO_ROOT not in sys.path:
        sys.path.insert(0, REPO_ROOT)
    try:
        from kaleidoscope.core import run_benchmark
    except ImportError:
        return None
    return run_benchmark


def refuse():
    print(
        "error: kaleidoscope.core is absent (slice A core not present); "
        "refusing to fabricate benchmark results. "
        "Run this again once kaleidoscope/core.py has landed.",
        file=sys.stderr,
    )
    return 2


def call_benchmark(run_benchmark, seeds, scenarios):
    """Call run_benchmark(seeds, scenarios) per CONTRACT.md.

    Falls back to keyword arguments only if the positional call is
    rejected for signature reasons (TypeError before any work is
    indistinguishable from one raised inside, so this is attempted
    once and any second failure propagates as a runtime error).
    """
    try:
        return run_benchmark(seeds, scenarios)
    except TypeError:
        return run_benchmark(seeds=seeds, scenarios=scenarios)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="bench.py",
        description="Run the Kaleidoscope benchmark via kaleidoscope.core "
                    "and write bench/results.json. Refuses (exit 2) if "
                    "the core is absent.",
    )
    parser.add_argument("--seeds", type=int, default=20,
                        help="number of seeds, starting at 0 (default: 20)")
    parser.add_argument("--scenarios", default=",".join(DEFAULT_SCENARIOS),
                        help="comma-separated scenario names")
    parser.add_argument("--out", default=DEFAULT_OUT,
                        help="output path (default: bench/results.json)")
    args = parser.parse_args(argv)

    if args.seeds < 1:
        parser.error("--seeds must be >= 1")
    scenarios = [s.strip() for s in args.scenarios.split(",") if s.strip()]
    if not scenarios:
        parser.error("--scenarios must name at least one scenario")

    run_benchmark = load_run_benchmark()
    if run_benchmark is None:
        return refuse()

    seeds = list(range(args.seeds))
    try:
        results = call_benchmark(run_benchmark, seeds, scenarios)
    except Exception as exc:  # core present but benchmark failed
        print(f"error: run_benchmark failed: {exc!r}", file=sys.stderr)
        return 1

    if not isinstance(results, dict):
        print(f"error: run_benchmark returned {type(results).__name__}, "
              "expected dict", file=sys.stderr)
        return 1

    try:
        out_dir = os.path.dirname(os.path.abspath(args.out))
        os.makedirs(out_dir, exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(results, fh, indent=2, sort_keys=True)
            fh.write("\n")
    except OSError as exc:
        print(f"error: could not write {args.out}: {exc}", file=sys.stderr)
        return 1

    print(f"wrote {args.out} "
          f"({len(seeds)} seeds, scenarios: {', '.join(scenarios)})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
