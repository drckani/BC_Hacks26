"""Replay orchestration and memoisation.

Building a replay runs the full closed-loop simulation twice (strategy and
baseline), which costs well under a second per session. Results are immutable
and deterministic, so they are cached for the life of the process: the UI can
then scrub at 60 fps over HTTP-refreshed sessions without touching Python.
"""

from __future__ import annotations

import threading
from typing import Any

from ..datasets import DatasetRepository
from ..simulation.runner import ReplayBundle, ReplayRunner


class ReplayService:
    def __init__(self, repository: DatasetRepository, runner: ReplayRunner | None = None) -> None:
        self._repository = repository
        self._runner = runner or ReplayRunner()
        self._cache: dict[str, ReplayBundle] = {}
        self._lock = threading.Lock()

    def sessions(self) -> list[dict[str, Any]]:
        return self._repository.session_infos()

    def replay(self, session_id: str) -> ReplayBundle:
        with self._lock:
            cached = self._cache.get(session_id)
        if cached is not None:
            return cached

        dataset = self._repository.load(session_id)
        track = self._repository.track()
        bundle = self._runner.run(dataset, track)
        with self._lock:
            self._cache[session_id] = bundle
        return bundle
