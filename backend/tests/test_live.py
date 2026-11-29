"""Live WebSocket ingress: valid rows, malformed rows, reconnect resets."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from race_engineer.main import app

TRACK = {
    "braking_zone": 0,
    "dist_to_next_brake_m": 30.0,
    "corner_radius_m": 140.0,
    "ref_speed_kmh": 70.0,
    "sector": 1,
    "grade_pct": 0.0,
    "curvature_inv_m": 0.0,
}


def row(**overrides):
    payload = {
        "time_s": 12.0,
        "lap": 2,
        "lap_distance_m": 320.0,
        "total_distance_m": 1320.0,
        "speed_kmh": 85.0,
        "throttle_pct": 70.0,
        "brake_pct": 0.0,
        "bus_voltage_v": 432.0,
        "bus_current_a": 48.0,
        "soc_pct": 46.0,
        "cum_energy_kwh": 1.9,
        "total_laps": 22,
    }
    payload.update(overrides)
    return payload


@pytest.fixture()
def client() -> TestClient:
    return TestClient(app)


def test_live_accepts_a_row_and_answers_with_a_decision(client: TestClient) -> None:
    with client.websocket_connect("/api/v1/live") as ws:
        ready = ws.receive_json()
        assert ready["type"] == "ready"
        ws.send_text(json.dumps({"telemetry": row(), "track": TRACK}))
        reply = ws.receive_json()
    assert reply["type"] == "decision"
    assert reply["liftCue"] in (0, 1)
    assert reply["status"] == "ok"
    assert "driverState" in reply
    assert reply["latencyMs"] >= 0.0


def test_live_survives_malformed_rows_without_dropping(client: TestClient) -> None:
    with client.websocket_connect("/api/v1/live") as ws:
        ws.receive_json()
        ws.send_text("this is not json")
        error = ws.receive_json()
        assert error["type"] == "error"

        ws.send_text(json.dumps({"telemetry": 42}))
        again = ws.receive_json()
        assert again["type"] == "error"

        # The socket is still usable afterwards, which is the point.
        ws.send_text(json.dumps({"telemetry": row(), "track": TRACK}))
        reply = ws.receive_json()
    assert reply["type"] == "decision"


def test_live_reports_a_fault_for_nan_telemetry(client: TestClient) -> None:
    with client.websocket_connect("/api/v1/live") as ws:
        ws.receive_json()
        ws.send_text(json.dumps({"telemetry": row(speed_kmh="nan"), "track": TRACK}))
        reply = ws.receive_json()
    assert reply["status"] == "fault"
    assert reply["liftCue"] == 0
    assert "speed_kmh" in reply["faultReason"]


def test_reconnect_starts_a_fresh_engine(client: TestClient) -> None:
    with client.websocket_connect("/api/v1/live") as ws:
        ws.receive_json()
        for index in range(5):
            ws.send_text(
                json.dumps(
                    {
                        "telemetry": row(lap=7, time_s=60.0 + index, lap_distance_m=500.0 + index),
                        "track": TRACK,
                    }
                )
            )
            ws.receive_json()
    with client.websocket_connect("/api/v1/live") as ws:
        ready = ws.receive_json()
        assert ready["type"] == "ready"
        ws.send_text(json.dumps({"telemetry": row(lap=1, time_s=0.1), "track": TRACK}))
        reply = ws.receive_json()
    # A fresh connection starts with no learned bias and no carried budget.
    assert reply["learnedBiasM"] == 0.0
    assert reply["lap"] == 1


def test_lap_one_restart_clears_state_on_the_same_socket(client: TestClient) -> None:
    with client.websocket_connect("/api/v1/live") as ws:
        ws.receive_json()
        ws.send_text(json.dumps({"telemetry": row(lap=9, time_s=120.0), "track": TRACK}))
        ws.receive_json()
        ws.send_text(json.dumps({"telemetry": row(lap=1, time_s=0.1), "track": TRACK}))
        reply = ws.receive_json()
    assert reply["lap"] == 1
    assert reply["learnedBiasM"] == 0.0


def test_live_derives_track_context_when_none_is_sent(client: TestClient) -> None:
    with client.websocket_connect("/api/v1/live") as ws:
        ws.receive_json()
        ws.send_text(json.dumps({"telemetry": row()}))
        reply = ws.receive_json()
    if reply["type"] == "error":
        # Datasets are not present in this checkout; the error must be explicit.
        assert "track" in reply["detail"].lower() or "not found" in reply["detail"].lower()
    else:
        assert reply["liftCue"] in (0, 1)
