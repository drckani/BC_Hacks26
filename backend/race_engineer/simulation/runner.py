"""Replay assembly.

Runs the strategy engine as a closed loop over a dataset and produces a single
frame stream that both interfaces consume. Also runs the unmanaged baseline so
the dashboard can show "what would have happened", which is the fastest way to
explain a strategy decision to a judge.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from fsae_strategy import (
    CONTROL_RATE_HZ,
    MIN_FINISH_SOC_PCT,
    PACK_CAPACITY_KWH,
    STRATEGY_VERSION,
    TARGET_FINISH_SOC_PCT,
    LapAnalyzer,
    LapSample,
    StrategyDecision,
    StrategyEngine,
    TrackModel,
)
from fsae_strategy.core.constants import GRAVITY_M_S2

from ..datasets import SESSION_DEFINITIONS, TelemetryDataset
from .plant import CircuitPlant

EngineFactory = Callable[[], StrategyEngine]

#: Bumped whenever the replay wire format gains fields a client must read. The
#: cockpit compares it against its own constant, so a backend left running from
#: an older commit is reported as a version mismatch instead of a render fault.
REPLAY_SCHEMA = 4


@dataclass(frozen=True, slots=True)
class ReplayBundle:
    session: dict[str, Any]
    frames: list[dict[str, Any]]
    laps: list[dict[str, Any]]
    summary: dict[str, Any]
    track: dict[str, Any]
    strategy: dict[str, Any]


def _round(value: float, digits: int = 3) -> float:
    return round(float(value), digits)


def _finite(value: float, digits: int = 2) -> float:
    """Round a float for the wire, mapping NaN/inf to zero.

    A replay frame is JSON; a non-finite number would serialise as ``NaN`` and
    break the client parser. Telemetry-derived values (curvature, acceleration)
    can legitimately be undefined at standstill, so they are neutralised here
    rather than at every call site.
    """
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    return round(number, digits) if math.isfinite(number) else 0.0


class ReplayRunner:
    """Closed-loop replay builder."""

    def __init__(self, engine_factory: EngineFactory = StrategyEngine) -> None:
        self._engine_factory = engine_factory
        self._analyzer = LapAnalyzer()

    def run(self, dataset: TelemetryDataset, track: TrackModel) -> ReplayBundle:
        engine = self._engine_factory()
        frames = self._simulate(dataset, track, engine=engine)
        baseline = self._simulate(dataset, track, engine=None)
        self._attach_baseline(frames, baseline)
        self._annotate_compliance(frames)
        self._annotate_corners(frames, track)

        lap_samples = [
            LapSample(
                lap=frame["lap"],
                time_s=frame["timeS"],
                lap_distance_m=frame["lapDistanceM"],
                cum_energy_kwh=frame["cumEnergyKwh"],
                soc_pct=frame["socPct"],
                voltage_v=frame["voltageV"],
                speed_kmh=frame["speedKmh"],
                lift_cue=frame["liftCue"] == 1,
                throttle_pct=frame["throttlePct"],
                brake_pct=frame["brakePct"],
                power_kw=frame["powerKw"],
                lift_distance_m=frame["liftDistanceM"],
                dist_to_next_brake_m=frame["distToNextBrakeM"],
                expected_energy_kwh=frame["expectedEnergyKwh"],
                compliance_pct=frame["compliancePct"],
                cue_obeyed=(
                    None if frame["cueObeyed"] is None else frame["cueObeyed"] == 1
                ),
                cue_issued=frame["cueIssued"],
                mode=frame["mode"],
            )
            for frame in frames
        ]
        laps = [summary.to_dict() for summary in self._analyzer.analyse(lap_samples)]

        final = frames[-1]
        baseline_final = baseline[-1]
        lift_frames = sum(1 for frame in frames if frame["liftCue"] == 1)
        summary = {
            "lapCount": dataset.lap_count,
            "durationS": _round(final["timeS"], 2),
            "baselineDurationS": _round(baseline_final["timeS"], 2),
            "energyKwh": _round(final["cumEnergyKwh"], 3),
            "baselineEnergyKwh": _round(baseline_final["cumEnergyKwh"], 3),
            "finishSocPct": _round(final["socPct"], 2),
            "baselineFinishSocPct": _round(baseline_final["socPct"], 2),
            "minVoltageV": _round(min(frame["voltageV"] for frame in frames), 2),
            "maxPowerKw": _round(max(frame["powerKw"] for frame in frames), 2),
            "liftDutyPct": _round(100.0 * lift_frames / max(1, len(frames)), 2),
            "cueCount": sum(1 for frame in frames if frame["cueIssued"]),
            "predictedFinishSocPct": _round(final["predictedFinishSocPct"], 2),
            "startSocPct": _round(frames[0]["socPct"], 2),
            "sampleRateHz": CONTROL_RATE_HZ,
            "confidencePct": _round(final["confidencePct"], 1),
            "learningBiasM": _round(final["learnedBiasM"], 1),
            "finishVerdict": final["finishVerdict"],
            "canFinish": bool(final["canFinish"]),
            "averagePaceKmh": _round(final["averagePaceKmh"], 2),
            "lapStatusCounts": {
                status: sum(1 for lap in laps if lap["status"] == status)
                for status in ("GREEN", "YELLOW", "RED", "PARTIAL")
            },
            "compliancePct": (
                _round(
                    100.0
                    * sum(frame["cueObeyed"] == 1 for frame in frames if frame["cueObeyed"] is not None)
                    / sum(1 for frame in frames if frame["cueObeyed"] is not None),
                    1,
                )
                if any(frame["cueObeyed"] is not None for frame in frames)
                else None
            ),
            "cuesEvaluated": sum(1 for frame in frames if frame["cueObeyed"] is not None),
            "cuesAnswered": sum(1 for frame in frames if frame["cueObeyed"] == 1),
            "cuesIssued": sum(1 for frame in frames if frame["cueIssued"]),
        }

        return ReplayBundle(
            session=self._session_payload(dataset, frames, baseline_final, track=track),
            frames=frames,
            laps=laps,
            summary=summary,
            track=track.snapshot.to_payload(),
            strategy=engine.describe_config(),
        )

    # ------------------------------------------------------------------ simulation
    def _simulate(
        self,
        dataset: TelemetryDataset,
        track: TrackModel,
        *,
        engine: StrategyEngine | None,
    ) -> list[dict[str, Any]]:
        frame = dataset.frame
        plant = CircuitPlant(ir_scale=dataset.definition.ir_scale)
        first = frame.iloc[0]
        plant.reset(soc_pct=float(first["soc_pct"]), speed_kmh=float(first["speed_kmh"]))

        frames: list[dict[str, Any]] = []
        elapsed_s = 0.0
        previous_energy_kwh = float(first["cum_energy_kwh"])
        state = plant.update(
            ref_speed_kmh=float(first["speed_kmh"]),
            ref_power_kw=0.0,
            ref_energy_delta_kwh=0.0,
            measured_current_a=float(first["bus_current_a"]),
            throttle_pct=0.0,
            brake_pct=0.0,
            grade_pct=0.0,
            lift_cue=False,
            dt_s=0.0,
        )

        for index, row in enumerate(frame.itertuples(index=False)):
            lap_distance_m = float(row.lap_distance_m)
            track_sample = track.sample_at(lap_distance_m)
            speed_kmh = float(row.speed_kmh)
            throttle_pct = float(row.throttle_pct)
            brake_pct = float(row.brake_pct)
            total_distance_m = float(row.total_distance_m)
            lap = int(row.lap)

            decision: StrategyDecision | None = None
            if engine is not None:
                # The harness feeds the strategy the voltage implied by the
                # *measured* pack current, while the recorded trace keeps the
                # voltage implied by the requested power. Reproduce the input
                # side exactly or the cue pattern drifts from the score.
                strategy_voltage_v = max(
                    350.0,
                    plant.pack.ocv(state.soc_pct)
                    - abs(float(row.bus_current_a)) * plant.pack.internal_resistance_ohm,
                )
                telemetry = {
                    "time_s": round(elapsed_s, 2),
                    "lap": lap,
                    "lap_distance_m": lap_distance_m,
                    "total_distance_m": total_distance_m,
                    "speed_kmh": round(state.speed_kmh, 2),
                    "throttle_pct": throttle_pct,
                    "brake_pct": brake_pct,
                    "bus_voltage_v": round(strategy_voltage_v, 2),
                    "bus_current_a": round(state.bus_current_a, 2),
                    "soc_pct": round(state.soc_pct, 3),
                    "cum_energy_kwh": round(state.cum_energy_kwh, 4),
                    "g_lat": float(row.g_lat),
                    "g_long": float(row.g_long),
                    "total_laps": dataset.lap_count,
                }
                decision = engine.step(telemetry, track_sample.to_payload())

            cue = bool(decision.lift_cue) if decision is not None else False
            speed_before_m_s = state.speed_kmh / 3.6
            # The harness integrates the recorded per-sample energy delta
            # (including regen) and adds only the catch-up penalty. Passing the
            # delta keeps the replay's kWh and finish SoC equal to the score.
            ref_energy_delta = float(row.cum_energy_kwh) - previous_energy_kwh
            previous_energy_kwh = float(row.cum_energy_kwh)
            state = plant.update(
                ref_speed_kmh=speed_kmh,
                ref_power_kw=float(row.dc_power_kw),
                ref_energy_delta_kwh=ref_energy_delta,
                measured_current_a=float(row.bus_current_a),
                throttle_pct=throttle_pct,
                brake_pct=brake_pct,
                grade_pct=track_sample.grade_pct,
                lift_cue=cue,
                dt_s=0.1,
            )
            elapsed_s += state.elapsed_s
            g_long = 0.0
            if state.elapsed_s > 1e-6:
                g_long = (state.speed_kmh / 3.6 - speed_before_m_s) / state.elapsed_s / GRAVITY_M_S2
            frames.append(
                self._frame(
                    index=index,
                    elapsed_s=elapsed_s,
                    lap=lap,
                    lap_distance_m=lap_distance_m,
                    total_distance_m=total_distance_m,
                    throttle_pct=throttle_pct,
                    brake_pct=brake_pct,
                    state=state,
                    track_sample=track_sample,
                    decision=decision,
                    g_long=g_long,
                    track_length_m=track.length_m,
                    last_lap=dataset.start_lap + dataset.lap_count - 1,
                )
            )
        return frames

    @staticmethod
    def _frame(
        *,
        index: int,
        elapsed_s: float,
        lap: int,
        lap_distance_m: float,
        total_distance_m: float,
        throttle_pct: float,
        brake_pct: float,
        state: Any,
        track_sample: Any,
        decision: StrategyDecision | None,
        g_long: float = 0.0,
        track_length_m: float = 0.0,
        last_lap: int = 1,
    ) -> dict[str, Any]:
        if decision is not None:
            mode = decision.mode.value
            cue = decision.driver_state.cue.value
            cue_label = decision.driver_state.label
            severity = decision.driver_state.severity
            pulse = decision.driver_state.pulse_period_s
            lift_cue = 1 if decision.lift_cue else 0
            reason = decision.reason
            projected = decision.projected_finish_soc_pct
            deviation = decision.budget_deviation_kwh
            budget_status = decision.budget_status.value
            save_required = decision.save_required
            in_window = decision.in_lift_window
            lift_distance = decision.lift_distance_m
            remaining_lift = decision.remaining_lift_m
            deficit = decision.energy_deficit_kwh
            expected = decision.expected_energy_kwh
            confidence = decision.confidence_pct
            brake_cue = 1 if decision.brake_cue else 0
            drive_phase = decision.drive_phase
            driver_lift = 1 if decision.driver_lift else 0
            lift_lead = decision.lift_lead_m
            dist_to_lift_point = decision.dist_to_lift_point_m
            learned_bias = decision.learned_bias_m
            lap_planned = decision.lap_planned_kwh
            lap_actual = decision.lap_actual_kwh
            lap_delta = decision.lap_delta_kwh
            learning_streak = decision.learning_streak
            learning_status = decision.learning_status
            learning_adjustment = decision.learning_adjustment_m
            learning_confidence = decision.learning_confidence_pct
            explain_cause = decision.explain_cause
            explain_action = decision.explain_action
            recovery = decision.expected_recovery_kwh
            time_loss = decision.expected_time_loss_s
            confidence_reason = decision.confidence_reason
            energy_per_lap = decision.energy_per_lap_kwh
            remaining_budget = decision.remaining_budget_kwh
            can_finish = bool(decision.can_finish)
            finish_verdict = decision.finish_verdict
            average_pace = decision.average_pace_kmh
        else:
            mode, cue, cue_label, severity, pulse = "PUSH", "GREEN", "PUSH", 0.0, 0.0
            lift_cue, reason = 0, "baseline - unmanaged"
            projected, deviation = 0.0, 0.0
            budget_status, save_required, in_window = "ON_TARGET", False, False
            lift_distance = remaining_lift = deficit = expected = confidence = 0.0
            brake_cue = 0
            drive_phase, driver_lift = "PUSH", 0
            lift_lead = dist_to_lift_point = 0.0
            learned_bias = lap_planned = lap_actual = lap_delta = 0.0
            learning_streak = 0
            learning_status, learning_adjustment, learning_confidence = "ON_PLAN", 0.0, 0.0
            explain_cause = explain_action = confidence_reason = ""
            recovery = time_loss = energy_per_lap = remaining_budget = 0.0
            can_finish = True
            finish_verdict = "PUSH"
            average_pace = 0.0

        return {
            "index": index,
            "timeS": _round(elapsed_s, 2),
            "lap": lap,
            "lapDistanceM": _round(lap_distance_m, 1),
            "totalDistanceM": _round(total_distance_m, 1),
            "speedKmh": _round(state.speed_kmh, 2),
            "throttlePct": _round(throttle_pct, 1),
            "brakePct": _round(brake_pct, 1),
            "socPct": _round(state.soc_pct, 2),
            "voltageV": _round(state.bus_voltage_v, 2),
            "currentA": _round(state.bus_current_a, 1),
            "powerKw": _round(state.dc_power_kw, 2),
            "powerViKw": _round(
                _round(state.bus_voltage_v, 2) * _round(state.bus_current_a, 1) / 1000.0,
                2,
            ),
            "cumEnergyKwh": _round(state.cum_energy_kwh, 4),
            "predictedFinishSocPct": _round(projected, 2),
            "mode": mode,
            "driverCue": cue,
            "cueLabel": cue_label,
            "cueSeverity": _round(severity, 2),
            "pulsePeriodS": _round(pulse, 2),
            "liftCue": lift_cue,
            "reason": reason,
            "budgetDeviationKwh": _round(deviation, 4),
            "budgetStatus": budget_status,
            "saveRequired": save_required,
            "inLiftWindow": in_window,
            "distToNextBrakeM": _round(track_sample.dist_to_next_brake_m, 1),
            "cornerRadiusM": _round(track_sample.corner_radius_m, 1),
            "brakingZone": int(track_sample.braking_zone),
            "sector": int(track_sample.sector),
            "baselineSocPct": 0.0,
            "baselineEnergyKwh": 0.0,
            "baselineSpeedKmh": 0.0,
            "baselineVoltageV": 0.0,
            "gLat": _finite(
                (state.speed_kmh / 3.6) ** 2 * track_sample.curvature_inv_m / GRAVITY_M_S2
            ),
            "gLong": _finite(g_long),
            "liftDistanceM": _round(lift_distance, 1),
            "remainingLiftM": _round(remaining_lift, 1),
            "energyDeficitKwh": _round(deficit, 4),
            "expectedEnergyKwh": _round(expected, 4),
            "confidencePct": _round(confidence, 1),
            "compliancePct": 100.0,
            "cueObeyed": None,
            "nextBrakeAtM": _round(
                (lap_distance_m + track_sample.dist_to_next_brake_m) % max(1.0, track_length_m), 1
            ),
            "brakeCue": brake_cue,
            "drivePhase": drive_phase,
            "driverLift": driver_lift,
            "liftLeadM": _round(lift_lead, 1),
            "distToLiftPointM": _round(dist_to_lift_point, 1),
            "liftPointOffsetM": 0.0,
            "liftPointLaps": 0,
            "liftPointSettled": False,
            "learnedBiasM": _round(learned_bias, 1),
            "lapPlannedKwh": _round(lap_planned, 4),
            "lapActualKwh": _round(lap_actual, 4),
            "lapDeltaKwh": _round(lap_delta, 4),
            "learningStreak": learning_streak,
            "learningStatus": learning_status,
            "learningAdjustmentM": _round(learning_adjustment, 1),
            "learningConfidencePct": _round(learning_confidence, 1),
            "explainCause": explain_cause,
            "explainAction": explain_action,
            "expectedRecoveryKwh": _round(recovery, 4),
            "expectedTimeLossS": _round(time_loss, 2),
            "confidenceReason": confidence_reason,
            "energyPerLapKwh": _round(energy_per_lap, 4),
            "remainingBudgetKwh": _round(remaining_budget, 4),
            "canFinish": can_finish,
            "finishVerdict": finish_verdict,
            "averagePaceKmh": _round(average_pace, 2),
            # Filled by the corner annotation pass below.
            "cornerIndex": -1,
            "cornerDeltaKwh": 0.0,
            "cornerCompliancePct": 100.0,
            "cornerDistanceM": 0.0,
            "lapsRemaining": max(0, last_lap - lap + 1),
        }

    @staticmethod
    def _annotate_compliance(frames: list[dict[str, Any]]) -> None:
        # A cue is obeyed when the recorded driver actually answers it: the
        # throttle must fall by at least 30 points, or below 5 %, within two
        # seconds of the cue being issued. Mere corner coasting is not credit.
        #
        # The final outcome is stored on the cue's *onset* frame (`cueObeyed`)
        # for lap attribution. Running compliance is updated when the response
        # occurs or the two-second response window expires, never from future
        # frames before the replay cursor reaches that time.
        onset_results: dict[int, bool] = {}
        resolution_results: dict[int, list[bool]] = {}
        for index, frame in enumerate(frames):
            if frame["liftCue"] != 1:
                continue
            if index > 0 and frames[index - 1]["liftCue"] == 1:
                continue
            frame["cueIssued"] = True
            reference = frame["throttlePct"]
            horizon_s = frame["timeS"] + 2.0
            obeyed = False
            cursor = index
            response_index: int | None = None
            while cursor < len(frames) and frames[cursor]["timeS"] <= horizon_s:
                throttle = frames[cursor]["throttlePct"]
                if throttle < 5.0 or throttle <= reference - 30.0:
                    obeyed = True
                    response_index = cursor
                    break
                cursor += 1
            resolution_index = response_index if response_index is not None else cursor
            if resolution_index < len(frames):
                onset_results[index] = obeyed
                resolution_results.setdefault(resolution_index, []).append(obeyed)

        issued = 0
        evaluated = 0
        obeyed_count = 0
        for index, frame in enumerate(frames):
            frame.setdefault("cueIssued", False)
            if frame["liftCue"] == 1 and (index == 0 or frames[index - 1]["liftCue"] != 1):
                issued += 1
            onset_result = onset_results.get(index)
            if onset_result is not None:
                frame["cueObeyed"] = 1 if onset_result else 0
            for result in resolution_results.get(index, []):
                evaluated += 1
                if result:
                    obeyed_count += 1
            frame["cuesIssued"] = issued
            frame["cuesEvaluated"] = evaluated
            frame["cuesAnswered"] = obeyed_count
            frame["compliancePct"] = (
                round(100.0 * obeyed_count / evaluated, 1) if evaluated else None
            )

    @staticmethod
    def _annotate_corners(frames: list[dict[str, Any]], track: TrackModel) -> None:
        """Stamp each frame with the last completed corner's energy delta.

        The comparison is exact within the data we have: actual energy is the
        change in cumulative kWh across the corner distance, planned energy is
        the change in the governor's cumulative allowance over the same frames.
        Nothing is modelled or estimated here.
        """
        corners = list(track.snapshot.corners)
        if not corners:
            return

        lap_start = 0
        while lap_start < len(frames):
            lap = frames[lap_start]["lap"]
            lap_end = lap_start
            while lap_end + 1 < len(frames) and frames[lap_end + 1]["lap"] == lap:
                lap_end += 1
            rows = frames[lap_start : lap_end + 1]
            completed: list[tuple[float, float, float, int, float]] = []
            for index, corner in enumerate(corners):
                inside = [
                    row
                    for row in rows
                    if corner["startM"] <= row["lapDistanceM"] <= corner["endM"]
                ]
                if len(inside) < 3:
                    continue
                actual = inside[-1]["cumEnergyKwh"] - inside[0]["cumEnergyKwh"]
                planned = inside[-1]["expectedEnergyKwh"] - inside[0]["expectedEnergyKwh"]
                delta = actual - planned
                compliance = (
                    max(0.0, min(150.0, 100.0 * planned / actual))
                    if actual > 1e-6
                    else 100.0
                )
                completed.append(
                    (corner["endM"], delta, compliance, index, inside[-1]["timeS"])
                )

            for row in rows:
                best: tuple[float, float, float, int, float] | None = None
                for entry in completed:
                    if row["lapDistanceM"] >= entry[0]:
                        best = entry
                if best is None:
                    continue
                row["cornerIndex"] = best[3]
                row["cornerDeltaKwh"] = _round(best[1], 4)
                row["cornerCompliancePct"] = _round(best[2], 1)
                row["cornerDistanceM"] = _round(row["lapDistanceM"] - best[0], 1)
            lap_start = lap_end + 1

    @staticmethod
    def _attach_baseline(
        frames: list[dict[str, Any]], baseline: list[dict[str, Any]]
    ) -> None:
        for frame, base in zip(frames, baseline, strict=True):
            frame["baselineSocPct"] = base["socPct"]
            frame["baselineEnergyKwh"] = base["cumEnergyKwh"]
            frame["baselineSpeedKmh"] = base["speedKmh"]
            frame["baselineVoltageV"] = base["voltageV"]

    @staticmethod
    def _session_payload(
        dataset: TelemetryDataset,
        frames: list[dict[str, Any]],
        baseline_final: dict[str, Any],
        *,
        track: TrackModel,
    ) -> dict[str, Any]:
        definition = dataset.definition
        start_soc_pct = dataset.start_soc_pct
        # The stint's usable energy ends on the same planned reserve the budget
        # manager uses, not on the 2 % rule floor. The dashboard bar, lap budget
        # and "remaining" figures then describe the plan the strategy executes.
        usable_kwh = (
            max(0.0, start_soc_pct - TARGET_FINISH_SOC_PCT) / 100.0 * PACK_CAPACITY_KWH
        )
        budget = {
            "capacityKwh": PACK_CAPACITY_KWH,
            "usableKwh": _round(usable_kwh, 3),
            "targetFinishKwh": _round(TARGET_FINISH_SOC_PCT / 100.0 * PACK_CAPACITY_KWH, 3),
            "lapBudgetKwh": _round(usable_kwh / max(1, dataset.lap_count), 3),
            "targetFinishSocPct": TARGET_FINISH_SOC_PCT,
            "reserveFloorPct": MIN_FINISH_SOC_PCT,
            "startSocPct": _round(start_soc_pct, 2),
            "trackLengthM": _round(track.length_m, 1),
        }
        return {
            "id": definition.id,
            "label": definition.label,
            "description": definition.description,
            "kind": definition.kind,
            "datasetFile": definition.filename,
            "lapCount": dataset.lap_count,
            "startLap": dataset.start_lap,
            "sampleCount": dataset.sample_count,
            "sampleRateHz": CONTROL_RATE_HZ,
            "durationS": _round(frames[-1]["timeS"], 2),
            "baselineDurationS": _round(baseline_final["timeS"], 2),
            "budget": budget,
        }


def strategy_descriptor() -> dict[str, Any]:
    """Static description of the strategy module for the UI's "why" panel."""
    engine = StrategyEngine()
    descriptor = engine.describe_config()
    descriptor["version"] = STRATEGY_VERSION
    descriptor["availableSessions"] = [
        {"id": definition.id, "label": definition.label}
        for definition in SESSION_DEFINITIONS
    ]
    return descriptor
