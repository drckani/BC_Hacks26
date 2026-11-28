"""Unit tests for the reusable control primitives."""

from __future__ import annotations

import pytest

from fsae_strategy.control.hysteresis import HysteresisConfig, HysteresisController
from fsae_strategy.core.types import TelemetrySample
from fsae_strategy.input.telemetry_filter import FilterConfig, TelemetryFilter
from fsae_strategy.replay.replay_controller import PlaybackState, ReplayController


def test_hysteresis_uses_separate_enter_and_exit_thresholds() -> None:
    latch = HysteresisController(HysteresisConfig(enter_threshold=1.0, exit_threshold=-2.0))

    assert latch.update(0.5, 0.0) is False
    assert latch.update(1.2, 0.1) is True
    # Falling back inside the band must not release the latch.
    assert latch.update(0.0, 0.2) is True
    assert latch.update(-2.5, 0.3) is False


def test_hysteresis_respects_dwell_time() -> None:
    latch = HysteresisController(
        HysteresisConfig(enter_threshold=1.0, exit_threshold=0.0, min_dwell_s=1.0)
    )
    assert latch.update(2.0, 0.0) is True
    assert latch.update(0.0, 0.4) is True  # still inside the dwell window
    assert latch.update(0.0, 1.0) is False


def test_hysteresis_rejects_inverted_thresholds() -> None:
    with pytest.raises(ValueError):
        HysteresisController(HysteresisConfig(enter_threshold=0.0, exit_threshold=1.0))


def test_filter_rejects_single_sample_voltage_spikes() -> None:
    filter_ = TelemetryFilter(FilterConfig(alpha=0.3, max_voltage_step_v=6.0))
    for _ in range(30):
        clean = filter_.update(
            TelemetrySample(bus_voltage_v=500.0, bus_current_a=40.0, soc_pct=60.0)
        )
    spike = filter_.update(
        TelemetrySample(bus_voltage_v=700.0, bus_current_a=900.0, soc_pct=60.0)
    )

    assert clean.voltage_v == pytest.approx(500.0, abs=0.5)
    assert spike.voltage_v < 507.0
    assert spike.current_a < 80.0


def test_replay_controller_transport_semantics() -> None:
    replay = ReplayController(frame_count=100, sample_rate_hz=10.0)
    assert replay.state is PlaybackState.PAUSED

    replay.play()
    replay.advance(0.25)  # 2.5 frames at 10 Hz
    assert replay.index == 2

    replay.step(-1)
    assert replay.index == 1
    assert replay.state is PlaybackState.PAUSED

    replay.seek_progress(1.0)
    assert replay.index == 99
    assert replay.at_end is True

    replay.play()  # replaying from the end restarts
    assert replay.index == 0

    replay.set_speed(99.0)
    assert replay.speed == ReplayController.MAX_SPEED
