"""Typed contracts shared across the strategy engine.

Everything crossing a module boundary is a frozen dataclass defined here. This
keeps modules independently testable and lets the backend/UI consume strategy
output without importing strategy internals.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Any


def _as_float(payload: Mapping[str, Any], key: str, default: float = 0.0) -> float:
    """Parse a numeric field defensively.

    Telemetry can contain NaN, strings or be missing entirely (sensor dropouts,
    malformed CSV rows). The engine must never crash on a bad packet, so every
    read falls back to a sane default.
    """
    raw = payload.get(key, default)
    try:
        value = float(raw)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default
    return value if math.isfinite(value) else default


def _as_int(payload: Mapping[str, Any], key: str, default: int) -> int:
    return int(round(_as_float(payload, key, float(default))))


class DriverCue(StrEnum):
    """What the driver must do, expressed as a single peripheral cue.

    The values map 1:1 to the physical/simulated HMI colour. The strategy layer
    owns this policy so the UI only ever renders state.
    """

    GREEN = "GREEN"
    YELLOW = "YELLOW"
    RED = "RED"


class StrategyMode(StrEnum):
    PUSH = "PUSH"
    LIFT_COAST = "LIFT_COAST"
    ENERGY_CRITICAL = "ENERGY_CRITICAL"


class BudgetStatus(StrEnum):
    UNDER_BUDGET = "UNDER_BUDGET"
    ON_TARGET = "ON_TARGET"
    OVER_BUDGET = "OVER_BUDGET"


@dataclass(frozen=True, slots=True)
class TelemetrySample:
    """One 10 Hz vehicle telemetry packet (BC Hacks data dictionary)."""

    time_s: float = 0.0
    lap: int = 1
    lap_distance_m: float = 0.0
    total_distance_m: float = 0.0
    speed_kmh: float = 0.0
    throttle_pct: float = 0.0
    brake_pct: float = 0.0
    bus_voltage_v: float = 0.0
    bus_current_a: float = 0.0
    soc_pct: float = 100.0
    cum_energy_kwh: float = 0.0
    g_lat: float = 0.0
    g_long: float = 0.0
    total_laps: int = 22

    @classmethod
    def from_payload(cls, payload: Mapping[str, Any]) -> TelemetrySample:
        return cls(
            time_s=_as_float(payload, "time_s"),
            lap=max(1, _as_int(payload, "lap", 1)),
            lap_distance_m=max(0.0, _as_float(payload, "lap_distance_m")),
            total_distance_m=max(0.0, _as_float(payload, "total_distance_m")),
            speed_kmh=max(0.0, _as_float(payload, "speed_kmh")),
            throttle_pct=_as_float(payload, "throttle_pct"),
            brake_pct=_as_float(payload, "brake_pct"),
            bus_voltage_v=_as_float(payload, "bus_voltage_v"),
            bus_current_a=_as_float(payload, "bus_current_a"),
            soc_pct=_as_float(payload, "soc_pct", 100.0),
            cum_energy_kwh=_as_float(payload, "cum_energy_kwh"),
            g_lat=_as_float(payload, "g_lat"),
            g_long=_as_float(payload, "g_long"),
            total_laps=max(1, _as_int(payload, "total_laps", 22)),
        )


@dataclass(frozen=True, slots=True)
class TrackSample:
    """Track context for the current position (BC Hacks track contract)."""

    sector: int = 1
    grade_pct: float = 0.0
    curvature_inv_m: float = 0.0
    corner_radius_m: float = 0.0
    ref_speed_kmh: float = 0.0
    braking_zone: int = 0
    dist_to_next_brake_m: float = 0.0

    @classmethod
    def from_payload(cls, payload: Mapping[str, Any]) -> TrackSample:
        return cls(
            sector=max(1, _as_int(payload, "sector", 1)),
            grade_pct=_as_float(payload, "grade_pct"),
            curvature_inv_m=_as_float(payload, "curvature_inv_m"),
            corner_radius_m=_as_float(payload, "corner_radius_m"),
            ref_speed_kmh=_as_float(payload, "ref_speed_kmh"),
            braking_zone=_as_int(payload, "braking_zone", 0),
            dist_to_next_brake_m=_as_float(payload, "dist_to_next_brake_m"),
        )

    def to_payload(self) -> dict[str, Any]:
        """Back to the wire format the BC Hacks interface expects."""
        return {
            "sector": self.sector,
            "grade_pct": self.grade_pct,
            "curvature_inv_m": self.curvature_inv_m,
            "corner_radius_m": self.corner_radius_m,
            "ref_speed_kmh": self.ref_speed_kmh,
            "braking_zone": self.braking_zone,
            "dist_to_next_brake_m": self.dist_to_next_brake_m,
        }


@dataclass(frozen=True, slots=True)
class FilteredTelemetry:
    """Denoised view of the raw sample used by all higher-level modules."""

    voltage_v: float
    current_a: float
    power_kw: float
    min_voltage_v: float


@dataclass(frozen=True, slots=True)
class EnergyPrediction:
    """Projection of where the stint will finish if nothing changes."""

    projected_finish_soc_pct: float
    energy_rate_kwh_per_s: float
    remaining_energy_kwh: float
    estimated_time_remaining_s: float


@dataclass(frozen=True, slots=True)
class BudgetState:
    """Current position relative to the per-lap energy allowance."""

    status: BudgetStatus
    allowed_energy_kwh: float
    deviation_kwh: float
    target_finish_soc_pct: float
    reserve_floor_pct: float
    #: Full-stint allowance that lands exactly on the target reserve.
    budget_total_kwh: float = 0.0


@dataclass(frozen=True, slots=True)
class LiftPlan:
    """Outcome of the lift-and-coast planner for this control cycle."""

    lift_active: bool
    save_required: bool
    in_window: bool
    reason: str
    #: Distance before the braking zone at which the lift begins (metres).
    lift_distance_m: float = 0.0
    #: Metres of coasting still requested at this instant.
    remaining_lift_m: float = 0.0
    #: The lead latched for this approach (metres before the braking zone).
    lift_point_m: float = 0.0
    #: Metres from here to that lead; negative once it has been passed.
    dist_to_lift_point_m: float = 0.0


@dataclass(frozen=True, slots=True)
class DriverState:
    """HMI state derived from the strategy decision.

    ``severity`` is a normalised 0..1 value the cockpit uses to scale its
    breathing pulse. It is a *presentation contract*, not styling: the strategy
    decides how urgent the situation is, the UI decides how to draw it.
    """

    cue: DriverCue
    label: str
    instruction: str
    severity: float
    pulse_period_s: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "cue": self.cue.value,
            "label": self.label,
            "instruction": self.instruction,
            "severity": round(self.severity, 3),
            "pulsePeriodS": round(self.pulse_period_s, 3),
        }


@dataclass(frozen=True, slots=True)
class StrategyDecision:
    """Full strategy output for one control cycle.

    The BC Hacks adapter only needs ``lift_cue``; the engineering dashboard uses
    the remaining fields to explain *why* the cue fired.
    """

    lift_cue: bool
    mode: StrategyMode
    driver_state: DriverState
    reason: str
    projected_finish_soc_pct: float
    budget_deviation_kwh: float
    budget_status: BudgetStatus
    save_required: bool
    in_lift_window: bool
    filtered_voltage_v: float
    lift_distance_m: float = 0.0
    remaining_lift_m: float = 0.0
    energy_deficit_kwh: float = 0.0
    expected_energy_kwh: float = 0.0
    confidence_pct: float = 0.0
    #: True when the driver must be on the brakes now (red lamp).
    brake_cue: bool = False
    #: Push -> lift -> brake -> corner -> push, in that order.
    drive_phase: str = "PUSH"
    #: The purple lamp: 1 only between the lift point and the brake call.
    driver_lift: bool = False
    #: Lead of the active approach's lift point, metres before the braking zone.
    lift_lead_m: float = 0.0
    #: Metres from here to that lift point; negative once it is behind.
    dist_to_lift_point_m: float = 0.0
    # --- adaptive learning (lap-to-lap) --------------------------------
    learned_bias_m: float = 0.0
    lap_planned_kwh: float = 0.0
    lap_actual_kwh: float = 0.0
    lap_delta_kwh: float = 0.0
    learning_streak: int = 0
    learning_status: str = "ON_PLAN"
    learning_adjustment_m: float = 0.0
    learning_confidence_pct: float = 0.0
    # --- explanation ---------------------------------------------------
    explain_cause: str = ""
    explain_action: str = ""
    expected_recovery_kwh: float = 0.0
    expected_time_loss_s: float = 0.0
    confidence_reason: str = ""
    # --- budget verdict ------------------------------------------------
    energy_per_lap_kwh: float = 0.0
    remaining_budget_kwh: float = 0.0
    can_finish: bool = True
    finish_verdict: str = "PUSH"
    average_pace_kmh: float = 0.0
    # --- input health ---------------------------------------------------
    #: "ok" | "degraded" | "fault". A faulty sensor must look like a fault, not
    #: like "the strategy has nothing to say".
    status: str = "ok"
    fault_reason: str = ""
    # --- voltage projection (rules gate on terminal voltage, not only SoC) --
    projected_min_voltage_v: float = 0.0
    voltage_margin_v: float = 0.0
    pack_resistance_ohm: float = 0.0
    voltage_pressure_pp: float = 0.0

    def to_payload(self) -> dict[str, Any]:
        """BC Hacks submission contract: ``{"lift_cue": 0 | 1}``.

        Extra keys are permitted by the challenge and are what let a bad sensor
        show up as a fault instead of as a quiet zero.
        """
        return {
            "lift_cue": 1 if self.lift_cue else 0,
            "status": self.status,
            "fault_reason": self.fault_reason,
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "liftCue": 1 if self.lift_cue else 0,
            "mode": self.mode.value,
            "driverState": self.driver_state.to_dict(),
            "reason": self.reason,
            "projectedFinishSocPct": round(self.projected_finish_soc_pct, 3),
            "budgetDeviationKwh": round(self.budget_deviation_kwh, 4),
            "budgetStatus": self.budget_status.value,
            "saveRequired": self.save_required,
            "inLiftWindow": self.in_lift_window,
            "filteredVoltageV": round(self.filtered_voltage_v, 2),
            "liftDistanceM": round(self.lift_distance_m, 1),
            "remainingLiftM": round(self.remaining_lift_m, 1),
            "energyDeficitKwh": round(self.energy_deficit_kwh, 4),
            "expectedEnergyKwh": round(self.expected_energy_kwh, 4),
            "confidencePct": round(self.confidence_pct, 1),
            "brakeCue": 1 if self.brake_cue else 0,
            "drivePhase": self.drive_phase,
            "driverLift": 1 if self.driver_lift else 0,
            "liftLeadM": round(self.lift_lead_m, 1),
            "distToLiftPointM": round(self.dist_to_lift_point_m, 1),
            "learnedBiasM": round(self.learned_bias_m, 1),
            "lapPlannedKwh": round(self.lap_planned_kwh, 4),
            "lapActualKwh": round(self.lap_actual_kwh, 4),
            "lapDeltaKwh": round(self.lap_delta_kwh, 4),
            "learningStreak": self.learning_streak,
            "learningStatus": self.learning_status,
            "learningAdjustmentM": round(self.learning_adjustment_m, 1),
            "learningConfidencePct": round(self.learning_confidence_pct, 1),
            "explainCause": self.explain_cause,
            "explainAction": self.explain_action,
            "expectedRecoveryKwh": round(self.expected_recovery_kwh, 4),
            "expectedTimeLossS": round(self.expected_time_loss_s, 2),
            "confidenceReason": self.confidence_reason,
            "energyPerLapKwh": round(self.energy_per_lap_kwh, 4),
            "remainingBudgetKwh": round(self.remaining_budget_kwh, 4),
            "canFinish": self.can_finish,
            "finishVerdict": self.finish_verdict,
            "averagePaceKmh": round(self.average_pace_kmh, 2),
            "projectedMinVoltageV": round(self.projected_min_voltage_v, 2),
            "voltageMarginV": round(self.voltage_margin_v, 2),
            "packResistanceOhm": round(self.pack_resistance_ohm, 3),
            "voltagePressurePp": round(self.voltage_pressure_pp, 2),
            "status": self.status,
            "faultReason": self.fault_reason,
        }
