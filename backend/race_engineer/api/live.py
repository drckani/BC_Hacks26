"""Live telemetry ingress over WebSocket: one connection is one stint.

The judges feed a lap row by row (10 Hz) rather than by replaying a stored
session, so the platform needs a path that accepts a single packet, runs the
*same* StrategyEngine the submission uses, and answers immediately. Keeping this
on the strategy object -- not on a second implementation -- is the whole point:
what the cockpit shows is what the judges score.

Wire format (both directions are JSON text):

    -> {"telemetry": {...10 Hz packet...}, "track": {...optional...}}
    <- {"type": "decision", "liftCue": 0|1, "mode": "...", "driverState": {...},
        "status": "ok|degraded|fault", "faultReason": "...", "latencyMs": 0.31}

The track packet is optional: without it the server derives the same context the
harness uses, from the repository's track model at ``round(lap_distance_m)``.
Malformed rows are answered with a ``type: "error"`` message and the connection
stays open, because a dropped socket mid-lap is worse than one bad frame.
"""

from __future__ import annotations

import json
import time
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from fsae_strategy.engine import StrategyEngine
from fsae_strategy.planning.track_model import TrackModel

from ..datasets import DatasetRepository
from .dependencies import get_repository

router = APIRouter()

#: Sockets that only watch. The cockpit joins here so the judges' stream (fed by
#: scripts/stream_hid.py on another connection) is visible on the dashboard
#: without a second copy of the strategy or a shared mutable engine.
MONITORS: set[WebSocket] = set()

TRACK_FIELDS = (
    "sector",
    "grade_pct",
    "curvature_inv_m",
    "corner_radius_m",
    "ref_speed_kmh",
    "braking_zone",
    "dist_to_next_brake_m",
)


def track_context(repository: DatasetRepository, telemetry: dict[str, Any]) -> dict[str, Any]:
    """Track packet for a telemetry row, exactly like the harness lookup."""
    distance = telemetry.get("lap_distance_m", 0.0)
    try:
        distance = float(distance)
    except (TypeError, ValueError):
        distance = 0.0
    model: TrackModel = repository.track()
    return model.sample_at(distance).to_payload()


def _message(payload: Any) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """Split an inbound message into (telemetry, track-or-None)."""
    if not isinstance(payload, dict):
        raise ValueError("message must be a JSON object")
    telemetry = payload.get("telemetry", payload)
    if not isinstance(telemetry, dict):
        raise ValueError("telemetry must be a JSON object")
    track = payload.get("track")
    if track is not None and not isinstance(track, dict):
        raise ValueError("track must be a JSON object when present")
    return telemetry, track


@router.websocket("/live")
async def live(websocket: WebSocket) -> None:
    await websocket.accept()
    repository = get_repository()
    engine = StrategyEngine()
    saw_first_lap = False
    await websocket.send_json(
        {
            "type": "ready",
            "protocol": "fsae-live/1",
            "controlPeriodS": 0.1,
            "note": "send one telemetry row per message; track is optional",
        }
    )

    try:
        while True:
            raw = await websocket.receive_text()
            started = time.perf_counter()
            try:
                message = json.loads(raw)
                if isinstance(message, dict) and message.get("role") == "monitor":
                    MONITORS.add(websocket)
                    await websocket.send_json({"type": "monitor", "ok": True})
                    continue
                telemetry, track = _message(message)
            except (ValueError, json.JSONDecodeError) as error:
                await websocket.send_json({"type": "error", "detail": str(error)})
                continue

            try:
                if track is None:
                    track = track_context(repository, telemetry)
            except (FileNotFoundError, ValueError) as error:
                await websocket.send_json({"type": "error", "detail": str(error)})
                continue

            lap = telemetry.get("lap", 1)
            try:
                lap_number = int(float(lap))
            except (TypeError, ValueError):
                lap_number = 1
            # A lap-1 packet after any other lap is a restarted stint: clear the
            # learner, the battery model and the cue instead of carrying state
            # across runs on one socket.
            if lap_number == 1 and saw_first_lap:
                engine.reset()
            saw_first_lap = True

            decision = engine.step(telemetry, track)
            payload = decision.to_dict()
            payload.update(
                {
                    "type": "decision",
                    "latencyMs": round((time.perf_counter() - started) * 1000.0, 3),
                    "lap": lap_number,
                }
            )
            await websocket.send_json(payload)
            if MONITORS:
                for monitor in list(MONITORS):
                    if monitor is websocket:
                        continue
                    try:
                        await monitor.send_json(payload)
                    except (WebSocketDisconnect, RuntimeError):
                        MONITORS.discard(monitor)
    except WebSocketDisconnect:
        return
    finally:
        MONITORS.discard(websocket)
