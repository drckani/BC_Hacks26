"""BC Hacks compatibility layer.

The competition requires a standalone module exposing ``step(telemetry, track)``.
That requirement is a *transport detail*, not an architecture decision: this
adapter owns the dictionary marshalling and nothing else. All control logic
lives in :class:`~fsae_strategy.engine.StrategyEngine`.

If a future release exposes a different competition interface, only this file
changes.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .engine import StrategyEngine


class BC_HacksSubmission:
    """Thin, stateful wrapper that satisfies the BC Hacks submission contract."""

    def __init__(self, engine: StrategyEngine | None = None) -> None:
        self._engine = engine or StrategyEngine()

    @property
    def engine(self) -> StrategyEngine:
        return self._engine

    def reset(self) -> None:
        self._engine.reset()

    def step(self, telemetry: Mapping[str, Any], track: Mapping[str, Any]) -> dict[str, int]:
        """Execute one 10 Hz control cycle. Must stay well under 100 ms."""
        return self._engine.step_payload(telemetry, track)


def build_submission() -> BC_HacksSubmission:
    return BC_HacksSubmission()
