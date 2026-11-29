"""Single source of truth for vehicle, pack and competition constants.

All values are transcribed from the BC Hacks FSAE EV challenge brief so that the
strategy engine, the reference plant, the synthetic datasets and the BC Hacks
adapter cannot silently drift apart. Changing a vehicle parameter should only
ever require touching this module.
"""

from __future__ import annotations

# --- Competition format -----------------------------------------------------
TOTAL_LAPS = 22
LAP_LENGTH_M = 993.85

#: The strategy is evaluated at 10 Hz; the BC Hacks harness calls ``step`` at
#: this period. Keeping the rate here lets replay and evaluation agree.
CONTROL_RATE_HZ = 10.0
CONTROL_PERIOD_S = 1.0 / CONTROL_RATE_HZ

#: Distance before a braking zone at which the brake lamp takes over. The lift
#: opens earlier than this and is handed over to the brake here, so the driver
#: is always told to lift before being told to brake. The planner and the brake
#: lamp read this one value; two copies drifted apart is how the lift cue ended
#: up aimed at the inside of the brake window.
BRAKE_CUE_LEAD_M = 12.0

# --- Accumulator (140s2p Molicel P50B, 5.04 kWh nominal) --------------------
PACK_CAPACITY_KWH = 5.04
PACK_MAX_VOLTAGE_V = 588.0
PACK_NOMINAL_VOLTAGE_V = 504.0
PACK_CUTOFF_VOLTAGE_V = 392.0
PACK_INTERNAL_RESISTANCE_OHM = 0.50

# --- Powertrain -------------------------------------------------------------
DC_POWER_LIMIT_KW = 75.0
MOTOR_PEAK_TORQUE_NM = 150.0

# --- Competition safety limits ---------------------------------------------
#: Hard BMS / rules thresholds. The platform treats these as non-negotiable.
MIN_FINISH_SOC_PCT = 2.0
#: Planned finish reserve, used by every layer that plans or explains the stint:
#: the budget, the predictor's prior, the voltage forecast and the API
#: descriptor. The 5 % time-optimal calibration in the brief is a reference
#: dataset's finish, not a usable policy for this pack: at 3.4 % SoC the pack's
#: open-circuit voltage is still ~445 V, but a ~130 A demand at 0.50 ohm sags the
#: terminals below the 392 V cutoff. 13 % measured as the lowest plan that keeps
#: the sag clear of the gate for the whole stint.
TARGET_FINISH_SOC_PCT = 13.0

# --- Vehicle longitudinal model (used by the reference plant) --------------
VEHICLE_MASS_KG = 295.0
AIR_DENSITY_KG_M3 = 1.225
DRAG_AREA_M2 = 1.15
ROLLING_RESISTANCE = 0.015
GRAVITY_M_S2 = 9.81

# --- Pack voltage characteristic -------------------------------------------
#: Open-circuit voltage against state of charge, from the pack datasheet
#: (140s2p Molicel P50B: 2.80 V/cell at 0 % = 392 V, 4.20 V/cell at 100 % = 588 V).
#: The rules gate on *terminal* voltage, so the planner needs the open-circuit
#: curve to separate "the pack is empty" from "the pack is sagging under load".
PACK_OCV_SOC_BREAKPOINTS = (0.0, 5.0, 15.0, 50.0, 85.0, 100.0)
PACK_OCV_VOLTAGE_BREAKPOINTS = (392.0, 448.0, 476.0, 508.0, 556.0, 588.0)


def open_circuit_voltage(soc_pct: float) -> float:
    """Piecewise-linear pack open-circuit voltage for a state of charge."""
    soc = 0.0 if soc_pct != soc_pct else min(100.0, max(0.0, soc_pct))
    points = PACK_OCV_SOC_BREAKPOINTS
    volts = PACK_OCV_VOLTAGE_BREAKPOINTS
    if soc <= points[0]:
        return volts[0]
    if soc >= points[-1]:
        return volts[-1]
    for index in range(1, len(points)):
        if soc <= points[index]:
            span = points[index] - points[index - 1]
            ratio = (soc - points[index - 1]) / span if span > 0 else 0.0
            return volts[index - 1] + (volts[index] - volts[index - 1]) * ratio
    return volts[-1]


def open_circuit_slope(soc_pct: float) -> float:
    """dV/dSoC in volts per percentage point, used to price a voltage shortfall."""
    soc = min(99.0, max(1.0, soc_pct))
    high = open_circuit_voltage(soc + 1.0)
    low = open_circuit_voltage(soc - 1.0)
    return max(0.5, (high - low) / 2.0)
