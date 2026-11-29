"""The strategy engine: the single entry point for every consumer.

Composition order is fixed and intentional:

    telemetry -> filter -> predictor -> budget -> planner -> driver state -> decision

Each stage is a replaceable object held by the engine. The UI, the replay
system and the BC Hacks adapter all talk to this class and nothing below it.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from .control.driver_state import DriverStatePolicy, DriverStateResolver
from .control.energy_governor import EnergyGovernor, GovernorConfig
from .control.explanation import build_explanation, confidence_reason
from .control.lap_learning import LapLearner, LearningConfig
from .core.constants import (
    BRAKE_CUE_LEAD_M,
    CONTROL_PERIOD_S,
    DC_POWER_LIMIT_KW,
    LAP_LENGTH_M,
    MIN_FINISH_SOC_PCT,
    PACK_CUTOFF_VOLTAGE_V,
)
from .core.types import (
    StrategyDecision,
    StrategyMode,
    TelemetrySample,
    TrackSample,
)
from .energy.budget import BudgetPolicy, EnergyBudgetManager
from .energy.predictor import LinearEnergyPredictor, PredictorConfig
from .energy.voltage_model import VoltageConfig, VoltageModel
from .input.telemetry_filter import FilterConfig, TelemetryFilter
from .planning.lift_planner import LiftPlanner, PlannerConfig

STRATEGY_VERSION = "1.3.0"

#: Fields the strategy cannot reason without. A packet missing one of these is
#: degraded; a packet whose value is not a finite number is a fault.
REQUIRED_TELEMETRY_FIELDS = (
    "speed_kmh",
    "brake_pct",
    "soc_pct",
    "bus_voltage_v",
    "bus_current_a",
    "lap_distance_m",
)
REQUIRED_TRACK_FIELDS = (
    "dist_to_next_brake_m",
    "corner_radius_m",
    "braking_zone",
    "ref_speed_kmh",
)


@dataclass(frozen=True, slots=True)
class StrategyConfig:
    """Complete, serialisable strategy tuning surface."""

    filter: FilterConfig = FilterConfig()
    predictor: PredictorConfig = PredictorConfig()
    budget: BudgetPolicy = BudgetPolicy()
    planner: PlannerConfig = PlannerConfig()
    governor: GovernorConfig = GovernorConfig()
    driver: DriverStatePolicy = DriverStatePolicy()
    learning: LearningConfig = LearningConfig()
    voltage: VoltageConfig = VoltageConfig()
    control_period_s: float = CONTROL_PERIOD_S


class StrategyEngine:
    """Stateful lift-and-coast controller.

    One instance represents one stint. Call :meth:`reset` between runs; the
    BC Hacks harness reloads the submission module per scenario, which resets
    the instance naturally.
    """

    def __init__(self, config: StrategyConfig | None = None) -> None:
        self._config = config or StrategyConfig()
        self._filter = TelemetryFilter(self._config.filter)
        self._predictor = LinearEnergyPredictor(self._config.predictor)
        self._budget = EnergyBudgetManager(self._config.budget)
        self._planner = LiftPlanner(self._config.planner)
        self._governor = EnergyGovernor(self._config.governor)
        self._learner = LapLearner(self._config.learning)
        self._voltage = VoltageModel(self._config.voltage)
        self._driver = DriverStateResolver(self._config.driver)
        self._last_time_s: float | None = None
        self._last_lap = 0

    @property
    def config(self) -> StrategyConfig:
        return self._config

    def reset(self) -> None:
        """Clear all stint state. Equivalent to a pit reset between runs."""
        self._filter.reset()
        self._predictor.reset()
        self._budget.reset()
        self._planner.reset()
        self._governor.reset()
        self._learner.reset()
        self._voltage.reset()
        self._last_time_s = None
        self._last_lap = 0

    def step(
        self,
        telemetry: Mapping[str, Any],
        track: Mapping[str, Any],
    ) -> StrategyDecision:
        status, fault_reason = diagnose_inputs(telemetry, track)
        sample = TelemetrySample.from_payload(telemetry)
        track_sample = TrackSample.from_payload(track)
        self._guard_against_new_stint(sample)

        filtered = self._filter.update(sample)
        prediction = self._predictor.predict(sample)
        budget = self._budget.evaluate(sample, prediction)
        # The pack's measured sag is folded in before the critical verdict so a
        # stint that is about to dip under the voltage floor is treated exactly
        # like one that is about to run out of charge.
        self._voltage.update(sample)
        voltage = self._voltage.project(sample, prediction.projected_finish_soc_pct)

        # A projection that lands under the rules-mandated reserve is just as
        # critical as a low pack right now: waiting until the SoC actually
        # reaches the floor leaves no distance in which to recover.
        critical = (
            sample.soc_pct <= self._config.driver.critical_soc_pct
            or filtered.voltage_v <= self._config.driver.critical_voltage_v
            or prediction.projected_finish_soc_pct < budget.reserve_floor_pct
            or voltage.critical
        )
        # The governor turns actual-vs-expected energy into how far before the
        # next braking zone the driver should lift. It is updated after the
        # budget so it sees the same allowance the cue is judged against.
        governor = self._governor.update(
            time_s=sample.time_s,
            cum_energy_kwh=sample.cum_energy_kwh,
            allowed_energy_kwh=budget.allowed_energy_kwh,
            learned_bias_m=self._learner.bias_m,
        )
        # The learner closes its books at the lap boundary and uses this cycle's
        # governor confidence, so its new bias is applied from the next packet.
        learning = self._learner.update(
            sample=sample,
            budget=budget,
            governor_confidence_pct=governor.confidence_pct,
        )
        plan = self._planner.evaluate(
            sample=sample,
            track=track_sample,
            budget=budget,
            prediction=prediction,
            critical=critical,
            lift_distance_m=governor.lift_distance_m,
            voltage_pressure_pp=voltage.pressure_pp,
            voltage_shortfall_v=voltage.shortfall_v,
        )

        # The curb/brake lamp has its own meaning: it is only red when the
        # driver must actually be on the brakes, not when the strategy is saving.
        brake_required = self._brake_required(sample, track_sample)
        # The sequence the driver is shown, in order: push -> lift -> brake ->
        # corner. The brake owns the corner once it is called and the lift only
        # exists before it (the planner hands over at `BRAKE_CUE_LEAD_M`), so
        # the wheel can never print BRAKE without a LIFT ahead of it.
        if brake_required:
            drive_phase = "BRAKE"
        elif plan.lift_active:
            drive_phase = "LIFT"
        elif track_sample.braking_zone or (
            0.0
            < track_sample.corner_radius_m
            < self._config.planner.min_corner_radius_m
        ):
            drive_phase = "CORNER"
        else:
            drive_phase = "PUSH"
        driver_lift = plan.lift_active and not brake_required

        if critical:
            mode = StrategyMode.ENERGY_CRITICAL
        elif plan.lift_active:
            mode = StrategyMode.LIFT_COAST
        else:
            mode = StrategyMode.PUSH

        driver_state = self._driver.resolve(
            mode=mode,
            sample=sample,
            filtered=filtered,
            prediction=prediction,
            budget=budget,
            brake_required=brake_required,
        )

        total_laps = max(1, sample.total_laps)
        stint_distance_m = max(1.0, total_laps * LAP_LENGTH_M)
        energy_per_lap_kwh = budget.budget_total_kwh / total_laps
        energy_per_metre_kwh = budget.budget_total_kwh / stint_distance_m
        used_kwh = max(0.0, budget.allowed_energy_kwh + budget.deviation_kwh)
        remaining_budget_kwh = max(0.0, budget.budget_total_kwh - used_kwh)
        can_finish = prediction.projected_finish_soc_pct >= budget.reserve_floor_pct
        average_pace_kmh = (
            3.6 * sample.total_distance_m / sample.time_s if sample.time_s > 1.0 else 0.0
        )
        if critical or not can_finish:
            finish_verdict = "CRITICAL"
        elif prediction.projected_finish_soc_pct < budget.target_finish_soc_pct:
            finish_verdict = "SAVE"
        elif budget.deviation_kwh < -0.02 or prediction.projected_finish_soc_pct > budget.target_finish_soc_pct + 3.0:
            finish_verdict = "PUSH"
        else:
            finish_verdict = "HOLD"

        explanation = build_explanation(
            mode=mode,
            critical=critical,
            brake_required=brake_required,
            deviation_kwh=governor.deviation_kwh,
            projected_finish_soc_pct=prediction.projected_finish_soc_pct,
            target_finish_soc_pct=budget.target_finish_soc_pct,
            lift_distance_m=plan.lift_distance_m,
            learned_bias_m=learning.bias_m,
            learned_adjustment_m=learning.adjustment_m,
            lap_delta_kwh=learning.lap_deviation_kwh,
            streak=learning.streak,
            energy_per_metre_kwh=energy_per_metre_kwh,
            speed_kmh=sample.speed_kmh,
            dist_to_brake_m=track_sample.dist_to_next_brake_m,
            voltage_v=filtered.voltage_v,
            critical_voltage_v=self._config.driver.critical_voltage_v,
            soc_pct=sample.soc_pct,
            reserve_floor_pct=budget.reserve_floor_pct,
        )
        # The brake lamp outranks the energy cue, so its reason must too: a
        # driver reading "save mode armed" while the lamp says BRAKE learns to
        # distrust the system.
        plan_reason = explanation.cause if brake_required else plan.reason

        blended_confidence = 0.6 * learning.confidence_pct + 0.4 * governor.confidence_pct
        lap_spread = 0.0
        if len(learning.history) >= 2:
            deltas = [record.deviation_kwh for record in learning.history]
            mean = sum(deltas) / len(deltas)
            lap_spread = (sum((value - mean) ** 2 for value in deltas) / len(deltas)) ** 0.5
        reason = confidence_reason(
            learning_confidence_pct=learning.confidence_pct,
            governor_confidence_pct=governor.confidence_pct,
            voltage_jitter_v=learning.voltage_jitter_v,
            lap_spread_kwh=lap_spread,
            laps_observed=len(learning.history),
        )

        self._last_lap = sample.lap
        return StrategyDecision(
            # A fault never raises and never guesses: the cue is dropped, so a
            # dead sensor cannot masquerade as a confident "no lift needed".
            lift_cue=plan.lift_active and status != "fault",
            status=status,
            fault_reason=fault_reason,
            mode=mode,
            driver_state=driver_state,
            reason=plan_reason,
            projected_finish_soc_pct=prediction.projected_finish_soc_pct,
            budget_deviation_kwh=budget.deviation_kwh,
            budget_status=budget.status,
            save_required=plan.save_required,
            in_lift_window=plan.in_window,
            filtered_voltage_v=filtered.voltage_v,
            lift_distance_m=plan.lift_distance_m,
            remaining_lift_m=plan.remaining_lift_m,
            energy_deficit_kwh=governor.deviation_kwh,
            expected_energy_kwh=governor.expected_energy_kwh,
            confidence_pct=blended_confidence,
            brake_cue=brake_required,
            drive_phase=drive_phase,
            driver_lift=driver_lift,
            lift_lead_m=plan.lift_point_m,
            dist_to_lift_point_m=plan.dist_to_lift_point_m,
            learned_bias_m=learning.bias_m,
            lap_planned_kwh=learning.lap_planned_kwh,
            lap_actual_kwh=learning.lap_actual_kwh,
            lap_delta_kwh=learning.lap_deviation_kwh,
            learning_streak=learning.streak,
            learning_status=learning.last_lap_status,
            learning_adjustment_m=learning.adjustment_m,
            learning_confidence_pct=learning.confidence_pct,
            explain_cause=explanation.cause,
            explain_action=explanation.action,
            expected_recovery_kwh=explanation.expected_recovery_kwh,
            expected_time_loss_s=explanation.expected_time_loss_s,
            confidence_reason=reason,
            energy_per_lap_kwh=energy_per_lap_kwh,
            remaining_budget_kwh=remaining_budget_kwh,
            can_finish=can_finish,
            finish_verdict=finish_verdict,
            average_pace_kmh=average_pace_kmh,
            projected_min_voltage_v=voltage.projected_min_voltage_v,
            voltage_margin_v=voltage.margin_v,
            pack_resistance_ohm=voltage.resistance_ohm,
            voltage_pressure_pp=voltage.pressure_pp,
        )

    def _brake_required(self, sample: TelemetrySample, track: TrackSample) -> bool:
        """True when the driver must be braking now.

        Three conditions, all from the incoming packets:
          * they are inside a braking zone and still above the reference speed;
          * they are within the last `BRAKE_CUE_LEAD_M` before the zone at speed;
          * and they are not already braking (the lamp tells them what to do,
            it does not repeat what they are doing).
        """
        if sample.brake_pct >= 2.0:
            return False
        in_zone_over_speed = track.braking_zone == 1 and sample.speed_kmh > (
            track.ref_speed_kmh + 3.0
        )
        approaching_fast = (
            0.0 < track.dist_to_next_brake_m <= BRAKE_CUE_LEAD_M
            and sample.speed_kmh > 50.0
            and track.ref_speed_kmh < sample.speed_kmh - 5.0
        )
        return in_zone_over_speed or approaching_fast

    def step_payload(
        self, telemetry: Mapping[str, Any], track: Mapping[str, Any]
    ) -> dict[str, int]:
        """BC Hacks compatible output: ``{"lift_cue": 0 | 1}``."""
        return self.step(telemetry, track).to_payload()

    def describe_config(self) -> dict[str, Any]:
        """Tuning surface for the engineering dashboard ("why" panel)."""
        planner = self._config.planner
        budget = self._config.budget
        return {
            "version": STRATEGY_VERSION,
            "controlPeriodS": self._config.control_period_s,
            "targetFinishSocPct": budget.target_finish_soc_pct,
            "reserveFloorPct": budget.reserve_floor_pct,
            "approachWindowM": [planner.approach_min_m, planner.approach_max_m],
            "criticalApproachWindowM": [
                planner.critical_approach_min_m,
                planner.critical_approach_max_m,
            ],
            "minCueSpeedKmh": planner.min_speed_kmh,
            "minCornerRadiusM": planner.min_corner_radius_m,
            "saveEnterPressurePct": planner.save_enter_pressure_pct,
            "saveExitPressurePct": planner.save_exit_pressure_pct,
            "criticalSocPct": self._config.driver.critical_soc_pct,
            "criticalVoltageV": self._config.driver.critical_voltage_v,
            "filterAlpha": self._config.filter.alpha,
            # The planner owns the lift point now. Report the window and base it
            # actually publishes, not the governor's informational band, so the
            # dashboard's "m vs base" explanation names the real lift point.
            "liftBandM": [planner.approach_min_m, planner.approach_max_m],
            "baseLiftM": planner.cue_base_m,
            "cuePulsePeriodsS": [
                self._config.driver.yellow_period_s,
                self._config.driver.red_period_s,
            ],
            "learning": {
                "toleranceKwh": self._config.learning.tolerance_kwh,
                "baseStepM": self._config.learning.base_step_m,
                "escalation": self._config.learning.escalation,
                "maxBiasM": self._config.learning.max_bias_m,
                "confidenceLaps": self._config.learning.confidence_laps,
            },
            "governor": {
                "deadbandKwh": self._config.governor.deadband_kwh,
                "smoothingAlpha": self._config.governor.smoothing_alpha,
                "gainMPerKwh": self._config.governor.gain_m_per_kwh,
                "maxAdjustM": self._config.governor.max_adjust_m,
                "slewMPerS": self._config.governor.slew_m_per_s,
                "maturityS": self._config.governor.maturity_s,
            },
            "limits": {
                "minFinishSocPct": MIN_FINISH_SOC_PCT,
                "cutoffVoltageV": PACK_CUTOFF_VOLTAGE_V,
                "maxDcPowerKw": DC_POWER_LIMIT_KW,
            },
        }

    # ------------------------------------------------------------------ internals
    def _guard_against_new_stint(self, sample: TelemetrySample) -> None:
        """Detect a dataset restart and clear state instead of carrying it over.

        The BC Hacks harness reloads the module between scenarios, but the
        backend replays many sessions with one process. A time or lap reset is
        an unambiguous signal that this is a new stint.
        """
        restart = self._last_time_s is not None and (
            sample.time_s + 1e-6 < self._last_time_s or sample.lap < self._last_lap
        )
        if restart:
            self.reset()
        self._last_time_s = sample.time_s


def diagnose_inputs(
    telemetry: Mapping[str, Any], track: Mapping[str, Any]
) -> tuple[str, str]:
    """Classify the incoming packet: ``ok``, ``degraded`` or ``fault``.

    ``fault`` means a value the strategy needs is present but unusable (NaN,
    inf, a string where a number belongs) - exactly the case that used to be
    silently swallowed into a zero cue. ``degraded`` means something is missing
    or implausible but the rest of the packet is still trustworthy. Both keep
    ``step()`` from raising, and both are visible to the driver.
    """
    faults: list[str] = []
    problems: list[str] = []
    for key in REQUIRED_TELEMETRY_FIELDS:
        if key not in telemetry:
            problems.append(f"telemetry.{key} missing")
            continue
        raw = telemetry.get(key)
        try:
            value = float(raw)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            faults.append(f"telemetry.{key} is not a number ({raw!r})")
            continue
        if not math.isfinite(value):
            faults.append(f"telemetry.{key} is not finite ({value!r})")
    for key in REQUIRED_TRACK_FIELDS:
        if key not in track:
            problems.append(f"track.{key} missing")
    lap_raw = telemetry.get("lap", 1)
    try:
        lap = int(round(float(lap_raw)))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        lap = -1
    if lap != -1 and not 1 <= lap <= 50:
        problems.append(f"implausible lap {lap}")
    if faults:
        return "fault", "; ".join(faults)
    if problems:
        return "degraded", "; ".join(problems)
    return "ok", ""


def build_default_engine() -> StrategyEngine:
    return StrategyEngine()
