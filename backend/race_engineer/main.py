"""ASGI entry point: ``uvicorn race_engineer.main:app``.

Run from the repository root (see ``make api``). The API is stateless apart from
deterministic replay caches; it can be scaled horizontally without coordination.
"""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from . import __version__
from .api.dependencies import get_replay_service
from .api.routes import router
from .config import Settings

settings = Settings.load()


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Warm the replay cache off the event loop so a restart does not make the
    # first request pay 12 s per session.
    get_replay_service().warm()
    yield


app = FastAPI(
    lifespan=lifespan,
    title="FSAE Race Engineer Platform",
    version=__version__,
    description=(
        "Energy strategy, driver cueing and replay analysis for a Formula Student "
        "Electric endurance stint. The strategy engine is evaluated server-side; "
        "the cockpit and the engineering dashboard are two views of one run."
    ),
)

# GZip matters here: a 22-lap 10 Hz replay payload is ~8 MB of JSON and ~600 kB
# compressed, which keeps the cockpit responsive on a pit-wall laptop.
app.add_middleware(GZipMiddleware, minimum_size=1024)
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.allowed_origins),
    allow_methods=["GET"],
    allow_headers=["*"],
)

app.include_router(router, prefix=settings.api_prefix)


@app.get("/", include_in_schema=False)
def root() -> dict[str, str]:
    return {
        "service": "fsae-race-engineer",
        "docs": "/docs",
        "api": settings.api_prefix,
    }
