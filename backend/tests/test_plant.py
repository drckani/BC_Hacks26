"""Reference plant behaviour: the replay must never violate the pack envelope."""

from __future__ import annotations

from race_engineer.simulation.plant import CircuitPlant


def test_coasting_is_cheaper_than_tracking_the_reference() -> None:
    cruising = CircuitPlant()
    cruising.reset(soc_pct=80.0, speed_kmh=90.0)
    coasting = CircuitPlant()
    coasting.reset(soc_pct=80.0, speed_kmh=90.0)

    for _ in range(200):
        cruising.update(
            ref_speed_kmh=90.0,
            ref_power_kw=20.0,
            throttle_pct=80.0,
            brake_pct=0.0,
            grade_pct=0.0,
            lift_cue=False,
            dt_s=0.1,
        )
        coasting.update(
            ref_speed_kmh=90.0,
            ref_power_kw=20.0,
            throttle_pct=80.0,
            brake_pct=0.0,
            grade_pct=0.0,
            lift_cue=True,
            dt_s=0.1,
        )

    # 20 s of stint: coasting must both save energy and lose speed.
    last_cruise = cruising.update(
        ref_speed_kmh=90.0, ref_power_kw=20.0, throttle_pct=80.0,
        brake_pct=0.0, grade_pct=0.0, lift_cue=False, dt_s=0.1,
    )
    last_coast = coasting.update(
        ref_speed_kmh=90.0, ref_power_kw=20.0, throttle_pct=80.0,
        brake_pct=0.0, grade_pct=0.0, lift_cue=True, dt_s=0.1,
    )
    assert last_coast.cum_energy_kwh < last_cruise.cum_energy_kwh
    assert last_coast.speed_kmh < last_cruise.speed_kmh


def test_voltage_floor_derate_prevents_impossible_sag() -> None:
    plant = CircuitPlant()
    plant.reset(soc_pct=5.0, speed_kmh=70.0)

    for _ in range(100):
        output = plant.update(
            ref_speed_kmh=105.0,
            ref_power_kw=70.0,
            throttle_pct=100.0,
            brake_pct=0.0,
            grade_pct=0.0,
            lift_cue=False,
            dt_s=0.1,
        )
        assert output.bus_voltage_v >= 392.0
