"""Replay orchestration, memoisation and a disk cache.

Building a replay runs the closed-loop simulation twice (strategy and baseline)
and takes 11-15 s for a 22-lap session. Results are deterministic, so the JSON
payload is cached twice: in memory for the life of the process, and on disk so a
restart does not pay for it again. The disk copy is what makes a warm start
serve the first request in about a second instead of fifteen.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import os
import threading
from pathlib import Path
from typing import Any

from ..datasets import DatasetRepository
from ..simulation.runner import (
    REPLAY_SCHEMA,
    ReplayBundle,
    ReplayRunner,
    strategy_descriptor,
)

DEFAULT_CACHE_DIR = Path(
    os.environ.get("FSAE_REPLAY_CACHE_DIR", Path(__file__).resolve().parents[3] / ".cache" / "replays")
)


def bundle_payload(bundle: ReplayBundle) -> dict[str, Any]:
    """The exact JSON body the route serves."""
    return {
        "replaySchema": REPLAY_SCHEMA,
        "session": bundle.session,
        "frames": bundle.frames,
        "laps": bundle.laps,
        "summary": bundle.summary,
        "track": bundle.track,
        "strategy": bundle.strategy,
    }


def bundle_from_payload(payload: dict[str, Any]) -> ReplayBundle:
    return ReplayBundle(
        session=payload["session"],
        frames=payload["frames"],
        laps=payload["laps"],
        summary=payload["summary"],
        track=payload["track"],
        strategy=payload["strategy"],
    )


class ReplayService:
    def __init__(
        self,
        repository: DatasetRepository,
        runner: ReplayRunner | None = None,
        cache_dir: Path | None = None,
    ) -> None:
        self._repository = repository
        self._runner = runner or ReplayRunner()
        self._cache: dict[str, ReplayBundle] = {}
        self._payloads: dict[str, dict[str, Any]] = {}
        self._lock = threading.Lock()
        self._cache_dir = cache_dir if cache_dir is not None else DEFAULT_CACHE_DIR
        # A replay is only valid for the strategy configuration that built it.
        # Keying the disk cache by session id alone served yesterday's 5 %
        # budget next to today's 13 % dashboard after any policy change.
        descriptor = strategy_descriptor()
        fingerprint = hashlib.sha1(
            json.dumps(
                {"schema": REPLAY_SCHEMA, "strategy": descriptor},
                sort_keys=True,
                default=str,
            ).encode("utf-8")
        ).hexdigest()[:12]
        self._cache_key = fingerprint

    @property
    def cache_dir(self) -> Path:
        return self._cache_dir

    def sessions(self) -> list[dict[str, Any]]:
        return self._repository.session_infos()

    # ------------------------------------------------------------------ cache
    def _path(self, session_id: str) -> Path:
        safe = "".join(char if char.isalnum() or char in "-_" else "_" for char in session_id)
        return self._cache_dir / f"{safe}-{self._cache_key}.json.gz"

    def _read_disk(self, session_id: str) -> dict[str, Any] | None:
        path = self._path(session_id)
        if not path.is_file():
            return None
        try:
            with gzip.open(path, "rt", encoding="utf-8") as handle:
                return json.load(handle)
        except (OSError, ValueError):
            # A truncated cache file is not worth a failed request: rebuild it.
            return None

    def _write_disk(self, session_id: str, payload: dict[str, Any]) -> None:
        path = self._path(session_id)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary = path.with_suffix(".tmp")
            with gzip.open(temporary, "wt", encoding="utf-8") as handle:
                json.dump(payload, handle, separators=(",", ":"))
            temporary.replace(path)
        except OSError:
            # A read-only checkout must still work; the cache is an optimisation.
            return

    # ------------------------------------------------------------------ public
    def payload(self, session_id: str) -> dict[str, Any]:
        """JSON-ready replay for one session, from the fastest source available."""
        with self._lock:
            cached = self._payloads.get(session_id)
        if cached is not None:
            return cached

        payload = self._read_disk(session_id)
        if payload is None:
            bundle = self.replay(session_id)
            payload = bundle_payload(bundle)
            self._write_disk(session_id, payload)
        with self._lock:
            self._payloads[session_id] = payload
        return payload

    def replay(self, session_id: str) -> ReplayBundle:
        with self._lock:
            cached = self._cache.get(session_id)
        if cached is not None:
            return cached

        payload = self._read_disk(session_id)
        if payload is not None:
            bundle = bundle_from_payload(payload)
        else:
            dataset = self._repository.load(session_id)
            track = self._repository.track()
            bundle = self._runner.run(dataset, track)
        with self._lock:
            self._cache[session_id] = bundle
        return bundle

    def warm(self, *, background: bool = True) -> None:
        """Populate the cache for every published session.

        Runs in a daemon thread at startup: a cold build is ~12 s per session and
        blocking the event loop (or the port) for a minute would make the first
        visit look broken.
        """

        def _run() -> None:
            for info in self.sessions():
                if not info.get("available"):
                    continue
                try:
                    self.payload(info["id"])
                except (FileNotFoundError, KeyError, ValueError):
                    continue

        if not background:
            _run()
            return
        threading.Thread(target=_run, name="replay-warm", daemon=True).start()
