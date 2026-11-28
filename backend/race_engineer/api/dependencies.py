"""FastAPI dependency wiring.

Singletons are created once per process so dataset parsing and replay caches are
shared across requests.
"""

from __future__ import annotations

from functools import lru_cache

from ..config import Settings
from ..datasets import DatasetRepository
from ..services.replay_service import ReplayService


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings.load()


@lru_cache(maxsize=1)
def get_repository() -> DatasetRepository:
    return DatasetRepository(get_settings().datasets_dir)


@lru_cache(maxsize=1)
def get_replay_service() -> ReplayService:
    return ReplayService(get_repository())
