"""Finish-state prediction.

The predictor extrapolates the driver's *energy per metre* over the distance
that remains. That choice matters:

  * energy-per-distance is what the budget is defined in, so the projection and
    the budget verdict cannot disagree with each other;
  * it is immune to the elapsed-time inflation that coasting causes, which made
    a time-based projection swing between 2 % and 13 % within a few corners on
    identical pace;
  * it needs no driver model -- the trend comes from the car itself.

The default is a rolling least-squares slope over the last 4 km, which smooths
sensor quantisation and the post-coast catch-up bursts while still following a
genuine change of pace. Alternative predictors (track-segmented, learned) only
need to implement :class:`EnergyPredictor`.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Protocol

from ..core.constants import LAP_LENGTH_M, PACK_CAPACITY_KWH, TARGET_FINISH_SOC_PCT
from ..core.types import EnergyPrediction, TelemetrySample
from ..core.vehicle import clamp


@dataclass(frozen=True, slots=True)
class PredictorConfig:
    #: Look-back horizons. The window is measured in *distance*, and the time
    #: cap is only a guard against a stopped car. A 90 s (2.5 km) window was measured to
    #: read the rate about 30 % high whenever the cue is active: every coast is
    #: followed by a catch-up burst (the harness charges ref power plus 0.15x
    #: the catch-up term), so any window shorter than a few laps is dominated by
    #: those transients. Extrapolating that inflated slope 20 laps ahead invented
    #: a 6-7 pp deficit that did not exist, which is exactly how a stint that had
    #: 0.9 kWh to save coasted 1.6 kWh and finished at 30 % SoC instead of 13 %.
    #: Averaged over ~4 laps the bursts cancel and the projection matches the
    #: cumulative deviation the budget already trusts.
    window_distance_m: float = 4_000.0
    window_s: float = 400.0
    min_samples: int = 12
    #: Minimum observed span before extrapolating. A 2-second slope multiplied
    #: across a 20-minute stint turns quantisation noise into a fake emergency,
    #: so early in the stint the projection simply holds the current SoC.
    min_window_s: float = 15.0
    #: Distance that must be observed before extrapolating. The launch phase
    #: spends energy without covering ground, so a 300 m sample can imply a
    #: deficit that never existed.
    min_distance_m: float = 400.0
    #: Equivalent distance of prior belief in the planned pace. Blending the
    #: observed rate with the plan keeps the first lap from producing a
    #: dramatic projection that contradicts the budget.
    prior_distance_m: float = 600.0
    #: Physical guard: no state of charge may imply more than this per metre.
    max_energy_per_m_kwh: float = 0.0012


class EnergyPredictor(Protocol):
    def reset(self) -> None: ...

    def predict(self, sample: TelemetrySample) -> EnergyPrediction: ...


class LinearEnergyPredictor:
    """Rolling energy-per-distance extrapolation.

    Deliberately conservative: the slope is never negative (no regen on this
    car) and is capped at a physically plausible consumption.
    """

    def __init__(self, config: PredictorConfig | None = None) -> None:
        self._config = config or PredictorConfig()
        self.reset()

    def reset(self) -> None:
        self._history: deque[tuple[float, float, float]] = deque()
        self._start_soc_pct: float | None = None
        self._start_distance_m: float | None = None
        self._total_laps: int | None = None

    def predict(self, sample: TelemetrySample) -> EnergyPrediction:
        cfg = self._config
        if self._start_soc_pct is None:
            self._start_soc_pct = sample.soc_pct
            self._start_distance_m = sample.total_distance_m
            self._total_laps = sample.total_laps
        self._history.append((sample.time_s, sample.cum_energy_kwh, sample.total_distance_m))
        while self._history and (
            sample.time_s - self._history[0][0] > cfg.window_s
            or sample.total_distance_m - self._history[0][2] > cfg.window_distance_m
        ):
            self._history.popleft()

        energy_per_m = self._blended_energy_per_metre()
        remaining_distance_m = max(
            0.0, sample.total_laps * LAP_LENGTH_M - sample.total_distance_m
        )
        remaining_energy_kwh = energy_per_m * remaining_distance_m
        projected_soc = (
            sample.soc_pct - (remaining_energy_kwh / PACK_CAPACITY_KWH) * 100.0
        )

        average_speed_m_s = (
            sample.total_distance_m / sample.time_s if sample.time_s > 1.0 else 0.0
        )
        average_speed_m_s = max(average_speed_m_s, 8.0)

        return EnergyPrediction(
            projected_finish_soc_pct=clamp(projected_soc, -20.0, 100.0),
            energy_rate_kwh_per_s=energy_per_m * average_speed_m_s,
            remaining_energy_kwh=max(0.0, remaining_energy_kwh),
            estimated_time_remaining_s=remaining_distance_m / average_speed_m_s,
        )

    def _observed_span_m(self) -> float:
        if not self._history:
            return 0.0
        return abs(self._history[-1][2] - self._history[0][2])

    def _blended_energy_per_metre(self) -> float:
        observed = self._energy_per_metre()
        if observed is None:
            return 0.0

        span_m = self._observed_span_m()
        weight = span_m / (span_m + self._config.prior_distance_m)
        return weight * observed + (1.0 - weight) * self._planned_rate_per_metre()

    def _planned_rate_per_metre(self) -> float:
        """Energy per metre implied by spending the usable pack over the stint."""
        if self._start_soc_pct is None or self._total_laps is None:
            return 0.0
        stint_distance_m = max(1.0, self._total_laps * LAP_LENGTH_M)
        usable_kwh = (
            max(0.0, self._start_soc_pct - TARGET_FINISH_SOC_PCT) / 100.0
        ) * PACK_CAPACITY_KWH
        return usable_kwh / stint_distance_m

    def _energy_per_metre(self) -> float | None:
        cfg = self._config
        observed_span_s = (
            self._history[-1][0] - self._history[0][0] if self._history else 0.0
        )
        if (
            len(self._history) < max(2, cfg.min_samples)
            or observed_span_s < cfg.min_window_s
            or self._observed_span_m() < cfg.min_distance_m
        ):
            return None

        # Least-squares slope of energy against distance; endpoint differencing
        # would amplify the quantisation of a 4-decimal kWh channel.
        n = float(len(self._history))
        mean_s = sum(d for _, _, d in self._history) / n
        mean_e = sum(e for _, e, _ in self._history) / n
        covariance = sum((d - mean_s) * (e - mean_e) for _, e, d in self._history)
        variance = sum((d - mean_s) ** 2 for _, _, d in self._history)
        if variance <= 1e-6:
            return None
        slope = covariance / variance
        return clamp(slope, 0.0, cfg.max_energy_per_m_kwh)
