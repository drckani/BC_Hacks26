"""Runtime configuration for the platform API.

Environment variables are read once at import time and exposed as an immutable
object, so routing and tests can override configuration without globals.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def _env_path(key: str, default: Path) -> Path:
    raw = os.environ.get(key)
    return Path(raw).expanduser().resolve() if raw else default


def _env_origins(key: str, default: tuple[str, ...]) -> tuple[str, ...]:
    raw = os.environ.get(key)
    if not raw:
        return default
    return tuple(part.strip() for part in raw.split(",") if part.strip())


@dataclass(frozen=True, slots=True)
class Settings:
    datasets_dir: Path = field(default_factory=lambda: _env_path("FSAE_DATASETS_DIR", REPO_ROOT / "datasets"))
    #: The API is read-only telemetry replay; wildcard CORS keeps the Vite
    #: dev-server preview and a future pit-wall client simple to run locally.
    allowed_origins: tuple[str, ...] = field(
        default_factory=lambda: _env_origins("FSAE_CORS_ORIGINS", ("*",))
    )
    api_prefix: str = "/api/v1"

    @classmethod
    def load(cls) -> Settings:
        return cls()
