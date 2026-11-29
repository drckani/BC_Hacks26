"""Driver cue policy.

The driver HMI contract is one light with two meanings:

  * amber, slow pulse  -> LIFT now (coast to the braking zone);
  * red, slow pulse    -> BRAKE now;
  * off                -> no action, hold the reference lap.

Energy-critical situations are still a lift, just an urgent and earlier one, so
they stay amber. Adding a third colour for "save" forced the driver to decode
two different instructions from the same lamp.

Cue design rules encoded here (and honoured by the UI):
  * never strobe -- urgency is a breathing *amplitude*, not a flash rate;
  * 1-2 Hz is the peripheral-vision band, so the pulse periods sit at 0.65 s
    and 0.8 s rather than the multi-second breath of an information display;
  * only one lamp pulses and the screen never flashes with it.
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
    #: Below the 5 % plan target but above the 2 % rules floor, so a stint that
    #: finishes on plan is not reported as "critical" at the flag.
    critical_soc_pct: float = 4.0
    caution_soc_pct: float = 8.0
    #: Terminal voltage at which the pack is close enough to the 392 V BMS
    #: cutoff that the driver must stop drawing current.
    critical_voltage_v: float = PACK_CUTOFF_VOLTAGE_V + 13.0
    caution_voltage_v: float = PACK_CUTOFF_VOLTAGE_V + 28.0
    #: 1.5 Hz and 1.25 Hz; the 1-2 Hz band is what peripheral vision catches.
    yellow_period_s: float = 0.65
    red_period_s: float = 0.8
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
        brake_required: bool = False,
    ) -> DriverState:
        policy = self._policy
        if brake_required:
            return DriverState(
                cue=DriverCue.RED,
                label="BRAKE",
                instruction="Brake now",
                severity=policy.red_severity,
                pulse_period_s=policy.red_period_s,
            )

        critical = (
            mode is StrategyMode.ENERGY_CRITICAL
            or sample.soc_pct <= policy.critical_soc_pct
            or filtered.voltage_v <= policy.critical_voltage_v
        )
        if critical:
            return DriverState(
                cue=DriverCue.YELLOW,
                label="LIFT NOW - CRITICAL",
                instruction="Lift earlier - protect the pack",
                severity=policy.red_severity,
                pulse_period_s=policy.yellow_period_s,
            )

        if mode is StrategyMode.LIFT_COAST:
            return DriverState(
                cue=DriverCue.YELLOW,
                label="LIFT NOW",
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
