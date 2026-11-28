#!/usr/bin/env python3
"""BC Hacks submission entry point.

The competition only requires ``step(telemetry, track)``. This file is the
transport: it imports the platform's strategy engine and forwards every call.
There is no control logic here on purpose — the same engine drives the race
engineer platform, so what the judges run is exactly what the cockpit shows.

Run the organiser harness from the repository root::

    python test.py --strategy team_submission.py --data-dir datasets
"""

from __future__ import annotations

import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent
_STRATEGY_ROOT = _REPO_ROOT / "strategy"
if str(_STRATEGY_ROOT) not in sys.path:
    sys.path.insert(0, str(_STRATEGY_ROOT))

from fsae_strategy.bc_hacks import BC_HacksSubmission, build_submission  # noqa: E402

_submission = build_submission()


def step(telemetry: dict, track: dict) -> dict:
    """Called at 10 Hz. Returns ``{"lift_cue": 0 | 1}``."""
    return _submission.step(telemetry, track)


def reset() -> None:
    """Optional: the harness reloads this module per scenario anyway."""
    _submission.reset()


__all__ = ["step", "reset", "BC_HacksSubmission", "build_submission"]
