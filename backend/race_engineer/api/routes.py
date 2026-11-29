"""REST surface of the race engineer platform.

Read-only by design: strategies are evaluated server-side from immutable
datasets, so the cockpit and the engineering dashboard are guaranteed to be
looking at the same run.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse

from fsae_strategy import STRATEGY_VERSION

from ..datasets import SESSION_DEFINITIONS, DatasetRepository
from ..services.replay_service import ReplayService
from ..simulation.runner import REPLAY_SCHEMA, strategy_descriptor
from .dependencies import get_replay_service, get_repository
from .live import router as live_router
from .schemas import HealthResponse, SessionInfo, StrategyDescriptor

router = APIRouter()
# Live ingress shares the prefix (``/api/v1/live``) and the same strategy object.
router.include_router(live_router)


@router.get("/health", response_model=HealthResponse)
def health(
    repository: DatasetRepository = Depends(get_repository),
    service: ReplayService = Depends(get_replay_service),
) -> HealthResponse:
    sessions = service.sessions()
    return HealthResponse(
        status="ok",
        strategy_version=STRATEGY_VERSION,
        datasets_available=repository.available(),
        sessions_available=sum(1 for session in sessions if session["available"]),
    )


@router.get("/sessions", response_model=list[SessionInfo])
def list_sessions(
    service: ReplayService = Depends(get_replay_service),
) -> list[SessionInfo]:
    return [SessionInfo.model_validate(info) for info in service.sessions()]


@router.get("/strategy", response_model=StrategyDescriptor)
def describe_strategy() -> StrategyDescriptor:
    descriptor = strategy_descriptor()
    descriptor["availableSessions"] = [
        {"id": definition.id, "label": definition.label}
        for definition in SESSION_DEFINITIONS
    ]
    return StrategyDescriptor.model_validate(descriptor)


@router.get("/sessions/{session_id}/replay")
def get_replay(
    session_id: str,
    service: ReplayService = Depends(get_replay_service),
) -> JSONResponse:
    try:
        bundle = service.replay(session_id)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"Unknown session '{session_id}'") from None
    except FileNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from None
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None

    payload: dict[str, Any] = {
        "replaySchema": REPLAY_SCHEMA,
        "session": bundle.session,
        "frames": bundle.frames,
        "laps": bundle.laps,
        "summary": bundle.summary,
        "track": bundle.track,
        "strategy": bundle.strategy,
    }
    return JSONResponse(payload)
