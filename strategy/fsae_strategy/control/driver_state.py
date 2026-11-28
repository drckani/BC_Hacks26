"""Driver cue policy.

The driver HMI contract is *intent only*: green = push, yellow = lift and coast,
red = energy critical. This module owns the thresholds that map strategy state
onto that contract so the cockpit component stays purely presentational.

Cue design rules encoded here (and honoured by the UI):
  * never strobe -- urgency is a breathing *amplitude*, not a flash rate;
  * keep the cue visible at all times, fixed in place;
  * red is stronger than yellow but slower than 1 Hz, which is the band that
    starts to interfere with peripheral attention.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..core.constants import PACK_CUTOFF_VOLTAGE_V
from ..core.types import (
    BudgetState,
    DriverCue,
    DriverState,
    EnergyPrediction,
    FilteredTelemetry,
    StrategyMode,
    TelemetrySample,
)


@dataclass(frozen=True, slots=True)
class DriverStatePolicy:
    critical_soc_pct: float = 6.0
    caution_soc_pct: float = 10.0
    #: Terminal voltage at which the pack is close enough to the 392 V BMS
    #: cutoff that the driver must stop drawing current.
    critical_voltage_v: float = PACK_CUTOFF_VOLTAGE_V + 13.0
    caution_voltage_v: float = PACK_CUTOFF_VOLTAGE_V + 28.0
    yellow_period_s: float = 2.4
    red_period_s: float = 1.6
    yellow_severity: float = 0.55
    red_severity: float = 0.9


class DriverStateResolver:
    """Maps the resolved strategy mode onto a driver-facing cue."""

    def __init__(self, policy: DriverStatePolicy | None = None) -> None:
        self._policy = policy or DriverStatePolicy()

    @property
    def policy(self) -> DriverStatePolicy:
        return self._policy

    def resolve(
        self,
        *,
        mode: StrategyMode,
        sample: TelemetrySample,
        filtered: FilteredTelemetry,
        prediction: EnergyPrediction,
        budget: BudgetState,
    ) -> DriverState:
        policy = self._policy
        critical = (
            mode is StrategyMode.ENERGY_CRITICAL
            or sample.soc_pct <= policy.critical_soc_pct
            or filtered.voltage_v <= policy.critical_voltage_v
        )
        if critical:
            return DriverState(
                cue=DriverCue.RED,
                label="ENERGY CRITICAL",
                instruction="Lift now - protect the pack",
                severity=policy.red_severity,
                pulse_period_s=policy.red_period_s,
            )

        lifting = mode is StrategyMode.LIFT_COAST
        if lifting:
            return DriverState(
                cue=DriverCue.YELLOW,
                label="LIFT & COAST",
                instruction="Lift to the braking zone",
                severity=policy.yellow_severity,
                pulse_period_s=policy.yellow_period_s,
            )

        caution = (
            sample.soc_pct <= policy.caution_soc_pct
            or filtered.voltage_v <= policy.caution_voltage_v
            or prediction.projected_finish_soc_pct <= budget.target_finish_soc_pct
        )
        return DriverState(
            cue=DriverCue.GREEN,
            label="PUSH" if not caution else "ON STRATEGY",
            instruction="Hold the reference lap",
            severity=0.0,
            pulse_period_s=0.0,
        )
