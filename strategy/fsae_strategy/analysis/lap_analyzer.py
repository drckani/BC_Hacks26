"""Lap-by-lap analysis of a completed stint.

Pure post-processing: consumes sampled frames and produces the summaries the
engineering dashboard shows. No engine state, no I/O, so it can be reused for
live telemetry in a future release.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from itertools import pairwise
from typing import Any

from ..core.constants import LAP_LENGTH_M


@dataclass(frozen=True, slots=True)
class LapSample:
    """Minimal per-frame record needed for lap analysis."""

    lap: int
    time_s: float
    lap_distance_m: float
    cum_energy_kwh: float
    soc_pct: float
    voltage_v: float
    speed_kmh: float
    lift_cue: bool


@dataclass(frozen=True, slots=True)
class LapSummary:
    lap: int
    duration_s: float
    energy_kwh: float
    lift_duty_pct: float
    min_voltage_v: float
    min_soc_pct: float
    average_speed_kmh: float
    cue_transitions: int
    complete: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "lap": self.lap,
            "durationS": round(self.duration_s, 2),
            "energyKwh": round(self.energy_kwh, 4),
            "liftDutyPct": round(self.lift_duty_pct, 2),
            "minVoltageV": round(self.min_voltage_v, 2),
            "minSocPct": round(self.min_soc_pct, 2),
            "averageSpeedKmh": round(self.average_speed_kmh, 2),
            "cueTransitions": self.cue_transitions,
            "complete": self.complete,
        }


class LapAnalyzer:
    """Builds per-lap summaries from an ordered frame stream."""

    def analyse(self, samples: Sequence[LapSample] | Iterable[LapSample]) -> list[LapSummary]:
        buckets: dict[int, list[LapSample]] = {}
        for sample in samples:
            buckets.setdefault(sample.lap, []).append(sample)

        summaries: list[LapSummary] = []
        for lap in sorted(buckets):
            rows = buckets[lap]
            if len(rows) < 2:
                continue
            start = rows[0]
            end = rows[-1]
            distance = max(row.lap_distance_m for row in rows) - min(
                row.lap_distance_m for row in rows
            )
            duration = end.time_s - start.time_s
            transitions = sum(
                1
                for previous, current in pairwise(rows)
                if previous.lift_cue != current.lift_cue
            )
            lift_frames = sum(1 for row in rows if row.lift_cue)
            summaries.append(
                LapSummary(
                    lap=lap,
                    duration_s=max(0.0, duration),
                    energy_kwh=max(0.0, end.cum_energy_kwh - start.cum_energy_kwh),
                    lift_duty_pct=100.0 * lift_frames / len(rows),
                    min_voltage_v=min(row.voltage_v for row in rows),
                    min_soc_pct=min(row.soc_pct for row in rows),
                    average_speed_kmh=(
                        3.6 * distance / duration if duration > 0.5 else 0.0
                    ),
                    cue_transitions=transitions,
                    complete=distance >= 0.9 * LAP_LENGTH_M,
                )
            )
        return summaries
