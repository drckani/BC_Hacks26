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
#: Calibrated time-optimal reserve used as the engineering default target.
TARGET_FINISH_SOC_PCT = 5.0

# --- Vehicle longitudinal model (used by the reference plant) --------------
VEHICLE_MASS_KG = 295.0
AIR_DENSITY_KG_M3 = 1.225
DRAG_AREA_M2 = 1.15
ROLLING_RESISTANCE = 0.015
GRAVITY_M_S2 = 9.81
