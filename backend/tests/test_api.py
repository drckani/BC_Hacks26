"""API and replay integration tests.

Skipped when the reference datasets are absent: the platform is dataset-driven,
so there is nothing meaningful to assert without telemetry.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from race_engineer.config import REPO_ROOT
from race_engineer.main import app
from race_engineer.simulation.runner import REPLAY_SCHEMA, ReplayRunner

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


def test_displayed_vi_power_matches_displayed_voltage_and_current(client: TestClient) -> None:
    bundle = client.get("/api/v1/sessions/lift-coast-benchmark/replay").json()
    frames = bundle["frames"]
    assert any(abs(frame["powerKw"] - frame["powerViKw"]) > 1.0 for frame in frames)
    for frame in frames:
        expected = round(frame["voltageV"] * frame["currentA"] / 1000.0, 2)
        assert frame["powerViKw"] == expected
    assert bundle["summary"]["maxPowerKw"] == round(max(frame["powerKw"] for frame in frames), 2)


def test_finish_target_is_the_same_in_descriptor_and_replay(client: TestClient) -> None:
    """One planning target drives the policy, the API and the dashboard."""
    from fsae_strategy import TARGET_FINISH_SOC_PCT

    descriptor = client.get("/api/v1/strategy").json()
    bundle = client.get(f"/api/v1/sessions/{SESSION_ID}/replay").json()
    budget = bundle["session"]["budget"]

    assert descriptor["targetFinishSocPct"] == TARGET_FINISH_SOC_PCT
    assert budget["targetFinishSocPct"] == TARGET_FINISH_SOC_PCT
    # "Usable" is the energy that lands on that reserve, not the 2 % rule floor.
    expected_usable = (
        max(0.0, budget["startSocPct"] - TARGET_FINISH_SOC_PCT)
        / 100.0
        * budget["capacityKwh"]
    )
    assert abs(budget["usableKwh"] - expected_usable) < 0.005


def test_replay_matches_the_judging_harness_for_lift_coast(client: TestClient) -> None:
    """The dashboard replay and the scored run must consume the same model.

    These are the harness numbers for the checked-in Lift & Coast stint as the
    current strategy drives it (``test.py``: 3.518 kWh, 30.19 %, min 438.89 V,
    1422.22 s). They are deliberately hard-coded: a plant or integration change
    that types the replay into a separate model fails here instead of silently
    showing judges different energy on the dashboard. The baseline stays at the
    recorded 3.538 kWh / 29.81 % because it is scored with the cue disabled.
    """
    summary = client.get("/api/v1/sessions/lift-coast-benchmark/replay").json()["summary"]
    assert abs(summary["energyKwh"] - 3.518) <= 0.002
    assert abs(summary["baselineEnergyKwh"] - 3.538) <= 0.002
    assert abs(summary["finishSocPct"] - 30.19) <= 0.02
    assert abs(summary["minVoltageV"] - 438.89) <= 0.05
    assert abs(summary["durationS"] - 1422.22) <= 0.05


def test_lap_status_counts_account_for_every_lap(client: TestClient) -> None:
    bundle = client.get(f"/api/v1/sessions/{SESSION_ID}/replay").json()
    counts = bundle["summary"]["lapStatusCounts"]
    assert set(counts) == {"GREEN", "YELLOW", "RED", "PARTIAL"}
    assert sum(counts.values()) == bundle["summary"]["lapCount"]
    assert sum(counts.values()) == len(bundle["laps"])


def test_cue_compliance_counts_each_onset_once(client: TestClient) -> None:
    bundle = client.get("/api/v1/sessions/lift-coast-benchmark/replay").json()
    frames = bundle["frames"]
    summary = bundle["summary"]
    onset_frames = [frame for frame in frames if frame["cueIssued"]]
    outcomes = [frame["cueObeyed"] for frame in onset_frames if frame["cueObeyed"] is not None]
    assert summary["cuesIssued"] == len(onset_frames)
    assert summary["cuesEvaluated"] == len(outcomes)
    assert summary["cuesAnswered"] == sum(1 for value in outcomes if value == 1)
    assert all(value in (0, 1) for value in outcomes)
    expected = 100.0 * summary["cuesAnswered"] / len(outcomes) if outcomes else None
    assert summary["compliancePct"] == expected
    assert all(frame["cuesAnswered"] <= frame["cuesEvaluated"] <= frame["cuesIssued"] for frame in frames)


def test_compliance_is_unavailable_when_no_cues_were_issued() -> None:
    """A replay with nothing to cue reports no compliance rather than 100 %.

    Every current session issues a lift in each braking approach, so the no-cue
    case is exercised on the annotator itself: the counters stay at zero and
    compliance stays unavailable instead of inventing a perfect score.
    """
    frames = [
        {"timeS": 0.0, "liftCue": 0, "throttlePct": 80.0},
        {"timeS": 0.1, "liftCue": 0, "throttlePct": 70.0},
        {"timeS": 0.2, "liftCue": 0, "throttlePct": 60.0},
    ]
    ReplayRunner._annotate_compliance(frames)
    assert all(frame["cueIssued"] is False for frame in frames)
    assert all(frame["cuesIssued"] == 0 for frame in frames)
    assert all(frame["cuesEvaluated"] == 0 for frame in frames)
    assert all(frame["cuesAnswered"] == 0 for frame in frames)
    assert all(frame["compliancePct"] is None for frame in frames)


def test_running_compliance_waits_for_the_driver_response(client: TestClient) -> None:
    frames = [
        {"timeS": 0.0, "liftCue": 0, "throttlePct": 80.0},
        {"timeS": 0.1, "liftCue": 1, "throttlePct": 80.0},
        {"timeS": 0.2, "liftCue": 1, "throttlePct": 75.0},
        {"timeS": 0.5, "liftCue": 1, "throttlePct": 40.0},
    ]
    ReplayRunner._annotate_compliance(frames)
    assert frames[1]["cueObeyed"] == 1  # Outcome is retained on the cue onset for lap attribution.
    assert frames[1]["compliancePct"] is None
    assert frames[1]["cuesIssued"] == 1
    assert frames[1]["cuesEvaluated"] == 0
    assert frames[2]["compliancePct"] is None
    assert frames[3]["compliancePct"] == 100.0
    assert frames[3]["cuesEvaluated"] == frames[3]["cuesAnswered"] == 1


def test_hid_low_soc_still_cues_with_its_stale_total_distance(
    client: TestClient,
) -> None:
    """A distance channel past the stint must not suppress a critical cue.

    ``hid_test_2_low_soc_sag.csv`` carries ``total_distance_m`` from the source
    stint (~20.9 km) while describing one lap. The save-release guard must use
    the actual stint progress, not conclude the lap is already over.
    """
    bundle = client.get("/api/v1/sessions/hid-low-soc/replay").json()
    summary = bundle["summary"]
    assert summary["cueCount"] > 0
    assert any(frame["liftCue"] == 1 for frame in bundle["frames"])
    assert summary["cuesIssued"] == summary["cueCount"]


def test_unknown_session_returns_404(client: TestClient) -> None:
    response = client.get("/api/v1/sessions/does-not-exist/replay")
    assert response.status_code == 404


def test_track_snapshot_has_zones_and_geometry(client: TestClient) -> None:
    bundle = client.get(f"/api/v1/sessions/{SESSION_ID}/replay").json()
    track = bundle["track"]
    assert len(track["points"]) > 900
    assert len(track["zones"]) >= 4
    assert all(zone["startM"] < zone["endM"] for zone in track["zones"])
