#!/usr/bin/env python3
"""Fail when a ``test.py`` results file misses the mean-score floor or a safety gate.

The organiser harness (``test.py``) is the source of truth for scores; this script
only *reads* the JSON it writes and turns it into an exit status, so CI can gate on
it without modifying the harness.

Usage::

    python test.py --strategy team_submission.py --data-dir datasets --json-out results.json
    MIN_MEAN_SCORE=60.47 python scripts/check_score.py results.json

Exit status is 1 when any scenario fails a hard gate (SoC < 2 %, min voltage
< 392 V, DC power > 75 kW) or when the weighted mean is below the floor.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

DEFAULT_RESULTS = Path("results.json")
DEFAULT_FLOOR = 60.47


def main(argv: list[str]) -> int:
    results_path = Path(argv[1]) if len(argv) > 1 else DEFAULT_RESULTS
    floor = float(os.environ.get("MIN_MEAN_SCORE", DEFAULT_FLOOR))

    if not results_path.exists():
        print(f"{results_path} not found — run test.py with --json-out {results_path} first")
        return 2

    report = json.loads(results_path.read_text())
    scenarios = report["scenarios"]
    mean = float(report["weighted_auto_score_85"])

    print(
        f"{'scenario':<20}{'score':>8}{'chatter':>9}{'f1':>7}"
        f"{'end_soc':>9}{'min_v':>8}  status"
    )
    for s in scenarios:
        status = "PASS" if s["passed_gate"] else f"FAIL: {s['failure_reason']}"
        print(
            f"{s['scenario']:<20}{s['score_total']:>8.2f}{s['chatter_events']:>9d}"
            f"{s['spatial_f1']:>7.3f}{s['final_soc_pct']:>9.2f}{s['min_voltage_v']:>8.1f}  {status}"
        )

    failed = [s["scenario"] for s in scenarios if not s["passed_gate"]]
    print(
        f"\nmean {mean:.2f} / 85 (floor {floor:.2f}) | "
        f"{len(scenarios)} scenarios | {len(failed)} gate failures"
    )

    if failed:
        print("gate failure(s): " + ", ".join(failed))
        return 1
    if mean < floor:
        print(f"mean score {mean:.2f} is below the floor {floor:.2f}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
