"""API and replay integration tests.

Skipped when the reference datasets are absent: the platform is dataset-driven,
so there is nothing meaningful to assert without telemetry.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from race_engineer.config import REPO_ROOT
from race_engineer.main import app
from race_engineer.simulation.runner import REPLAY_SCHEMA

DATASETS = REPO_ROOT / "datasets"
pytestmark = pytest.mark.skipif(
    not (DATASETS / "track.csv").is_file(), reason="reference datasets not generated"
)

SESSION_ID = "unmanaged-flatout"


@pytest.fixture(scope="module")
def client() -> TestClient:
    return TestClient(app)


def test_health_reports_strategy_and_datasets(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["datasetsAvailable"] is True
    assert body["sessionsAvailable"] >= 5


def test_sessions_are_camel_case_and_available(client: TestClient) -> None:
    response = client.get("/api/v1/sessions")
    assert response.status_code == 200
    sessions = response.json()
    assert any(session["id"] == SESSION_ID for session in sessions)
    for session in sessions:
        assert {"id", "label", "description", "kind", "available"} <= set(session)


def test_replay_is_closed_loop_and_gate_safe(client: TestClient) -> None:
    response = client.get(f"/api/v1/sessions/{SESSION_ID}/replay")
    assert response.status_code == 200
    bundle = response.json()
    assert bundle["replaySchema"] == REPLAY_SCHEMA

    frames = bundle["frames"]
    summary = bundle["summary"]
    assert len(frames) > 5000
    assert summary["finishSocPct"] >= 2.0
    assert summary["minVoltageV"] >= 392.0
    assert summary["maxPowerKw"] <= 75.0
    assert summary["cueCount"] > 0

    times = [frame["timeS"] for frame in frames]
    assert all(later >= earlier for earlier, later in zip(times, times[1:], strict=False))

    cues = {frame["driverCue"] for frame in frames}
    assert cues <= {"GREEN", "YELLOW", "RED"}
    assert any(frame["liftCue"] == 1 for frame in frames)

    first_cue = next(frame for frame in frames if frame["liftCue"] == 1)
    assert first_cue["brakePct"] <= 1.0
    assert first_cue["mode"] in {"LIFT_COAST", "ENERGY_CRITICAL"}


def test_unknown_session_returns_404(client: TestClient) -> None:
    response = client.get("/api/v1/sessions/does-not-exist/replay")
    assert response.status_code == 404


def test_track_snapshot_has_zones_and_geometry(client: TestClient) -> None:
    bundle = client.get(f"/api/v1/sessions/{SESSION_ID}/replay").json()
    track = bundle["track"]
    assert len(track["points"]) > 900
    assert len(track["zones"]) >= 4
    assert all(zone["startM"] < zone["endM"] for zone in track["zones"])
