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
    predictor = LinearEnergyPredictor(
        PredictorConfig(min_window_s=2.0, min_samples=5, min_distance_m=100.0)
    )
    for index in range(800):
        # ~0.2 kWh/km: a clearly unsustainable rate over the stint.
        prediction = predictor.predict(
            _sample(index * 0.1, index * 0.0005, 90.0 - index * 0.0005)
        )
    assert prediction.projected_finish_soc_pct < 80.0
    assert prediction.energy_rate_kwh_per_s > 0.0


def test_launch_energy_does_not_trigger_a_fake_deficit() -> None:
    """The first 400 m must not be extrapolated into a 20-minute projection."""
    predictor = LinearEnergyPredictor()
    prediction = predictor.predict(_sample(30.0, 0.12, 90.0))
    assert prediction.projected_finish_soc_pct == 90.0
