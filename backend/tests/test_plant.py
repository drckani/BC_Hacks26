"""Reference plant behaviour: the replay must follow the judging model."""

from __future__ import annotations

from race_engineer.simulation.plant import CircuitPlant

#: A 20 kW reference step over one 100 ms sample, in kWh.
REF_STEP_KWH = 20.0 * 0.1 / 3600.0


def test_coasting_is_cheaper_than_tracking_the_reference() -> None:
    cruising = CircuitPlant()
    cruising.reset(soc_pct=80.0, speed_kmh=90.0)
    coasting = CircuitPlant()
    coasting.reset(soc_pct=80.0, speed_kmh=90.0)

    for _ in range(200):
        cruising.update(
            ref_speed_kmh=90.0,
            ref_power_kw=20.0,
            ref_energy_delta_kwh=REF_STEP_KWH,
            throttle_pct=80.0,
            brake_pct=0.0,
            grade_pct=0.0,
            lift_cue=False,
            dt_s=0.1,
        )
        coasting.update(
            ref_speed_kmh=90.0,
            ref_power_kw=20.0,
            ref_energy_delta_kwh=REF_STEP_KWH,
            throttle_pct=80.0,
            brake_pct=0.0,
            grade_pct=0.0,
            lift_cue=True,
            dt_s=0.1,
        )

    # 20 s of stint: coasting must both save energy and lose speed.
    last_cruise = cruising.update(
        ref_speed_kmh=90.0, ref_power_kw=20.0, ref_energy_delta_kwh=REF_STEP_KWH,
        throttle_pct=80.0, brake_pct=0.0, grade_pct=0.0, lift_cue=False, dt_s=0.1,
    )
    last_coast = coasting.update(
        ref_speed_kmh=90.0, ref_power_kw=20.0, ref_energy_delta_kwh=REF_STEP_KWH,
        throttle_pct=80.0, brake_pct=0.0, grade_pct=0.0, lift_cue=True, dt_s=0.1,
    )
    assert last_coast.cum_energy_kwh < last_cruise.cum_energy_kwh
    assert last_coast.speed_kmh < last_cruise.speed_kmh


def test_reference_energy_delta_keeps_recorded_regen() -> None:
    """The harness integrates the signed dataset delta; regen must not vanish."""
    plant = CircuitPlant()
    plant.reset(soc_pct=50.0, speed_kmh=80.0)
    before = plant.update(
        ref_speed_kmh=80.0,
        ref_power_kw=0.0,
        ref_energy_delta_kwh=-0.002,
        measured_current_a=-20.0,
        throttle_pct=0.0,
        brake_pct=0.0,
        grade_pct=0.0,
        lift_cue=False,
        dt_s=0.1,
    )
    assert before.cum_energy_kwh < 0.0
    assert before.soc_pct > 50.0


def test_recorded_voltage_uses_requested_power_but_keeps_measured_current() -> None:
    """The harness records V from plant power and reports measured current."""
    plant = CircuitPlant()
    plant.reset(soc_pct=50.0, speed_kmh=70.0)
    output = plant.update(
        ref_speed_kmh=70.0,
        ref_power_kw=0.0,
        ref_energy_delta_kwh=0.0,
        measured_current_a=120.0,
        throttle_pct=0.0,
        brake_pct=0.0,
        grade_pct=0.0,
        lift_cue=False,
        dt_s=0.0,
    )
    assert output.bus_current_a == 120.0
    assert abs(output.bus_voltage_v - plant.pack.ocv(50.0)) < 1e-6

    loaded = plant.update(
        ref_speed_kmh=70.0,
        ref_power_kw=60.0,
        ref_energy_delta_kwh=60.0 * 0.1 / 3600.0,
        measured_current_a=120.0,
        throttle_pct=100.0,
        brake_pct=0.0,
        grade_pct=0.0,
        lift_cue=False,
        dt_s=0.1,
    )
    assert abs(loaded.bus_voltage_v - plant.pack.terminal_voltage(60.0, 50.0)) < 1e-6
