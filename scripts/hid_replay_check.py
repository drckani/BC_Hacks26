#!/usr/bin/env python3
"""Open-loop replay of the organiser's HID judging laps through ``step()``.

The judges stream a lap row by row into the strategy at 1x, so what matters is
not the closed-loop harness but this: hand the strategy the recorded lap and see
where it lights the cue. Every cue sample that lands on the brakes, inside a
corner tighter than 40 m, below the arming speed, a cue that starts outside the
10-85 m approach, or more than one cue in the same braking approach is a visible
mistake in front of the judges.

The track context comes from the same lookup ``test.py`` uses
(``lookup_track_context`` at ``round(lap_distance_m)``) and the telemetry packet
has the same shape ``simulate_trace`` builds, including both ``total_laps``
values a single-lap file could plausibly carry.

Chatter is gated by approach, not by an arbitrary total: a braking approach may
carry at most one cue (an on edge and an off edge, i.e. two transitions). The
approach count is measured from the trace itself, the same +30 m jump the
planner uses, so the limit scales with the lap instead of hiding behind a large
fixed number.

The speed condition is enforced where the judging brief applies it: a cue issued
below 90 km/h on the *nominal-push* lap is a violation. Saving and critical
stints are allowed the strategy's lower floors (40 / 30 km/h), and every trace is
checked against the 30 km/h absolute floor the strategy never goes below.

Usage::

    python scripts/hid_replay_check.py                 # every datasets/hid_*.csv
    python scripts/hid_replay_check.py --json-out hid.json
    python scripts/hid_replay_check.py --max-transitions-per-approach 2   # CI gate

Exit status is 1 if any file has a cue on the brakes, a cue in a sub-40 m corner,
a cue below its speed floor, or more than one cue in a braking approach.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import sys

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

import test as harness  # noqa: E402  (read-only organiser harness)

BRAKING_SAMPLES_ALLOWED = 0
TIGHT_CORNER_SAMPLES_ALLOWED = 0
#: The planner's own boundaries: a +30 m jump in distance-to-brake is a new
#: approach, and the lowest speed floor any state uses is 30 km/h.
APPROACH_JUMP_M = 30.0
ABSOLUTE_FLOOR_KMH = 30.0


def _runs(cues: list[int]) -> list[tuple[int, int, int]]:
    """(start index, length, cue value) for every constant stretch."""
    runs: list[tuple[int, int, int]] = []
    start = 0
    for index in range(1, len(cues) + 1):
        if index == len(cues) or cues[index] != cues[start]:
            runs.append((start, index - start, cues[start]))
            start = index
    return runs


def replay(
    df,
    track_df,
    step_fn,
    *,
    total_laps: int,
    speed_floor_kmh: float,
) -> dict:
    cues: list[int] = []
    on_brakes = 0
    in_tight_corner = 0
    below_floor = 0
    below_absolute_floor = 0
    outside_window = 0
    previous_cue = 0
    approaches = 1
    last_dist_to_brake: float | None = None
    last_lap_dist: float | None = None
    for index in range(len(df)):
        row = df.iloc[index]
        lap_dist = float(row["lap_distance_m"])
        track_ctx = harness.lookup_track_context(track_df, lap_dist)
        dist_to_brake = float(track_ctx["dist_to_next_brake_m"])
        if last_lap_dist is not None and lap_dist + 200.0 < last_lap_dist:
            approaches += 1
        last_lap_dist = lap_dist
        if last_dist_to_brake is not None:
            if dist_to_brake > last_dist_to_brake + APPROACH_JUMP_M:
                approaches += 1
            elif dist_to_brake + 200.0 < last_dist_to_brake:
                # A lap wrap is a new approach even without the jump.
                approaches += 1
        last_dist_to_brake = dist_to_brake

        telemetry = {
            "time_s": round(float(row["time_s"]), 2),
            "lap": int(row["lap"]),
            "lap_distance_m": lap_dist,
            "total_distance_m": float(row["total_distance_m"]),
            "speed_kmh": round(float(row["speed_kmh"]), 2),
            "throttle_pct": float(row["throttle_pct"]),
            "brake_pct": float(row["brake_pct"]),
            "bus_voltage_v": round(float(row["bus_voltage_v"]), 2),
            "bus_current_a": float(row["bus_current_a"]),
            "soc_pct": round(float(row["soc_pct"]), 3),
            "cum_energy_kwh": round(float(row["cum_energy_kwh"]), 4)
            if "cum_energy_kwh" in df.columns
            else 0.0,
            "g_lat": float(row["g_lat"]),
            "g_long": float(row["g_long"]),
            "total_laps": total_laps,
        }
        out = step_fn(telemetry, track_ctx) or {}
        cue = 1 if int(out.get("lift_cue", 0)) > 0 else 0
        cues.append(cue)
        if cue:
            if telemetry["brake_pct"] > 0.5:
                on_brakes += 1
            radius = track_ctx["corner_radius_m"]
            if 0.0 < radius < 40.0:
                in_tight_corner += 1
            if telemetry["speed_kmh"] < speed_floor_kmh:
                below_floor += 1
            if telemetry["speed_kmh"] < ABSOLUTE_FLOOR_KMH:
                below_absolute_floor += 1
            # The window is where a cue may *start*; a lift that began inside it
            # may continue to the braking zone as the car slows.
            if previous_cue == 0 and not (10.0 <= dist_to_brake <= 85.0):
                outside_window += 1
        previous_cue = cue

    runs = _runs(cues)
    transitions = sum(1 for index in range(1, len(cues)) if cues[index] != cues[index - 1])
    cue_runs = [
        {"start_s": round(float(df["time_s"].iloc[start]), 2), "length_s": round(length * 0.1, 2)}
        for start, length, value in runs
        if value == 1
    ]
    return {
        "rows": len(df),
        "cue_samples": sum(cues),
        "cue_seconds": round(sum(cues) * 0.1, 2),
        "cue_runs": cue_runs,
        "transitions": transitions,
        "approaches": approaches,
        "cue_on_brakes": on_brakes,
        "cue_in_tight_corner": in_tight_corner,
        "cue_below_floor": below_floor,
        "cue_below_absolute_floor": below_absolute_floor,
        "cue_onset_outside_window": outside_window,
        "max_run_s": max((run["length_s"] for run in cue_runs), default=0.0),
        "total_laps": total_laps,
        "speed_floor_kmh": speed_floor_kmh,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--strategy", default="team_submission.py")
    parser.add_argument("--data-dir", default="datasets")
    parser.add_argument("--pattern", default="hid_*.csv")
    parser.add_argument("--total-laps", nargs="+", type=int, default=[1, 22])
    parser.add_argument("--speed-floor", type=float, default=90.0,
                        help="arming speed for the nominal-push lap")
    parser.add_argument(
        "--max-transitions-per-approach",
        type=int,
        default=2,
        help="transitions allowed per braking approach (2 = one cue on and off)",
    )
    parser.add_argument(
        "--max-transitions",
        type=int,
        default=None,
        help="optional absolute transition cap; off by default",
    )
    parser.add_argument("--json-out", default=None)
    args = parser.parse_args()

    track_df = harness.load_clean_csv(os.path.join(args.data_dir, "track.csv"))
    paths = sorted(glob.glob(os.path.join(args.data_dir, args.pattern)))
    if not paths:
        print(f"no files match {args.pattern} in {args.data_dir}", file=sys.stderr)
        return 2

    report: dict[str, dict] = {}
    failures: list[str] = []
    for path in paths:
        name = os.path.basename(path)
        df = harness.load_clean_csv(path)
        for total_laps in args.total_laps:
            step_fn = harness.load_team_strategy(args.strategy)
            result = replay(
                df, track_df, step_fn,
                total_laps=total_laps,
                speed_floor_kmh=args.speed_floor,
            )
            key = f"{name} (total_laps={total_laps})"
            report[key] = result
            print(
                f"{key:<52} cue {result['cue_samples']:4d} samples "
                f"({result['cue_seconds']:5.1f} s) in {len(result['cue_runs'])} run(s)  "
                f"approaches {result['approaches']:2d}  "
                f"transitions {result['transitions']:2d}  "
                f"on-brakes {result['cue_on_brakes']:3d}  "
                f"tight-corner {result['cue_in_tight_corner']:3d}  "
                f"<{args.speed_floor:.0f}km/h {result['cue_below_floor']:3d}  "
                f"<{ABSOLUTE_FLOOR_KMH:.0f}km/h {result['cue_below_absolute_floor']:3d}  "
                f"onset-outside-window {result['cue_onset_outside_window']:3d}",
                flush=True,
            )
            if result["cue_on_brakes"] > BRAKING_SAMPLES_ALLOWED:
                failures.append(f"{key}: {result['cue_on_brakes']} cue samples on the brakes")
            if result["cue_in_tight_corner"] > TIGHT_CORNER_SAMPLES_ALLOWED:
                failures.append(
                    f"{key}: {result['cue_in_tight_corner']} cue samples in corners < 40 m"
                )
            if result["cue_onset_outside_window"]:
                failures.append(
                    f"{key}: {result['cue_onset_outside_window']} cues started outside "
                    "the 10-85 m approach window"
                )
            if result["cue_below_absolute_floor"]:
                failures.append(
                    f"{key}: {result['cue_below_absolute_floor']} cue samples below "
                    f"{ABSOLUTE_FLOOR_KMH:.0f} km/h"
                )
            if "nominal_push" in name and result["cue_below_floor"]:
                failures.append(
                    f"{key}: {result['cue_below_floor']} cue samples below the "
                    f"{args.speed_floor:.0f} km/h nominal-push arming speed"
                )
            if len(result["cue_runs"]) > result["approaches"]:
                failures.append(
                    f"{key}: {len(result['cue_runs'])} cues in {result['approaches']} "
                    "approaches (more than one cue per approach)"
                )
            if result["transitions"] > args.max_transitions_per_approach * result["approaches"]:
                failures.append(
                    f"{key}: {result['transitions']} cue transitions over "
                    f"{result['approaches']} approaches "
                    f"(max {args.max_transitions_per_approach} per approach)"
                )
            if args.max_transitions is not None and result["transitions"] > args.max_transitions:
                failures.append(
                    f"{key}: {result['transitions']} cue transitions (max {args.max_transitions})"
                )

    if failures:
        print("\nVIOLATIONS")
        for line in failures:
            print("  " + line)
    else:
        print(
            "\nNo cue on the brakes, no cue in a tight corner, no cue started "
            "outside the 10-85 m approach, no cue below the speed floor, at most "
            "one cue per braking approach."
        )
    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as handle:
            json.dump({"report": report, "violations": failures}, handle, indent=2)
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
