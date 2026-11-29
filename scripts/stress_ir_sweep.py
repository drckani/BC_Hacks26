#!/usr/bin/env python3
"""Internal-resistance stress sweep for the BC Hacks strategy.

The official harness models pack sag as ``V_terminal = OCV(SoC) - I * R`` with
``R = 0.50 ohm``. A pack that is hotter, older or simply worse than the nominal
one has a larger R, and the same energy plan then dips closer to the 392 V BMS
cutoff. This script runs every public dataset through ``test.evaluate_scenario``
at a range of resistance multipliers and reports score, finish SoC, minimum
terminal voltage and gate status for each cell.

Usage (from the repository root)::

    python scripts/stress_ir_sweep.py                       # 1.0 .. 2.0
    python scripts/stress_ir_sweep.py --scales 1.0 1.25     # subset
    python scripts/stress_ir_sweep.py --json-out ir_sweep.json

Exit status is 1 if any dataset fails a gate at or below
``--required-scales`` (1.0 and 1.25 by default), which is what CI checks.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Iterable

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

import test as harness  # noqa: E402  (the organiser harness, used read-only)

DEFAULT_SCALES = (1.0, 1.25, 1.5, 1.75, 2.0)
DEFAULT_REQUIRED = (1.0, 1.25)


def run_sweep(
    *,
    strategy: str,
    data_dir: str,
    scales: Iterable[float],
    plots_dir: str,
    datasets: Iterable[str] | None = None,
) -> list[dict]:
    os.makedirs(plots_dir, exist_ok=True)
    track_df = harness.load_clean_csv(os.path.join(data_dir, "track.csv"))
    wanted = set(datasets) if datasets else None
    rows: list[dict] = []
    for name, filename, _ir, _weight in harness.PUBLIC_DATASETS:
        if wanted and name not in wanted:
            continue
        df = harness.load_clean_csv(os.path.join(data_dir, filename))
        for scale in scales:
            step_fn = harness.load_team_strategy(strategy)
            result, _plot = harness.evaluate_scenario(
                name, df, track_df, step_fn, ir_scale=scale, plots_dir=plots_dir
            )
            rows.append(
                {
                    "dataset": name,
                    "ir_scale": scale,
                    "gate": "PASS" if result.passed_gate else "FAIL",
                    "failure_reason": result.failure_reason,
                    "score": result.score_total,
                    "final_soc_pct": result.final_soc_pct,
                    "min_voltage_v": result.min_voltage_v,
                    "sim_time_s": result.sim_time_s,
                    "chatter": result.chatter_events,
                    "spatial_f1": result.spatial_f1,
                    "pace": result.score_breakdown.get("pace_45", 0.0),
                    "energy": result.score_breakdown.get("energy_25", 0.0),
                    "ergonomics": result.score_breakdown.get("ergonomics_15", 0.0),
                }
            )
            print(
                f"{name:<16} IR x{scale:<5.2f} {rows[-1]['gate']:<4} "
                f"score {result.score_total:6.2f}  SoC {result.final_soc_pct:6.2f}%  "
                f"minV {result.min_voltage_v:6.1f} V",
                flush=True,
            )
            if not result.passed_gate:
                print(f"{'':<16}            -> {result.failure_reason}", flush=True)
    return rows


def summarise(rows: list[dict], required: Iterable[float]) -> dict:
    required = set(required)
    failures = [r for r in rows if r["gate"] == "FAIL" and r["ir_scale"] in required]
    by_scale: dict[float, list[dict]] = {}
    for row in rows:
        by_scale.setdefault(row["ir_scale"], []).append(row)
    summary = {
        "required_scales": sorted(required),
        "critical_failures": failures,
        "mean_score_by_scale": {
            str(scale): round(sum(r["score"] for r in items) / len(items), 2)
            for scale, items in sorted(by_scale.items())
        },
        "min_voltage_by_scale": {
            str(scale): round(min(r["min_voltage_v"] for r in items), 1)
            for scale, items in sorted(by_scale.items())
        },
        "gate_failures_by_scale": {
            str(scale): [r["dataset"] for r in items if r["gate"] == "FAIL"]
            for scale, items in sorted(by_scale.items())
        },
    }
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--strategy", default="team_submission.py")
    parser.add_argument("--data-dir", default="datasets")
    parser.add_argument("--plots-dir", default="/tmp/ir_sweep_plots")
    parser.add_argument("--scales", nargs="+", type=float, default=list(DEFAULT_SCALES))
    parser.add_argument("--required-scales", nargs="+", type=float, default=list(DEFAULT_REQUIRED),
                        help="IR multipliers that must not fail a gate (CI gate)")
    parser.add_argument("--datasets", nargs="+", default=None, help="Subset of scenario names")
    parser.add_argument("--json-out", default=None)
    args = parser.parse_args()

    rows = run_sweep(
        strategy=args.strategy,
        data_dir=args.data_dir,
        scales=args.scales,
        plots_dir=args.plots_dir,
        datasets=args.datasets,
    )
    summary = summarise(rows, args.required_scales)
    print("\nSummary")
    print("  mean score by IR scale :", summary["mean_score_by_scale"])
    print("  min pack voltage by IR :", summary["min_voltage_by_scale"])
    print("  gate failures by IR    :", summary["gate_failures_by_scale"])
    if summary["critical_failures"]:
        print(f"\nFAILED at a required scale ({sorted(set(args.required_scales))}):")
        for row in summary["critical_failures"]:
            print(f"  {row['dataset']} at IR x{row['ir_scale']}: {row['failure_reason']}")
    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as handle:
            json.dump({"rows": rows, "summary": summary}, handle, indent=2)
    return 1 if summary["critical_failures"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
