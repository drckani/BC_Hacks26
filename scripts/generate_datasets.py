#!/usr/bin/env python3
"""Generate the platform's reference datasets.

Why this exists
---------------
The BC Hacks organisers distribute the reference telemetry separately from the
repository, so this script can produce a reproducible *synthetic* set with the
published column contract for local development.

It writes to ``datasets_synthetic/``, never to ``datasets/``: that directory is
reserved for the organiser CSVs, and a generator run must never be able to
overwrite them. Point ``--output`` somewhere else if you want another location.

Physics
-------
The track is a schematic FS-style circuit solved with a quasi-steady speed
profile (lateral grip limit forward/backward pass). Each stint is then integrated
at 10 Hz with a point-mass longitudinal model, an inverter efficiency and a
series-resistance pack. Total stint energy is calibrated to the figure quoted in
the challenge brief for each scenario.

This script is deterministic: same inputs, same bytes out.
"""

from __future__ import annotations

import argparse
import csv
import math
import random
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = REPO_ROOT / "datasets_synthetic"
OFFICIAL_DATASETS_DIR = REPO_ROOT / "datasets"
STRATEGY_ROOT = REPO_ROOT / "strategy"

import sys

if str(STRATEGY_ROOT) not in sys.path:  # noqa: E402 - path bootstrap for CLI use
    sys.path.insert(0, str(STRATEGY_ROOT))

from fsae_strategy.core.constants import (  # noqa: E402
    AIR_DENSITY_KG_M3,
    DRAG_AREA_M2,
    GRAVITY_M_S2,
    LAP_LENGTH_M,
    PACK_CAPACITY_KWH,
    ROLLING_RESISTANCE,
    VEHICLE_MASS_KG,
)
from fsae_strategy.core.vehicle import PackModel, clamp  # noqa: E402

LAP_POINTS = int(round(LAP_LENGTH_M))
SAMPLE_PERIOD_S = 0.1
DRIVETRAIN_EFFICIENCY = 0.90
AUX_POWER_KW = 0.30
WHEEL_RADIUS_M = 0.203
FINAL_DRIVE = 3.55

# Longitudinal grip: a modest aero package is assumed, no regen (rules).
A_LAT_MAX = 1.45 * GRAVITY_M_S2
A_BRAKE_MAX = 1.55 * GRAVITY_M_S2
TOP_SPEED_M_S = 31.0

COLUMNS = [
    "time_s",
    "lap",
    "stint_phase",
    "lap_time_s",
    "lap_distance_m",
    "total_distance_m",
    "speed_kmh",
    "motor_rpm",
    "throttle_pct",
    "brake_pct",
    "lift_and_coast_active",
    "motor_torque_nm",
    "dc_power_kw",
    "bus_voltage_v",
    "bus_current_a",
    "soc_pct",
    "cum_energy_kwh",
    "pos_x_m",
    "pos_z_m",
    "g_lat",
    "g_long",
]


@dataclass(frozen=True)
class Corner:
    start_m: int
    length_m: int
    radius_m: int


#: Schematic lap: two long straights, four medium corners and two hairpins.
CORNERS: tuple[Corner, ...] = (
    Corner(55, 55, 18),
    Corner(190, 62, 30),
    Corner(350, 48, 22),
    Corner(500, 70, 42),
    Corner(675, 44, 15),
    Corner(815, 58, 26),
)


@dataclass(frozen=True)
class TrackGeometry:
    curvature: list[float]
    radius: list[float]
    ref_speed_m_s: list[float]
    braking: list[bool]
    dist_to_brake: list[float]
    pos_x: list[float]
    pos_z: list[float]
    grade_pct: list[float]
    sector: list[int]


def _acceleration_limit(speed_m_s: float) -> float:
    """Traction-limited longitudinal acceleration at a given speed."""
    if speed_m_s < 1.0:
        return 9.0
    available = 75_000.0 / (VEHICLE_MASS_KG * speed_m_s)
    return clamp(min(9.0, available), 1.0, 9.0)


def build_track() -> TrackGeometry:
    n = LAP_POINTS
    curvature = [0.0] * n
    radius = [0.0] * n
    for corner in CORNERS:
        for offset in range(corner.length_m):
            index = (corner.start_m + offset) % n
            curvature[index] = 1.0 / corner.radius_m
            radius[index] = float(corner.radius_m)

    ref_speed = [TOP_SPEED_M_S] * n
    for index in range(n):
        if curvature[index] > 0.0:
            ref_speed[index] = min(
                TOP_SPEED_M_S, math.sqrt(A_LAT_MAX / curvature[index])
            )

    # Forward (traction) and backward (braking) passes over the closed lap.
    for _ in range(4):
        for index in range(1, n):
            ref_speed[index] = min(
                ref_speed[index],
                math.sqrt(ref_speed[index - 1] ** 2 + 2.0 * _acceleration_limit(ref_speed[index - 1])),
            )
        ref_speed[0] = min(
            ref_speed[0],
            math.sqrt(ref_speed[-1] ** 2 + 2.0 * _acceleration_limit(ref_speed[-1])),
        )
        for index in range(n - 2, -1, -1):
            ref_speed[index] = min(
                ref_speed[index],
                math.sqrt(ref_speed[index + 1] ** 2 + 2.0 * A_BRAKE_MAX),
            )
        ref_speed[-1] = min(
            ref_speed[-1],
            math.sqrt(ref_speed[0] ** 2 + 2.0 * A_BRAKE_MAX),
        )

    braking = [False] * n
    for index in range(n - 1):
        if ref_speed[index + 1] < ref_speed[index] - 0.02:
            braking[index] = True
    if ref_speed[0] < ref_speed[-1] - 0.02:
        braking[-1] = True

    first_brake = braking.index(True) if any(braking) else 0
    last_brake = max((i for i, flag in enumerate(braking) if flag), default=0)
    dist_to_brake = [0.0] * n
    next_brake: int | None = None
    for index in range(n - 1, -1, -1):
        if braking[index]:
            next_brake = index
            dist_to_brake[index] = 0.0
        elif next_brake is not None:
            dist_to_brake[index] = float(next_brake - index)
        else:
            dist_to_brake[index] = float(n - index + first_brake)
    if not any(braking):  # pragma: no cover - degenerate track safety
        dist_to_brake = [float(n)] * n
    _ = last_brake

    # Schematic closed centreline. Heading integrates curvature, then the
    # closure error is removed linearly so the map draws as a clean loop.
    pos_x = [0.0] * n
    pos_z = [0.0] * n
    heading = math.radians(90.0)
    for index in range(1, n):
        heading += curvature[index] * 1.0
        pos_x[index] = pos_x[index - 1] + math.cos(heading)
        pos_z[index] = pos_z[index - 1] + math.sin(heading)
    closure_x, closure_z = pos_x[-1] + math.cos(heading) - pos_x[0], pos_z[-1]
    pos_x = [x - closure_x * index / n for index, x in enumerate(pos_x)]
    pos_z = [z - closure_z * index / n for index, z in enumerate(pos_z)]
    scale = 100.0 / max(1.0, max(max(abs(x) for x in pos_x), max(abs(z) for z in pos_z)))
    pos_x = [round(x * scale, 2) for x in pos_x]
    pos_z = [round(z * scale, 2) for z in pos_z]

    grade = [round(1.6 * math.sin(2.0 * math.pi * index / n), 3) for index in range(n)]
    sector = [1 if index < n / 3 else 2 if index < 2 * n / 3 else 3 for index in range(n)]
    return TrackGeometry(
        curvature=curvature,
        radius=radius,
        ref_speed_m_s=ref_speed,
        braking=braking,
        dist_to_brake=dist_to_brake,
        pos_x=pos_x,
        pos_z=pos_z,
        grade_pct=grade,
        sector=sector,
    )


def write_track(track: TrackGeometry, destination: Path) -> None:
    with destination.open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "distance_m",
                "sector",
                "grade_pct",
                "curvature_inv_m",
                "corner_radius_m",
                "ref_speed_kmh",
                "braking_zone",
                "dist_to_next_brake_m",
                "approach_length_m",
                "pos_x_m",
                "pos_z_m",
            ]
        )
        for index in range(LAP_POINTS):
            writer.writerow(
                [
                    index,
                    track.sector[index],
                    track.grade_pct[index],
                    round(track.curvature[index], 6),
                    round(track.radius[index], 2),
                    round(track.ref_speed_m_s[index] * 3.6, 2),
                    1 if track.braking[index] else 0,
                    round(track.dist_to_brake[index], 1),
                    60.0,
                    track.pos_x[index],
                    track.pos_z[index],
                ]
            )


@dataclass(frozen=True)
class StintRecipe:
    name: str
    filename: str
    laps: int
    start_lap: int
    pace: float
    lift_zone_indices: tuple[int, ...]
    coast_length_m: float
    lift_from_lap: int
    energy_target_kwh: float | None
    soc_start: float | None
    soc_final: float | None
    noise: float = 0.0
    ir_scale: float = 1.0


#: Calibrated to the totals published in the challenge brief where possible.
RECIPES: tuple[StintRecipe, ...] = (
    StintRecipe(
        name="unmanaged",
        filename="BC_Hacks_unmanaged_energy.csv",
        laps=22,
        start_lap=1,
        pace=1.02,
        lift_zone_indices=(),
        coast_length_m=0.0,
        lift_from_lap=1,
        energy_target_kwh=4.70,
        soc_start=None,
        soc_final=0.28,
    ),
    StintRecipe(
        name="lift_coast",
        filename="BC_Hacks_Lift_and_cost.csv",
        laps=22,
        start_lap=1,
        pace=1.0,
        lift_zone_indices=(0, 1, 2, 3, 4, 5),
        coast_length_m=55.0,
        lift_from_lap=1,
        energy_target_kwh=2.87,
        soc_start=None,
        soc_final=43.30,
    ),
    StintRecipe(
        name="aggressive_early",
        filename="BC_Hacks_hard_push_and_recover_drive.csv",
        laps=22,
        start_lap=1,
        pace=1.02,
        lift_zone_indices=(0, 1, 2, 3, 4, 5),
        coast_length_m=50.0,
        lift_from_lap=8,
        energy_target_kwh=2.95,
        soc_start=None,
        soc_final=40.72,
    ),
    StintRecipe(
        name="noisy",
        filename="BC_Hacks_noisy_data.csv",
        laps=22,
        start_lap=1,
        pace=1.0,
        lift_zone_indices=(0, 1, 2, 3, 4, 5),
        coast_length_m=52.0,
        lift_from_lap=1,
        energy_target_kwh=2.87,
        soc_start=None,
        soc_final=42.45,
        noise=0.85,
        ir_scale=1.25,
    ),
    StintRecipe(
        name="time_optimal",
        filename="BC_Hacks_time_optimized.csv",
        laps=22,
        start_lap=1,
        pace=1.04,
        lift_zone_indices=(1, 3, 5),
        coast_length_m=40.0,
        lift_from_lap=1,
        energy_target_kwh=4.56,
        soc_start=None,
        soc_final=5.00,
    ),
    StintRecipe(
        name="hid_nominal",
        filename="hid_test_1_nominal_push.csv",
        laps=1,
        start_lap=1,
        pace=1.03,
        lift_zone_indices=(1, 4),
        coast_length_m=45.0,
        lift_from_lap=1,
        energy_target_kwh=None,
        soc_start=78.0,
        soc_final=None,
    ),
    StintRecipe(
        name="hid_low_soc",
        filename="hid_test_2_low_soc_sag.csv",
        laps=1,
        start_lap=21,
        pace=1.0,
        lift_zone_indices=(0, 2, 4, 5),
        coast_length_m=60.0,
        lift_from_lap=1,
        energy_target_kwh=None,
        soc_start=8.2,
        soc_final=2.0,
    ),
    StintRecipe(
        name="hid_noisy",
        filename="hid_test_3_noisy_chatter.csv",
        laps=1,
        start_lap=10,
        pace=1.0,
        lift_zone_indices=(1, 3),
        coast_length_m=45.0,
        lift_from_lap=1,
        energy_target_kwh=None,
        soc_start=52.0,
        soc_final=None,
        noise=1.6,
        ir_scale=1.25,
    ),
)

BRAKING_ZONE_STARTS = (55, 190, 350, 500, 675, 815)


def _is_lifting(recipe: StintRecipe, lap: int, distance_m: float) -> bool:
    if not recipe.lift_zone_indices or lap < recipe.lift_from_lap:
        return False
    for zone_index in recipe.lift_zone_indices:
        brake_start = BRAKING_ZONE_STARTS[zone_index]
        window_start = (brake_start - recipe.coast_length_m) % LAP_POINTS
        if window_start <= brake_start:
            if window_start <= distance_m <= brake_start:
                return True
        elif distance_m >= window_start or distance_m <= brake_start:
            return True
    return False


def simulate_stint(
    track: TrackGeometry,
    recipe: StintRecipe,
    *,
    pace: float | None = None,
    rng: random.Random | None = None,
) -> tuple[list[dict[str, float | int | str]], float]:
    """Integrate a stint at 10 Hz and return CSV rows plus total energy."""
    pace = recipe.pace if pace is None else pace
    rng = rng or random.Random(2026)
    pack = PackModel().with_ir_scale(recipe.ir_scale)
    dt = SAMPLE_PERIOD_S

    soc = recipe.soc_start if recipe.soc_start is not None else 100.0
    energy_kwh = 0.0
    elapsed = 0.0
    speed = track.ref_speed_m_s[0] * pace * 0.85
    rows: list[dict[str, float | int | str]] = []

    for lap_offset in range(recipe.laps):
        lap = recipe.start_lap + lap_offset
        lap_start_time = elapsed
        distance = 0.0
        while distance < LAP_POINTS:
            index = int(distance) % LAP_POINTS
            target = track.ref_speed_m_s[index] * pace
            lifting = _is_lifting(recipe, lap, distance)
            previous_speed = speed

            if lifting:
                drag = 0.5 * AIR_DENSITY_KG_M3 * DRAG_AREA_M2 * speed**2
                rolling = ROLLING_RESISTANCE * VEHICLE_MASS_KG * GRAVITY_M_S2
                speed = max(4.0, speed - (drag + rolling) / VEHICLE_MASS_KG * dt)
                throttle = 0.0
                brake = 0.0
            elif speed < target:
                speed = min(target, speed + _acceleration_limit(speed) * dt)
                throttle = min(100.0, 55.0 + (target - speed) * 35.0)
                brake = 0.0
            else:
                speed = max(target, speed - A_BRAKE_MAX * dt)
                throttle = 0.0
                brake = 0.0 if speed <= target + 0.05 else min(100.0, (speed - target) * 30.0)

            accel = (speed - previous_speed) / dt
            drag = 0.5 * AIR_DENSITY_KG_M3 * DRAG_AREA_M2 * speed**2
            rolling = ROLLING_RESISTANCE * VEHICLE_MASS_KG * GRAVITY_M_S2
            grade = VEHICLE_MASS_KG * GRAVITY_M_S2 * track.grade_pct[index] / 100.0
            traction_force = VEHICLE_MASS_KG * accel + drag + rolling + grade
            mechanical_kw = max(0.0, traction_force * speed) / 1000.0

            if lifting:
                dc_power_kw = 0.15
            elif brake > 0.5:
                dc_power_kw = 0.0
            else:
                dc_power_kw = mechanical_kw / DRIVETRAIN_EFFICIENCY + AUX_POWER_KW

            soc = max(0.0, soc - (dc_power_kw * dt / 3600.0) / PACK_CAPACITY_KWH * 100.0)
            energy_kwh += dc_power_kw * dt / 3600.0

            voltage = pack.terminal_voltage(dc_power_kw, soc)
            current = pack.pack_current(dc_power_kw, soc)
            if recipe.noise:
                voltage += rng.gauss(0.0, recipe.noise)
                current = max(0.0, current + rng.gauss(0.0, recipe.noise * 9.0))

            rows.append(
                {
                    "time_s": round(elapsed, 2),
                    "lap": lap,
                    "stint_phase": (
                        "WARMUP"
                        if lap <= 2 and recipe.laps > 2
                        else "COOLDOWN"
                        if recipe.laps > 2 and lap >= recipe.start_lap + recipe.laps - 1
                        else "RACE"
                    ),
                    "lap_time_s": round(elapsed - lap_start_time, 2),
                    "lap_distance_m": round(distance % LAP_POINTS, 2),
                    "total_distance_m": round((lap_offset * LAP_POINTS) + distance, 2),
                    "speed_kmh": round(speed * 3.6, 2),
                    "motor_rpm": round(speed / WHEEL_RADIUS_M * FINAL_DRIVE * 60.0 / (2.0 * math.pi), 0),
                    "throttle_pct": round(throttle, 1),
                    "brake_pct": round(brake, 1),
                    "lift_and_coast_active": 1 if lifting else 0,
                    "motor_torque_nm": round(max(0.0, traction_force) * WHEEL_RADIUS_M / FINAL_DRIVE, 1),
                    "dc_power_kw": round(dc_power_kw, 3),
                    "bus_voltage_v": round(voltage, 2),
                    "bus_current_a": round(current, 2),
                    "soc_pct": round(soc, 3),
                    "cum_energy_kwh": round(energy_kwh, 4),
                    "pos_x_m": track.pos_x[index],
                    "pos_z_m": track.pos_z[index],
                    "g_lat": round(speed**2 * track.curvature[index] / GRAVITY_M_S2, 3),
                    "g_long": round(accel / GRAVITY_M_S2, 3),
                }
            )
            elapsed += dt
            distance = distance + speed * dt
    return rows, energy_kwh


def calibrate_recipe(track: TrackGeometry, recipe: StintRecipe) -> tuple[list[dict[str, float | int | str]], float, float]:
    """Bisect pace until total stint energy matches the brief's target."""
    if recipe.energy_target_kwh is None:
        rows, energy = simulate_stint(track, recipe)
        return rows, energy, recipe.pace

    low, high = 0.60, 1.30
    best_rows: list[dict[str, float | int | str]] = []
    best_energy = 0.0
    best_pace = recipe.pace
    for _ in range(22):
        mid = 0.5 * (low + high)
        rows, energy = simulate_stint(track, recipe, pace=mid)
        best_rows, best_energy, best_pace = rows, energy, mid
        if abs(energy - recipe.energy_target_kwh) <= 0.004:
            break
        if energy < recipe.energy_target_kwh:
            low = mid
        else:
            high = mid
    return best_rows, best_energy, best_pace


def write_stint(rows: list[dict[str, float | int | str]], destination: Path) -> None:
    with destination.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    if args.output.resolve() == OFFICIAL_DATASETS_DIR.resolve():
        raise SystemExit(
            "Refusing to write synthetic data into datasets/: that directory holds the "
            "organiser CSVs. Use the default datasets_synthetic/ output instead."
        )
    args.output.mkdir(parents=True, exist_ok=True)

    track = build_track()
    write_track(track, args.output / "track.csv")
    print(f"track.csv written: {LAP_POINTS} m, {sum(track.braking)} braking samples")

    for recipe in RECIPES:
        rows, energy, pace = calibrate_recipe(track, recipe)
        if recipe.soc_start is None:
            final_soc = recipe.soc_final if recipe.soc_final is not None else 5.0
            # A stint that ends at ``final_soc`` after using ``energy`` must have
            # started here: soc_start - energy/capacity = final.
            start_soc = clamp(final_soc + (energy / PACK_CAPACITY_KWH * 100.0), 0.0, 100.0)
            rows = _rescale_soc(rows, start_soc, energy, recipe)
        write_stint(rows, args.output / recipe.filename)
        duration = float(rows[-1]["time_s"])
        print(
            f"{recipe.filename:<44} laps={recipe.laps:<3} pace={pace:.3f} "
            f"energy={energy:5.2f} kWh  time={duration:7.1f} s  "
            f"soc_end={float(rows[-1]['soc_pct']):5.2f}%"
        )


def _rescale_soc(
    rows: list[dict[str, float | int | str]],
    start_soc: float,
    energy_kwh: float,
    recipe: StintRecipe,
) -> list[dict[str, float | int | str]]:
    """Rebase the SoC channel so the stint starts at the implied pack level."""
    if not rows:
        return rows
    final = recipe.soc_final if recipe.soc_final is not None else 5.0
    span = start_soc - final
    for row in rows:
        fraction = float(row["cum_energy_kwh"]) / max(energy_kwh, 1e-6)
        row["soc_pct"] = round(clamp(start_soc - fraction * span, 0.0, 100.0), 3)
    return rows


if __name__ == "__main__":
    main()
