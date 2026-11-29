"""Per-lap energy budgeting.

The manager converts the stint into a cumulative allowance and reports the
current deviation. It is the *policy* layer: it does not decide how to save
energy, only whether saving is required. The lift planner turns that decision
into driver cues.

Replacement point: any object exposing ``evaluate(sample, prediction)``.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..core.constants import (
    LAP_LENGTH_M,
    MIN_FINISH_SOC_PCT,
    PACK_CAPACITY_KWH,
    TARGET_FINISH_SOC_PCT,
)
from ..core.types import BudgetState, BudgetStatus, EnergyPrediction, TelemetrySample
from ..core.vehicle import clamp


@dataclass(frozen=True, slots=True)
class BudgetPolicy:
    """Tunable budgeting policy.

    ``target_finish_soc_pct`` is the finish SoC the stint is planned around. It
    sits above the 2 % rule reserve on purpose: the last laps of a real
    endurance run are unpredictable, so the plan carries margin.

    The target is the one constant in ``core/constants.py``, not a second value
    computed here. It is 13 %, not the 5 % time-optimal calibration, because the
    binding constraint at the end of a stint is terminal voltage rather than
    state of charge: at 3.4 % SoC the pack's open-circuit voltage is still
    ~445 V, but the sag from a 130 A demand at the pack's 0.50 ohm takes the
    terminals below the 392 V BMS cutoff. The predictor prior, the voltage
    forecast, the API descriptor and the dashboard read the same constant.
    """

    reserve_floor_pct: float = MIN_FINISH_SOC_PCT
    target_finish_soc_pct: float = TARGET_FINISH_SOC_PCT
    #: Cumulative-energy deviation treated as "on target" (kWh). ~0.8 % SoC.
    deviation_tolerance_kwh: float = 0.04
    #: Predicted reserve below the target that forces an over-budget state.
    prediction_slack_pct: float = 0.5


class EnergyBudgetManager:
    """Distance-normalised cumulative energy budget.

    Normalising by distance rather than by lap makes the allowance robust to
    partial laps, short evaluation laps and different track lengths.
    """

    def __init__(self, policy: BudgetPolicy | None = None) -> None:
        self._policy = policy or BudgetPolicy()
        self.reset()

    @property
    def policy(self) -> BudgetPolicy:
        return self._policy

    def reset(self) -> None:
        self._soc_start: float | None = None
        self._energy_start: float | None = None

    def evaluate(
        self, sample: TelemetrySample, prediction: EnergyPrediction
    ) -> BudgetState:
        if self._soc_start is None:
            self._soc_start = sample.soc_pct
        if self._energy_start is None:
            self._energy_start = sample.cum_energy_kwh

        policy = self._policy
        stint_distance_m = max(1.0, sample.total_laps * LAP_LENGTH_M)
        progress = clamp(sample.total_distance_m / stint_distance_m, 0.0, 1.0)
        # The allowance is the energy that ends the stint exactly on the target
        # reserve, not on the 2 % hard floor. Judging against the floor let the
        # dashboard report "under budget" next to a 1.6 % projection, which is
        # incoherent to a judge and useless to a driver.
        usable_energy_kwh = (
            max(0.0, self._soc_start - policy.target_finish_soc_pct) / 100.0
        ) * PACK_CAPACITY_KWH
        allowed_kwh = usable_energy_kwh * progress
        used_kwh = max(0.0, sample.cum_energy_kwh - (self._energy_start or 0.0))
        deviation_kwh = used_kwh - allowed_kwh

        target = policy.target_finish_soc_pct
        projected = prediction.projected_finish_soc_pct
        if deviation_kwh > policy.deviation_tolerance_kwh or (
            projected < target - policy.prediction_slack_pct
        ):
            status = BudgetStatus.OVER_BUDGET
        elif (
            deviation_kwh < -policy.deviation_tolerance_kwh
            and projected > target + policy.prediction_slack_pct
        ):
            status = BudgetStatus.UNDER_BUDGET
        else:
            status = BudgetStatus.ON_TARGET

        return BudgetState(
            status=status,
            allowed_energy_kwh=allowed_kwh,
            budget_total_kwh=usable_energy_kwh,
            deviation_kwh=deviation_kwh,
            target_finish_soc_pct=target,
            reserve_floor_pct=policy.reserve_floor_pct,
        )
