"""Electrical model of the HV accumulator.

The model is deliberately simple (open-circuit voltage lookup + series
resistance) because it is only used for *estimating* the state the driver will
see. A future version can replace :class:`PackModel` with a
temperature/age-dependent equivalent-circuit model without touching callers.
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import pairwise
from math import isfinite, sqrt

from .constants import (
    PACK_CAPACITY_KWH,
    PACK_INTERNAL_RESISTANCE_OHM,
    PACK_MAX_VOLTAGE_V,
)

#: (state_of_charge_fraction, open_circuit_voltage_v) breakpoints for a
#: 140s2p pack. Transcribed from the challenge brief's voltage envelope.
SOC_OCV_CURVE: tuple[tuple[float, float], ...] = (
    (0.00, 392.0),
    (0.05, 448.0),
    (0.15, 476.0),
    (0.50, 508.0),
    (0.85, 556.0),
    (1.00, 588.0),
)


def clamp(value: float, low: float, high: float) -> float:
    """Clamp ``value`` into ``[low, high]``; NaN collapses to ``low``."""
    if not isfinite(value):
        return low
    return max(low, min(high, value))


def open_circuit_voltage(soc_pct: float) -> float:
    """Linearly interpolate the pack OCV for a state of charge in percent."""
    soc = clamp(soc_pct / 100.0, 0.0, 1.0)
    for (s0, v0), (s1, v1) in pairwise(SOC_OCV_CURVE):
        if s0 <= soc <= s1:
            span = s1 - s0
            ratio = 0.0 if span == 0.0 else (soc - s0) / span
            return v0 + ratio * (v1 - v0)
    return PACK_MAX_VOLTAGE_V


@dataclass(frozen=True, slots=True)
class PackModel:
    """Series-resistance pack model used for sag and current estimates."""

    capacity_kwh: float = PACK_CAPACITY_KWH
    internal_resistance_ohm: float = PACK_INTERNAL_RESISTANCE_OHM

    def with_ir_scale(self, scale: float) -> PackModel:
        """Return a copy with internal resistance scaled (edge-case testing)."""
        return PackModel(
            capacity_kwh=self.capacity_kwh,
            internal_resistance_ohm=self.internal_resistance_ohm * scale,
        )

    def ocv(self, soc_pct: float) -> float:
        return open_circuit_voltage(soc_pct)

    def pack_current(self, power_kw: float, soc_pct: float) -> float:
        """Solve ``P = V_ocv * I - I^2 * R`` for the positive bus current.

        Traction power is positive. The quadratic keeps the estimate stable as
        the pack approaches its voltage floor, where a naive ``P / V`` model
        would over-predict current.
        """
        r_int = max(self.internal_resistance_ohm, 1e-6)
        v_ocv = self.ocv(soc_pct)
        power_w = max(0.0, power_kw) * 1000.0
        discriminant = max(0.0, v_ocv * v_ocv - 4.0 * r_int * power_w)
        return (v_ocv - sqrt(discriminant)) / (2.0 * r_int)

    def terminal_voltage(self, power_kw: float, soc_pct: float) -> float:
        r_int = max(self.internal_resistance_ohm, 1e-6)
        v_ocv = self.ocv(soc_pct)
        return v_ocv - self.pack_current(power_kw, soc_pct) * r_int
