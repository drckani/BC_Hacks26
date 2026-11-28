"""Longitudinal reference plant for replay simulation.

This module is the *plant*, not the controller. It reproduces the physics the
BC Hacks harness uses closely enough that a replay shows the same qualitative
dynamics: coasting decays speed through drag and rolling resistance, braking
follows the reference profile, and otherwise the car tracks the reference with a
bounded catch-up power.

Keeping the plant here (and not in the strategy package) is deliberate: the
controller must never depend on the simulator it is evaluated in. That is what
lets a future release swap this quasi-steady model for a full lapsim without
touching a single strategy file.
"""

from __future__ import annotations

from dataclasses import dataclass

from fsae_strategy.core.constants import (
    AIR_DENSITY_KG_M3,
    DC_POWER_LIMIT_KW,
    DRAG_AREA_M2,
    GRAVITY_M_S2,
    PACK_CAPACITY_KWH,
    PACK_CUTOFF_VOLTAGE_V,
    ROLLING_RESISTANCE,
    VEHICLE_MASS_KG,
)
from fsae_strategy.core.vehicle import PackModel, clamp

#: Auxiliary hotel load while coasting (dash, pumps, inverter idle).
COAST_AUX_POWER_KW = 0.15


@dataclass(frozen=True, slots=True)
class PlantOutput:
    """Vehicle state after one 100 ms plant step."""

    speed_kmh: float
    dc_power_kw: float
    bus_current_a: float
    bus_voltage_v: float
    soc_pct: float
    cum_energy_kwh: float
    #: Effective elapsed simulation time. Coasting costs lap time, so one control
    #: tick covers more wall time when the car is below the reference speed.
    elapsed_s: float


class CircuitPlant:
    """Quasi-steady longitudinal model with a series-resistance pack."""

    def __init__(self, *, pack: PackModel | None = None, ir_scale: float = 1.0) -> None:
        self._pack = (pack or PackModel()).with_ir_scale(ir_scale)
        self._speed_m_s = 0.0
        self._soc_pct = 100.0
        self._energy_kwh = 0.0

    @property
    def pack(self) -> PackModel:
        return self._pack

    def reset(self, *, soc_pct: float, speed_kmh: float) -> None:
        self._speed_m_s = max(1.0, speed_kmh / 3.6)
        self._soc_pct = clamp(soc_pct, 0.0, 100.0)
        self._energy_kwh = 0.0

    def update(
        self,
        *,
        ref_speed_kmh: float,
        ref_power_kw: float,
        throttle_pct: float,
        brake_pct: float,
        grade_pct: float,
        lift_cue: bool,
        dt_s: float,
    ) -> PlantOutput:
        if dt_s <= 0.0:
            # Zero-duration probe: report the current state without integrating.
            return PlantOutput(
                speed_kmh=self._speed_m_s * 3.6,
                dc_power_kw=0.0,
                bus_current_a=0.0,
                bus_voltage_v=self._pack.terminal_voltage(0.0, self._soc_pct),
                soc_pct=self._soc_pct,
                cum_energy_kwh=self._energy_kwh,
                elapsed_s=0.0,
            )

        ref_speed_m_s = max(1.0, ref_speed_kmh / 3.6)
        braking = brake_pct > 1.0

        if braking:
            self._speed_m_s = ref_speed_m_s
            dc_power_kw = 0.0
        elif lift_cue and throttle_pct > 5.0:
            self._speed_m_s = max(
                1.0, self._speed_m_s + self._coast_deceleration(grade_pct) * dt_s
            )
            dc_power_kw = COAST_AUX_POWER_KW
        else:
            # First-order tracking of the reference speed keeps the replay
            # readable without pretending to solve tyre dynamics.
            self._speed_m_s = 0.75 * self._speed_m_s + 0.25 * ref_speed_m_s
            deficit_m_s = max(0.0, ref_speed_m_s - self._speed_m_s)
            catchup_kw = min(
                12.0,
                (VEHICLE_MASS_KG * self._speed_m_s * deficit_m_s / dt_s) / 1000.0,
            )
            dc_power_kw = min(
                DC_POWER_LIMIT_KW, max(0.0, ref_power_kw) + 0.15 * catchup_kw
            )

        dc_power_kw = self._limit_by_voltage_floor(dc_power_kw)

        speed_ratio = clamp(
            self._speed_m_s / ref_speed_m_s,
            0.75,
            1.10,
        )
        elapsed_s = dt_s / speed_ratio
        energy_delta_kwh = dc_power_kw * elapsed_s / 3600.0
        self._energy_kwh += energy_delta_kwh
        self._soc_pct = max(
            0.0, self._soc_pct - (energy_delta_kwh / PACK_CAPACITY_KWH) * 100.0
        )

        return PlantOutput(
            speed_kmh=self._speed_m_s * 3.6,
            dc_power_kw=dc_power_kw,
            bus_current_a=self._pack.pack_current(dc_power_kw, self._soc_pct),
            bus_voltage_v=self._pack.terminal_voltage(dc_power_kw, self._soc_pct),
            soc_pct=self._soc_pct,
            cum_energy_kwh=self._energy_kwh,
            elapsed_s=elapsed_s,
        )

    def _limit_by_voltage_floor(self, power_kw: float) -> float:
        """Emulate the BMS power derate as the pack approaches its cutoff.

        Without this the replay can show a terminal voltage far below 392 V,
        which a real pack cannot deliver: the BMS would trip first.
        """
        ocv_v = self._pack.ocv(self._soc_pct)
        # Keep 3 V in hand so rounding can never draw the trace through the gate.
        target_v = PACK_CUTOFF_VOLTAGE_V + 3.0
        headroom_v = max(0.0, ocv_v - target_v)
        max_current_a = headroom_v / max(self._pack.internal_resistance_ohm, 1e-6)
        max_power_kw = (target_v * max_current_a) / 1000.0
        return min(power_kw, max_power_kw)

    def _coast_deceleration(self, grade_pct: float) -> float:
        drag_n = 0.5 * AIR_DENSITY_KG_M3 * DRAG_AREA_M2 * self._speed_m_s**2
        rolling_n = ROLLING_RESISTANCE * VEHICLE_MASS_KG * GRAVITY_M_S2
        grade_n = VEHICLE_MASS_KG * GRAVITY_M_S2 * grade_pct / 100.0
        return -(drag_n + rolling_n + grade_n) / VEHICLE_MASS_KG
