"""Reusable hysteresis / latch primitive.

Used wherever a threshold decision must not chatter: budget save-mode, driver
cue authority, future thermal derating. One implementation, one set of
semantics, tested once.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class HysteresisConfig:
    #: Signal must reach this value to switch ON.
    enter_threshold: float
    #: Signal must fall to this value to switch OFF. Must be <= enter_threshold.
    exit_threshold: float
    #: Minimum seconds between state changes; 0 disables the dwell guard.
    min_dwell_s: float = 0.0


class HysteresisController:
    """Boolean latch with separate enter/exit thresholds and dwell time."""

    def __init__(self, config: HysteresisConfig, *, initial: bool = False) -> None:
        if config.exit_threshold > config.enter_threshold:
            raise ValueError("exit_threshold must be <= enter_threshold")
        self._config = config
        self.reset(initial)

    @property
    def config(self) -> HysteresisConfig:
        return self._config

    @property
    def active(self) -> bool:
        return self._active

    def reset(self, active: bool = False) -> None:
        self._active = active
        self._last_change_s: float | None = None

    def update(self, value: float, now_s: float) -> bool:
        cfg = self._config
        dwell_satisfied = (
            cfg.min_dwell_s <= 0.0
            or self._last_change_s is None
            or (now_s - self._last_change_s) >= cfg.min_dwell_s
        )
        if not self._active and value >= cfg.enter_threshold and dwell_satisfied:
            self._active = True
            self._last_change_s = now_s
        elif self._active and value <= cfg.exit_threshold and dwell_satisfied:
            self._active = False
            self._last_change_s = now_s
        return self._active
