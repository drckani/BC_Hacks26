"""Lap-to-lap adaptive strategy learning.

This is the part that turns a fixed lift recommendation into a race engineer
that remembers what happened last lap.

It is *not* machine learning. There is no training set and no model: it is a
deterministic, inspectable control loop over the per-lap energy bookkeeping.

For every completed lap the learner compares

    planned energy for the lap  (distance-normalised stint allowance)
    actual energy for the lap   (cumulative kWh delta across the lap)

and moves one number: ``bias_m``, the number of metres *earlier* the driver is
asked to lift.

  * overspend beyond tolerance -> bias grows by ``base_step_m``;
  * a second consecutive overspend -> the step is multiplied by
    ``escalation``, so advice the driver ignores gets louder instead of being
    repeated verbatim (4 m, then 6 m, then 9 m...);
  * underspend -> bias relaxes slowly, so one lucky lap cannot undo a
    correction that is still needed;
  * on-plan laps -> bias decays toward zero.

Everything it reports (per-lap deviation, streak, confidence) is derived from
telemetry that the engine already receives, so every displayed number has a
provenance.
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass

from ..core.constants import LAP_LENGTH_M
from ..core.types import BudgetState, TelemetrySample
from ..core.vehicle import clamp


@dataclass(frozen=True, slots=True)
class LearningConfig:
    #: Deviation inside this band is measurement noise, not driver behaviour.
    tolerance_kwh: float = 0.012
    #: First correction applied after an overspent lap (metres of earlier lift).
    base_step_m: float = 4.0
    #: Each consecutive overspend multiplies the step by this factor.
    escalation: float = 1.4
    #: Upper bound on one lap's correction.
    max_step_m: float = 12.0
    #: Underspend relaxes the bias at this fraction of the base step.
    recovery_factor: float = 0.55
    #: Hard bound on the learned bias either side of the base lift point.
    max_bias_m: float = 28.0
    #: Laps of evidence before confidence reaches its full maturity weight.
    confidence_laps: int = 6
    #: Lap-to-lap deviation (kWh) that halves the consistency weight.
    consistency_scale_kwh: float = 0.02
    #: Retain this many lap records for the dashboard.
    history_length: int = 30


@dataclass(frozen=True, slots=True)
class LapEnergyRecord:
    """One completed lap's energy verdict."""

    lap: int
    planned_kwh: float
    actual_kwh: float
    deviation_kwh: float
    bias_m: float
    status: str
    complete: bool

    def to_dict(self) -> dict[str, float | int | str | bool]:
        return {
            "lap": self.lap,
            "plannedKwh": round(self.planned_kwh, 4),
            "actualKwh": round(self.actual_kwh, 4),
            "deviationKwh": round(self.deviation_kwh, 4),
            "biasM": round(self.bias_m, 1),
            "status": self.status,
            "complete": self.complete,
        }


@dataclass(frozen=True, slots=True)
class LearningState:
    """What the learner currently believes, ready for the wire."""

    lap: int
    lap_progress: float
    lap_planned_kwh: float
    lap_actual_kwh: float
    lap_deviation_kwh: float
    bias_m: float
    streak: int
    last_lap_deviation_kwh: float
    last_lap_status: str
    adjustment_m: float
    adjustment_reason: str
    confidence_pct: float
    confidence_reason: str
    voltage_jitter_v: float = 0.0
    history: tuple[LapEnergyRecord, ...] = ()


class LapLearner:
    """Deterministic per-lap energy adaptation."""

    def __init__(self, config: LearningConfig | None = None) -> None:
        self._config = config or LearningConfig()
        self.reset()

    @property
    def config(self) -> LearningConfig:
        return self._config

    def reset(self) -> None:
        self._lap: int | None = None
        self._lap_start_energy_kwh = 0.0
        self._lap_start_distance_m = 0.0
        self._lap_max_distance_m = 0.0
        self._bias_m = 0.0
        self._streak = 0
        self._last_lap_deviation_kwh = 0.0
        self._last_lap_status = "ON_PLAN"
        self._adjustment_m = 0.0
        self._adjustment_reason = "no completed lap yet"
        self._history: list[LapEnergyRecord] = []
        self._voltage_jitter_v = 0.0
        self._last_voltage_v: float | None = None
        self._lap_total_laps = 1

    @property
    def bias_m(self) -> float:
        return self._bias_m

    def update(
        self,
        *,
        sample: TelemetrySample,
        budget: BudgetState,
        governor_confidence_pct: float,
    ) -> LearningState:
        cfg = self._config
        self._observe_voltage(sample.bus_voltage_v)

        if self._lap is None:
            self._begin_lap(sample)

        # A lap rollover (or a dataset restart the engine already reset for)
        # closes the previous lap's books before the new one starts.
        if sample.lap > self._lap:
            self._complete_lap(self._lap, sample, budget)
            self._begin_lap(sample)

        self._lap_max_distance_m = max(self._lap_max_distance_m, sample.lap_distance_m)

        planned_per_lap = self._planned_per_lap_kwh(budget)
        progress = clamp(self._lap_max_distance_m / max(1.0, LAP_LENGTH_M), 0.0, 1.0)
        lap_planned = planned_per_lap * progress
        lap_actual = max(0.0, sample.cum_energy_kwh - self._lap_start_energy_kwh)
        lap_deviation = lap_actual - lap_planned

        return LearningState(
            lap=sample.lap,
            lap_progress=progress,
            lap_planned_kwh=lap_planned,
            lap_actual_kwh=lap_actual,
            lap_deviation_kwh=lap_deviation,
            bias_m=self._bias_m,
            streak=self._streak,
            last_lap_deviation_kwh=self._last_lap_deviation_kwh,
            last_lap_status=self._last_lap_status,
            adjustment_m=self._adjustment_m,
            adjustment_reason=self._adjustment_reason,
            confidence_pct=self._confidence(governor_confidence_pct),
            confidence_reason=self._confidence_reason(governor_confidence_pct),
            voltage_jitter_v=round(self._voltage_jitter_v, 2),
            history=tuple(self._history[-cfg.history_length :]),
        )

    # ------------------------------------------------------------------ internals
    def _begin_lap(self, sample: TelemetrySample) -> None:
        self._lap = sample.lap
        self._lap_start_energy_kwh = sample.cum_energy_kwh
        self._lap_start_distance_m = sample.lap_distance_m
        self._lap_max_distance_m = sample.lap_distance_m
        self._lap_total_laps = max(1, sample.total_laps)

    def _planned_per_lap_kwh(self, budget: BudgetState) -> float:
        total = budget.budget_total_kwh
        if total <= 0:
            # Early in a stint the manager may not have a start SoC yet; fall
            # back to the allowance it has already computed.
            total = max(budget.allowed_energy_kwh, 0.0)
        # `budget_total_kwh` covers the whole stint, so divide by the number of
        # laps the stint will run (captured from the sample when a lap begins).
        return total / max(1, self._lap_total_laps)

    def _complete_lap(
        self, lap: int, sample: TelemetrySample, budget: BudgetState
    ) -> None:
        cfg = self._config
        planned_per_lap = self._planned_per_lap_kwh(budget)
        actual = max(0.0, sample.cum_energy_kwh - self._lap_start_energy_kwh)
        # A partial lap (dataset excerpt) is normalised to a full-lap equivalent
        # so a 300 m excerpt cannot look like an enormous saving.
        covered_m = max(self._lap_max_distance_m - self._lap_start_distance_m, 0.0)
        scale = 1.0 if covered_m <= 0 else clamp(LAP_LENGTH_M / covered_m, 0.2, 2.5)
        planned = planned_per_lap * clamp(covered_m / max(1.0, LAP_LENGTH_M), 0.0, 1.5)
        deviation = (actual - planned) * (scale if covered_m < 0.5 * LAP_LENGTH_M else 1.0)
        complete = covered_m >= 0.85 * LAP_LENGTH_M

        if deviation > cfg.tolerance_kwh:
            self._streak += 1
            step = min(
                cfg.max_step_m,
                cfg.base_step_m * (cfg.escalation ** (self._streak - 1)),
            )
            self._bias_m = clamp(self._bias_m + step, -cfg.max_bias_m, cfg.max_bias_m)
            self._adjustment_m = step
            self._adjustment_reason = (
                f"lap {lap} spent {deviation:.3f} kWh over plan; lift moved {step:.0f} m earlier"
                + (f" (streak {self._streak})" if self._streak > 1 else "")
            )
            status = "OVERSPENT"
        elif deviation < -cfg.tolerance_kwh:
            self._streak = 0
            step = min(cfg.max_step_m, cfg.base_step_m * cfg.recovery_factor)
            self._bias_m = clamp(self._bias_m - step, -cfg.max_bias_m, cfg.max_bias_m)
            self._adjustment_m = -step
            self._adjustment_reason = (
                f"lap {lap} finished {abs(deviation):.3f} kWh under plan; "
                f"lift moved {step:.0f} m later"
            )
            status = "UNDERSPENT"
        else:
            self._streak = 0
            previous = self._bias_m
            self._bias_m = clamp(self._bias_m * 0.85, -cfg.max_bias_m, cfg.max_bias_m)
            self._adjustment_m = self._bias_m - previous
            self._adjustment_reason = f"lap {lap} on plan; lift holding at {self._bias_m:.0f} m offset"
            status = "ON_PLAN"

        self._last_lap_deviation_kwh = deviation
        self._last_lap_status = status
        self._history.append(
            LapEnergyRecord(
                lap=lap,
                planned_kwh=planned,
                actual_kwh=actual,
                deviation_kwh=deviation,
                bias_m=self._bias_m,
                status=status,
                complete=complete,
            )
        )
        if len(self._history) > self._config.history_length:
            self._history = self._history[-self._config.history_length :]

    def _observe_voltage(self, voltage: float) -> None:
        if self._last_voltage_v is not None and voltage > 300.0:
            self._voltage_jitter_v += 0.05 * (
                abs(voltage - self._last_voltage_v) - self._voltage_jitter_v
            )
        if voltage > 300.0:
            self._last_voltage_v = voltage

    def _confidence(self, governor_confidence_pct: float) -> float:
        cfg = self._config
        observed = len(self._history)
        maturity = clamp(observed / max(1, cfg.confidence_laps), 0.0, 1.0)
        deltas = [record.deviation_kwh for record in self._history]
        spread = (
            statistics.pstdev(deltas)
            if len(deltas) >= 2
            else cfg.consistency_scale_kwh
        )
        consistency = 1.0 / (1.0 + spread / max(1e-6, cfg.consistency_scale_kwh))
        stability = 1.0 / (1.0 + self._voltage_jitter_v / 2.0)
        governor = clamp(governor_confidence_pct / 100.0, 0.0, 1.0)
        return round(
            100.0
            * (0.35 * maturity + 0.25 * consistency + 0.2 * stability + 0.2 * governor),
            1,
        )

    def _confidence_reason(self, governor_confidence_pct: float) -> str:
        parts: list[str] = []
        observed = len(self._history)
        if observed < 2:
            parts.append("only one lap observed")
        else:
            spread = statistics.pstdev([record.deviation_kwh for record in self._history])
            parts.append(f"lap-to-lap spread {spread:.3f} kWh")
        if self._voltage_jitter_v > 2.0:
            parts.append(f"bus voltage jitter {self._voltage_jitter_v:.1f} V")
        else:
            parts.append("stable bus voltage")
        if governor_confidence_pct < 40.0:
            parts.append("projection still maturing")
        else:
            parts.append(f"projection confidence {governor_confidence_pct:.0f}%")
        return ", ".join(parts)


__all__ = [
    "LapEnergyRecord",
    "LapLearner",
    "LearningConfig",
    "LearningState",
]
