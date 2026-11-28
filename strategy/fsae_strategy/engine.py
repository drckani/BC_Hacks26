"""The strategy engine: the single entry point for every consumer.

Composition order is fixed and intentional:

    telemetry -> filter -> predictor -> budget -> planner -> driver state -> decision

Each stage is a replaceable object held by the engine. The UI, the replay
system and the BC Hacks adapter all talk to this class and nothing below it.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from .control.driver_state import DriverStatePolicy, DriverStateResolver
from .control.energy_governor import EnergyGovernor, GovernorConfig
from .core.constants import (
    CONTROL_PERIOD_S,
    DC_POWER_LIMIT_KW,
    MIN_FINISH_SOC_PCT,
    PACK_CUTOFF_VOLTAGE_V,
)
from .core.types import (
    BudgetStatus,
    StrategyDecision,
    StrategyMode,
    TelemetrySample,
    TrackSample,
)
from .energy.budget import BudgetPolicy, EnergyBudgetManager
from .energy.predictor import LinearEnergyPredictor, PredictorConfig
from .input.telemetry_filter import FilterConfig, TelemetryFilter
from .planning.lift_planner import LiftPlanner, PlannerConfig

STRATEGY_VERSION = "1.0.0"


@dataclass(frozen=True, slots=True)
class StrategyConfig:
    """Complete, serialisable strategy tuning surface."""

    filter: FilterConfig = FilterConfig()
    predictor: PredictorConfig = PredictorConfig()
    budget: BudgetPolicy = BudgetPolicy()
    planner: PlannerConfig = PlannerConfig()
    governor: GovernorConfig = GovernorConfig()
    driver: DriverStatePolicy = DriverStatePolicy()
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
        self._last_time_s = None
        self._last_lap = 0

    def step(
        self,
        telemetry: Mapping[str, Any],
        track: Mapping[str, Any],
    ) -> StrategyDecision:
        sample = TelemetrySample.from_payload(telemetry)
        track_sample = TrackSample.from_payload(track)
        self._guard_against_new_stint(sample)

        filtered = self._filter.update(sample)
        prediction = self._predictor.predict(sample)
        budget = self._budget.evaluate(sample, prediction)

        critical = (
            sample.soc_pct <= self._config.driver.critical_soc_pct
            or filtered.voltage_v <= self._config.driver.critical_voltage_v
        )
        # The governor turns actual-vs-expected energy into how far before the
        # next braking zone the driver should lift. It is updated after the
        # budget so it sees the same allowance the cue is judged against.
        governor = self._governor.update(
            time_s=sample.time_s,
            cum_energy_kwh=sample.cum_energy_kwh,
            allowed_energy_kwh=budget.allowed_energy_kwh,
        )
        plan = self._planner.evaluate(
            sample=sample,
            track=track_sample,
            budget=budget,
            prediction=prediction,
            critical=critical,
            lift_distance_m=governor.lift_distance_m,
        )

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
        )
        self._last_lap = sample.lap
        return StrategyDecision(
            lift_cue=plan.lift_active,
            mode=mode,
            driver_state=driver_state,
            reason=plan.reason,
            projected_finish_soc_pct=prediction.projected_finish_soc_pct,
            budget_deviation_kwh=budget.deviation_kwh,
            budget_status=budget.status
            if budget.status is not BudgetStatus.ON_TARGET
            else BudgetStatus.ON_TARGET,
            save_required=plan.save_required,
            in_lift_window=plan.in_window,
            filtered_voltage_v=filtered.voltage_v,
            lift_distance_m=plan.lift_distance_m,
            remaining_lift_m=plan.remaining_lift_m,
            energy_deficit_kwh=governor.deviation_kwh,
            expected_energy_kwh=governor.expected_energy_kwh,
            confidence_pct=governor.confidence_pct,
        )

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
            "liftBandM": [
                self._config.governor.min_lift_m,
                max(self._config.governor.max_lift_m, self._config.planner.critical_approach_max_m),
            ],
            "baseLiftM": self._config.governor.base_lift_m,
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


def build_default_engine() -> StrategyEngine:
    return StrategyEngine()
