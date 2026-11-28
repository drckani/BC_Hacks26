"""Prediction tests: no crisis may be invented from a few seconds of data."""

from __future__ import annotations

from fsae_strategy.core.types import TelemetrySample
from fsae_strategy.energy.predictor import LinearEnergyPredictor, PredictorConfig


def _sample(time_s: float, energy_kwh: float, soc: float) -> TelemetrySample:
    return TelemetrySample(
        time_s=time_s,
        lap=1,
        lap_distance_m=0.0,
        total_distance_m=max(1.0, time_s * 25.0),
        speed_kmh=90.0,
        soc_pct=soc,
        cum_energy_kwh=energy_kwh,
        total_laps=22,
    )


def test_projection_holds_soc_until_the_window_is_meaningful() -> None:
    predictor = LinearEnergyPredictor(PredictorConfig(min_window_s=8.0))
    for index in range(6):
        prediction = predictor.predict(_sample(index * 0.1, index * 0.0001, 93.0))
    assert prediction.projected_finish_soc_pct == 93.0


def test_projection_extrapolates_once_enough_history_exists() -> None:
    predictor = LinearEnergyPredictor(PredictorConfig(min_window_s=2.0, min_samples=5))
    for index in range(40):
        # 0.05 kWh per 10 s => a clearly unsustainable rate.
        prediction = predictor.predict(_sample(index * 0.1, index * 0.0005, 90.0 - index * 0.005))
    assert prediction.projected_finish_soc_pct < 80.0
    assert prediction.energy_rate_kwh_per_s > 0.0
