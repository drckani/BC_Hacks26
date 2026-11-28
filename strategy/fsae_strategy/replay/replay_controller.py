"""Transport-agnostic replay clock.

The web client runs its own animation loop for smoothness, but the canonical
playback semantics (speed clamping, scrubbing, stepping, end-of-run behaviour)
live here so they are testable and documented. A future native/pit-wall client
can reuse this class directly.
"""

from __future__ import annotations

from enum import StrEnum


class PlaybackState(StrEnum):
    PLAYING = "PLAYING"
    PAUSED = "PAUSED"


class ReplayController:
    """Frame-indexed playback controller for a fixed-rate telemetry trace."""

    MIN_SPEED = 0.25
    MAX_SPEED = 8.0

    def __init__(
        self,
        frame_count: int,
        *,
        sample_rate_hz: float = 10.0,
        speed: float = 1.0,
    ) -> None:
        if frame_count < 1:
            raise ValueError("ReplayController requires at least one frame")
        self._frame_count = frame_count
        self._sample_rate_hz = sample_rate_hz
        self._speed = self._clamp_speed(speed)
        self._index = 0
        self._state = PlaybackState.PAUSED
        self._accumulator_s = 0.0

    # ------------------------------------------------------------------ properties
    @property
    def frame_count(self) -> int:
        return self._frame_count

    @property
    def index(self) -> int:
        return self._index

    @property
    def state(self) -> PlaybackState:
        return self._state

    @property
    def is_playing(self) -> bool:
        return self._state is PlaybackState.PLAYING

    @property
    def speed(self) -> float:
        return self._speed

    @property
    def progress(self) -> float:
        return self._index / (self._frame_count - 1)

    @property
    def at_end(self) -> bool:
        return self._index >= self._frame_count - 1

    # ------------------------------------------------------------------ commands
    def play(self) -> None:
        if self.at_end:
            self._index = 0
        self._state = PlaybackState.PLAYING
        self._accumulator_s = 0.0

    def pause(self) -> None:
        self._state = PlaybackState.PAUSED

    def toggle(self) -> None:
        self.pause() if self.is_playing else self.play()

    def set_speed(self, speed: float) -> None:
        self._speed = self._clamp_speed(speed)

    def seek(self, index: int) -> None:
        self._index = max(0, min(self._frame_count - 1, int(index)))
        self._accumulator_s = 0.0

    def seek_progress(self, progress: float) -> None:
        bounded = max(0.0, min(1.0, progress))
        self.seek(round(bounded * (self._frame_count - 1)))

    def step(self, frames: int = 1) -> None:
        self.pause()
        self.seek(self._index + frames)

    def reset(self) -> None:
        self._state = PlaybackState.PAUSED
        self.seek(0)

    def advance(self, wall_dt_s: float) -> int:
        """Advance by elapsed wall time; returns the new frame index."""
        if not self.is_playing or wall_dt_s <= 0.0:
            return self._index
        self._accumulator_s += wall_dt_s * self._speed
        frame_period_s = 1.0 / self._sample_rate_hz
        whole_frames = int(self._accumulator_s / frame_period_s)
        if whole_frames > 0:
            self._accumulator_s -= whole_frames * frame_period_s
            self._index = min(self._frame_count - 1, self._index + whole_frames)
        if self.at_end:
            self._state = PlaybackState.PAUSED
            self._accumulator_s = 0.0
        return self._index

    # ------------------------------------------------------------------ internals
    @classmethod
    def _clamp_speed(cls, speed: float) -> float:
        return max(cls.MIN_SPEED, min(cls.MAX_SPEED, float(speed)))
