"""Signal conditioning for noisy 10 Hz telemetry.

The HID judging lap deliberately injects voltage/current spikes. Both the
driver cue and the energy projection must be immune to them, otherwise the
cockpit strobes and the budget oscillates. Filtering therefore happens once at
the boundary and every downstream module consumes the filtered view.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..core.types import FilteredTelemetry, TelemetrySample
from ..core.vehicle import clamp


@dataclass(frozen=True, slots=True)
class FilterConfig:
    #: EMA coefficient. 0.25 at 10 Hz gives a ~0.4 s time constant: fast enough
    #: for a driver cue, slow enough to reject single-sample spikes.
    alpha: float = 0.25
    #: A raw value further than this from the running estimate is treated as a
    #: spike and clamped rather than trusted.
    max_voltage_step_v: float = 8.0
    max_current_step_a: float = 120.0
    #: Current is noisier than voltage; smooth it harder for power displays.
    current_alpha: float = 0.18


class TelemetryFilter:
    """Stateful exponential filter with explicit spike rejection."""

    def __init__(self, config: FilterConfig | None = None) -> None:
        self._config = config or FilterConfig()
        self.reset()

    @property
    def config(self) -> FilterConfig:
        return self._config

    def reset(self) -> None:
        self._voltage: float | None = None
        self._current: float | None = None
        self._min_voltage = float("inf")

    def update(self, sample: TelemetrySample) -> FilteredTelemetry:
        cfg = self._config
        voltage = self._smooth(
            previous=self._voltage,
            raw=sample.bus_voltage_v,
            alpha=cfg.alpha,
            max_step=cfg.max_voltage_step_v,
        )
        current = self._smooth(
            previous=self._current,
            raw=max(0.0, sample.bus_current_a),
            alpha=cfg.current_alpha,
            max_step=cfg.max_current_step_a,
        )
        self._voltage = voltage
        self._current = current
        self._min_voltage = min(self._min_voltage, voltage) if voltage > 0 else self._min_voltage

        # A measured terminal voltage is only meaningful above ~300 V; below
        # that we are looking at a dropout, not the pack.
        power_kw = voltage * current / 1000.0 if voltage > 300.0 else 0.0
        min_voltage = self._min_voltage if self._min_voltage != float("inf") else 0.0
        return FilteredTelemetry(
            voltage_v=voltage,
            current_a=current,
            power_kw=clamp(power_kw, 0.0, 200.0),
            min_voltage_v=min_voltage,
        )

    @staticmethod
    def _smooth(*, previous: float | None, raw: float, alpha: float, max_step: float) -> float:
        if previous is None:
            return max(0.0, raw)
        bounded = clamp(raw, previous - max_step, previous + max_step)
        return previous + alpha * (bounded - previous)
