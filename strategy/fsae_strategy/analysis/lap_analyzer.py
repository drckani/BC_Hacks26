"""Lap-by-lap analysis of a completed stint.

Pure post-processing: consumes sampled frames and produces the summaries the
engineering dashboard shows. No engine state, no I/O, so it can be reused for
live telemetry in a future release.

Every field is derived from the frame stream (which in turn comes from telemetry
and the strategy engine): nothing here is invented. The lift timeline is built by
comparing the *planned* lift distance in the frame that raised the cue against
the throttle response that followed it.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from itertools import pairwise
from typing import Any

from ..core.constants import LAP_LENGTH_M

#: A lift within this many metres of the plan is execution, not error.
LIFT_TOLERANCE_M = 4.0
#: Window in which a throttle response counts as answering the cue.
RESPONSE_HORIZON_S = 2.0
#: Energy deviation bands for the lap verdict (kWh).
GREEN_BAND_KWH = 0.012
YELLOW_BAND_KWH = 0.04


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
    throttle_pct: float = 0.0
    brake_pct: float = 0.0
    power_kw: float = 0.0
    lift_distance_m: float = 0.0
    dist_to_next_brake_m: float = 0.0
    expected_energy_kwh: float = 0.0
    compliance_pct: float | None = None
    #: Result for the cue that started on this frame (None when no cue starts).
    cue_obeyed: bool | None = None
    cue_issued: bool = False
    mode: str = "PUSH"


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
    soc_used_pct: float = 0.0
    average_power_kw: float = 0.0
    peak_power_kw: float = 0.0
    lift_events: int = 0
    brake_events: int = 0
    strategy_changes: int = 0
    compliance_pct: float | None = None
    cues_issued: int = 0
    cues_evaluated: int = 0
    cues_answered: int = 0
    delta_target_kwh: float = 0.0
    status: str = "GREEN"
    lift_timeline: tuple[dict[str, Any], ...] = ()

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
            "socUsedPct": round(self.soc_used_pct, 2),
            "averagePowerKw": round(self.average_power_kw, 2),
            "peakPowerKw": round(self.peak_power_kw, 2),
            "liftEvents": self.lift_events,
            "brakeEvents": self.brake_events,
            "strategyChanges": self.strategy_changes,
            "compliancePct": round(self.compliance_pct, 1) if self.compliance_pct is not None else None,
            "cuesIssued": self.cues_issued,
            "cuesEvaluated": self.cues_evaluated,
            "cuesAnswered": self.cues_answered,
            "deltaTargetKwh": round(self.delta_target_kwh, 4),
            "status": self.status,
            "liftTimeline": list(self.lift_timeline),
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
            power_values = [row.power_kw for row in rows if row.power_kw > 0.0]
            brake_events = sum(
                1
                for previous, current in pairwise(rows)
                if previous.brake_pct <= 5.0 < current.brake_pct
            )
            strategy_changes = sum(
                1 for previous, current in pairwise(rows) if previous.mode != current.mode
            )
            timeline = self._lift_timeline(rows)
            planned_kwh = max(
                0.0,
                rows[-1].expected_energy_kwh - rows[0].expected_energy_kwh,
            )
            energy_kwh = max(0.0, end.cum_energy_kwh - start.cum_energy_kwh)
            delta_target = energy_kwh - planned_kwh
            # Compliance is a per-cue outcome, not a per-frame average. Each cue
            # is attributed to the lap whose onset frame raised it; averaging the
            # running stint figure would make a late missed cue drag every earlier
            # lap down with it.
            cue_results = [row.cue_obeyed for row in rows if row.cue_obeyed is not None]
            cues_answered = sum(1 for result in cue_results if result)
            cues_issued = sum(1 for row in rows if row.cue_issued)
            cues_evaluated = len(cue_results)
            compliance = (
                100.0 * cues_answered / cues_evaluated if cues_evaluated else None
            )
            complete = distance >= 0.85 * LAP_LENGTH_M
            summaries.append(
                LapSummary(
                    lap=lap,
                    duration_s=max(0.0, duration),
                    energy_kwh=energy_kwh,
                    lift_duty_pct=100.0 * lift_frames / len(rows),
                    min_voltage_v=min(row.voltage_v for row in rows),
                    min_soc_pct=min(row.soc_pct for row in rows),
                    average_speed_kmh=(
                        3.6 * distance / duration if duration > 0.5 else 0.0
                    ),
                    cue_transitions=transitions,
                    complete=complete,
                    soc_used_pct=max(0.0, start.soc_pct - end.soc_pct),
                    average_power_kw=(
                        sum(power_values) / len(power_values) if power_values else 0.0
                    ),
                    peak_power_kw=max((row.power_kw for row in rows), default=0.0),
                    lift_events=len(timeline),
                    brake_events=brake_events,
                    strategy_changes=strategy_changes,
                    compliance_pct=compliance,
                    cues_issued=cues_issued,
                    cues_evaluated=cues_evaluated,
                    cues_answered=cues_answered,
                    delta_target_kwh=delta_target,
                    status=self._status(complete, delta_target, compliance if compliance is not None else 100.0),
                    lift_timeline=tuple(timeline),
                )
            )
        return summaries

    # ------------------------------------------------------------------ internals
    @staticmethod
    def _status(complete: bool, delta_kwh: float, compliance_pct: float) -> str:
        """Lap verdict.

        Green is "at or better than plan": finishing under the energy target is
        the outcome the strategy wants, not an error. Amber is a small
        overspend; red is an overspend that needs correction (or a driver who
        is ignoring the cues).
        """
        if not complete:
            return "PARTIAL"
        if compliance_pct < 60.0:
            return "RED"
        if delta_kwh > YELLOW_BAND_KWH:
            return "RED"
        if delta_kwh > GREEN_BAND_KWH:
            return "YELLOW"
        return "GREEN"

    @staticmethod
    def _lift_timeline(rows: list[LapSample]) -> list[dict[str, Any]]:
        """Classify every issued cue by when the driver actually lifted."""
        events: list[dict[str, Any]] = []
        for index, row in enumerate(rows):
            if not row.lift_cue:
                continue
            if index > 0 and rows[index - 1].lift_cue:
                continue
            planned = row.lift_distance_m
            actual: float | None = None
            response_time_s: float | None = None

            if row.throttle_pct < 5.0:
                # Already coasting when the cue arrived.
                actual = row.dist_to_next_brake_m
                response_time_s = 0.0
            else:
                reference = row.throttle_pct
                for cursor in range(index, len(rows)):
                    later = rows[cursor]
                    if later.time_s - row.time_s > RESPONSE_HORIZON_S:
                        break
                    if later.throttle_pct < 5.0 or later.throttle_pct <= reference - 30.0:
                        actual = later.dist_to_next_brake_m
                        response_time_s = later.time_s - row.time_s
                        break

            if actual is None:
                kind = "MISSED"
                offset = None
            else:
                offset = actual - planned
                if offset > LIFT_TOLERANCE_M:
                    kind = "EARLY"
                elif offset < -LIFT_TOLERANCE_M:
                    kind = "LATE"
                else:
                    kind = "ON_PLAN"

            events.append(
                {
                    "index": index,
                    "timeS": round(row.time_s, 2),
                    "lapDistanceM": round(row.lap_distance_m, 1),
                    "plannedM": round(planned, 1),
                    "actualM": None if actual is None else round(actual, 1),
                    "offsetM": None if offset is None else round(offset, 1),
                    "responseS": None if response_time_s is None else round(response_time_s, 2),
                    "kind": kind,
                }
            )
        return events
