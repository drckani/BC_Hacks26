"""Input-health contract: a bad sensor is a visible fault, never a quiet zero."""

from __future__ import annotations

import math

from fsae_strategy.engine import StrategyEngine

TRACK = {
    "braking_zone": 0,
    "dist_to_next_brake_m": 40.0,
    "corner_radius_m": 120.0,
    "ref_speed_kmh": 70.0,
}


def _telemetry(**overrides):
    payload = {
        "time_s": 30.0,
        "lap": 5,
        "lap_distance_m": 500.0,
        "total_distance_m": 5000.0,
        "speed_kmh": 80.0,
        "throttle_pct": 55.0,
        "brake_pct": 0.0,
        "bus_voltage_v": 430.0,
        "bus_current_a": 40.0,
        "soc_pct": 45.0,
        "cum_energy_kwh": 2.0,
        "total_laps": 22,
    }
    payload.update(overrides)
    return payload


def test_nan_speed_is_a_fault_and_never_raises() -> None:
    decision = StrategyEngine().step(_telemetry(speed_kmh=math.nan), TRACK)
    assert decision.status == "fault"
    assert "speed_kmh" in decision.fault_reason
    assert decision.lift_cue is False


def test_none_soc_is_a_fault() -> None:
    decision = StrategyEngine().step(_telemetry(soc_pct=None), TRACK)
    assert decision.status == "fault"
    assert decision.lift_cue is False


def test_missing_keys_are_degraded_not_fatal() -> None:
    payload = _telemetry()
    for key in ("bus_current_a", "g_lat", "g_long", "cum_energy_kwh"):
        payload.pop(key, None)
    decision = StrategyEngine().step(payload, {"braking_zone": 0})
    assert decision.status == "degraded"
    assert "missing" in decision.fault_reason
    assert decision.lift_cue in (True, False)


def test_healthy_packet_is_ok() -> None:
    decision = StrategyEngine().step(_telemetry(), TRACK)
    assert decision.status == "ok"
    assert decision.fault_reason == ""


def test_lap_zero_and_lap_99_are_flagged() -> None:
    zero = StrategyEngine().step(_telemetry(lap=0), TRACK)
    assert zero.status == "degraded"
    assert "lap" in zero.fault_reason

    high = StrategyEngine().step(_telemetry(lap=99), TRACK)
    assert high.status == "degraded"
    assert "lap" in high.fault_reason


def test_payload_carries_status_for_the_harness_and_the_cockpit() -> None:
    payload = StrategyEngine().step(_telemetry(speed_kmh=math.nan), TRACK).to_payload()
    assert payload["lift_cue"] == 0
    assert payload["status"] == "fault"
