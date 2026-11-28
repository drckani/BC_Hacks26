"""Finish-state prediction.

The predictor extrapolates the driver's *energy per metre* over the distance
that remains. That choice matters:

  * energy-per-distance is what the budget is defined in, so the projection and
    the budget verdict cannot disagree with each other;
  * it is immune to the elapsed-time inflation that coasting causes, which made
    a time-based projection swing between 2 % and 13 % within a few corners on
    identical pace;
  * it needs no driver model -- the trend comes from the car itself.

The default is a rolling least-squares slope over the last 90 s, which smooths
sensor quantisation while still following a genuine change of pace. Alternative
predictors (track-segmented, learned) only need to implement
:class:`EnergyPredictor`.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Protocol

from ..core.constants import LAP_LENGTH_M, PACK_CAPACITY_KWH
from ..core.types import EnergyPrediction, TelemetrySample
from ..core.vehicle import clamp


@dataclass(frozen=True, slots=True)
class PredictorConfig:
    #: Look-back horizon. ~8 laps of history smooths traffic and sensor noise
    #: but still follows a genuine change of driving style within a lap or two.
    window_s: float = 90.0
    min_samples: int = 12
    #: Minimum observed span before extrapolating. A 2-second slope multiplied
    #: across a 20-minute stint turns quantisation noise into a fake emergency,
    #: so early in the stint the projection simply holds the current SoC.
    min_window_s: float = 8.0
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

    def predict(self, sample: TelemetrySample) -> EnergyPrediction:
        cfg = self._config
        self._history.append((sample.time_s, sample.cum_energy_kwh, sample.total_distance_m))
        while self._history and sample.time_s - self._history[0][0] > cfg.window_s:
            self._history.popleft()

        energy_per_m = self._energy_per_metre()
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

    def _energy_per_metre(self) -> float:
        cfg = self._config
        observed_span_s = (
            self._history[-1][0] - self._history[0][0] if self._history else 0.0
        )
        if (
            len(self._history) < max(2, cfg.min_samples)
            or observed_span_s < cfg.min_window_s
        ):
            return 0.0

        # Least-squares slope of energy against distance; endpoint differencing
        # would amplify the quantisation of a 4-decimal kWh channel.
        n = float(len(self._history))
        mean_s = sum(d for _, _, d in self._history) / n
        mean_e = sum(e for _, e, _ in self._history) / n
        covariance = sum((d - mean_s) * (e - mean_e) for _, e, d in self._history)
        variance = sum((d - mean_s) ** 2 for _, _, d in self._history)
        if variance <= 1e-6:
            return 0.0
        slope = covariance / variance
        return clamp(slope, 0.0, cfg.max_energy_per_m_kwh)
