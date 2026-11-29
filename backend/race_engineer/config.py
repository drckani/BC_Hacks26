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
    #: Browser origins allowed to call the API. A wildcard is wrong even for a
    #: read-only replay API: it lets any page on the pit-wall laptop read the
    #: team telemetry. The default is the local dev-server origin; set
    #: FSAE_CORS_ORIGINS (comma separated) for a real deployment.
    allowed_origins: tuple[str, ...] = field(
        default_factory=lambda: _env_origins(
            "FSAE_CORS_ORIGINS",
            ("http://localhost:3000", "http://127.0.0.1:3000"),
        )
    )
    api_prefix: str = "/api/v1"

    @classmethod
    def load(cls) -> Settings:
        return cls()
