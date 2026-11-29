"""Behavioural tests for budgeting, planning and the composed engine.

These tests encode the product requirements rather than implementation details:
a cue must be inside a braking approach, must never appear under braking or in a
tight corner, and the BC Hacks payload must stay in contract.
"""

from __future__ import annotations

import time

from fsae_strategy import (
    BudgetPolicy,
    BudgetState,
    BudgetStatus,
    EnergyBudgetManager,
    EnergyPrediction,
    LiftPlanner,
    StrategyEngine,
    TelemetrySample,
    TrackSample,
)


def _prediction(projected_soc: float) -> EnergyPrediction:
    return EnergyPrediction(
        projected_finish_soc_pct=projected_soc,
        energy_rate_kwh_per_s=0.001,
        remaining_energy_kwh=0.5,
        estimated_time_remaining_s=600.0,
    )


def _budget(state: BudgetStatus = BudgetStatus.OVER_BUDGET) -> BudgetState:
    return BudgetState(
        status=state,
        allowed_energy_kwh=2.0,
        deviation_kwh=0.12,
        target_finish_soc_pct=13.0,
        reserve_floor_pct=2.0,
    )


def _sample(**overrides: float) -> TelemetrySample:
    values: dict[str, float] = {
        "time_s": 10.0,
        "lap": 5,
        "lap_distance_m": 500.0,
        "total_distance_m": 4500.0,
        "speed_kmh": 90.0,
        "throttle_pct": 80.0,
        "brake_pct": 0.0,
        "bus_voltage_v": 500.0,
        "bus_current_a": 40.0,
        "soc_pct": 40.0,
        "cum_energy_kwh": 2.1,
        "total_laps": 22,
    }
    values.update(overrides)
    return TelemetrySample(**values)  # type: ignore[arg-type]


def test_budget_flags_over_budget_usage() -> None:
    manager = EnergyBudgetManager(BudgetPolicy())
    # The first packet establishes the stint baseline; the second is judged
    # against the distance-normalised allowance.
    manager.evaluate(
        _sample(soc_pct=20.0, total_distance_m=0.0, cum_energy_kwh=1.0), _prediction(20.0)
    )
    state = manager.evaluate(
        _sample(soc_pct=19.0, total_distance_m=10910.0, cum_energy_kwh=1.9), _prediction(33.0)
    )
    assert state.status is BudgetStatus.OVER_BUDGET
    assert state.allowed_energy_kwh > 0
    assert state.deviation_kwh > 0


def test_planner_cues_inside_approach_window_when_saving() -> None:
    planner = LiftPlanner()
    plan = planner.evaluate(
        sample=_sample(),
        # The cue is now per braking zone: the lift point is the distance the
        # strategy computed for this approach (base + speed + pressure), so the
        # test sits inside that window rather than at a fixed 45 m.
        track=TrackSample(dist_to_next_brake_m=20.0, corner_radius_m=120.0),
        budget=_budget(),
        prediction=_prediction(3.0),
        critical=False,
    )
    assert plan.save_required is True
    assert plan.lift_active is True
    assert "budget" in plan.reason


def test_planner_suppresses_cues_under_braking_and_in_corners() -> None:
    braking = LiftPlanner().evaluate(
        sample=_sample(brake_pct=40.0),
        track=TrackSample(dist_to_next_brake_m=40.0, corner_radius_m=120.0),
        budget=_budget(),
        prediction=_prediction(3.0),
        critical=False,
    )
    assert braking.lift_active is False

    corner = LiftPlanner().evaluate(
        sample=_sample(speed_kmh=60.0),
        track=TrackSample(dist_to_next_brake_m=40.0, corner_radius_m=25.0),
        budget=_budget(),
        prediction=_prediction(3.0),
        critical=False,
    )
    assert corner.lift_active is False


def test_planning_target_is_one_value_for_budget_and_explanation() -> None:
    """The policy target is the constant, not a second computed value."""
    from fsae_strategy import TARGET_FINISH_SOC_PCT

    assert BudgetPolicy().target_finish_soc_pct == TARGET_FINISH_SOC_PCT
    assert TARGET_FINISH_SOC_PCT == 13.0


def test_planner_arms_a_lift_before_every_braking_zone() -> None:
    """Even with nothing to save, every approach gets a lift before the brake.

    The organiser's nominal-push lap never exceeds 88 km/h in an approach, so a
    racing-speed gate suppressed every cue; the lift now arms at the absolute
    floor and hands over to the brake lamp before the zone.
    """

    def plan(speed_kmh: float, dist_to_brake_m: float):
        return LiftPlanner().evaluate(
            sample=_sample(speed_kmh=speed_kmh),
            track=TrackSample(
                dist_to_next_brake_m=dist_to_brake_m,
                corner_radius_m=300.0,
                ref_speed_kmh=70.0,
            ),
            budget=_budget(BudgetStatus.ON_TARGET),
            prediction=_prediction(20.0),
            critical=False,
        )

    approach = plan(85.0, 20.0)
    assert approach.save_required is False
    assert approach.lift_active is True
    assert approach.lift_point_m > 12.0
    assert approach.dist_to_lift_point_m <= 0.0

    # It is handed over to the brake before the zone, not left on under it.
    assert plan(85.0, 10.0).lift_active is False
    # And it never arms below the absolute floor the rubric allows.
    assert plan(25.0, 20.0).lift_active is False


def test_save_mode_releases_once_the_stint_cannot_overspend() -> None:
    """A latch armed in the opening laps must not stay armed all stint."""
    planner = LiftPlanner()
    saving = planner.evaluate(
        sample=_sample(time_s=10.0),
        track=TrackSample(dist_to_next_brake_m=60.0, corner_radius_m=120.0),
        budget=_budget(),
        prediction=_prediction(3.0),
        critical=False,
    )
    assert saving.save_required is True

    # Projection is 30 %, the car is safe, and the energy left over the stint
    # (0.2 kWh) is less than the allowance still unspent (3 kWh): coasting can
    # no longer change the finish, so save mode must release after its dwell.
    recovered = planner.evaluate(
        sample=_sample(time_s=13.0),
        track=TrackSample(dist_to_next_brake_m=60.0, corner_radius_m=120.0),
        budget=BudgetState(
            status=BudgetStatus.ON_TARGET,
            allowed_energy_kwh=2.0,
            budget_total_kwh=5.0,
            deviation_kwh=-0.3,
            target_finish_soc_pct=13.0,
            reserve_floor_pct=2.0,
        ),
        prediction=EnergyPrediction(
            projected_finish_soc_pct=30.0,
            energy_rate_kwh_per_s=0.0005,
            remaining_energy_kwh=0.2,
            estimated_time_remaining_s=300.0,
        ),
        critical=False,
    )
    assert recovered.save_required is False


def test_planner_does_not_cue_outside_the_window() -> None:
    planner = LiftPlanner()
    for distance in (8.0, 90.0, 200.0):
        plan = planner.evaluate(
            sample=_sample(time_s=10.0 + distance),
            track=TrackSample(dist_to_next_brake_m=distance, corner_radius_m=120.0),
            budget=_budget(),
            prediction=_prediction(3.0),
            critical=False,
        )
        assert plan.lift_active is False, distance


def test_engine_survives_nan_and_keeps_the_payload_contract() -> None:
    engine = StrategyEngine()
    payload = engine.step_payload(
        {
            "time_s": "nan",
            "lap": "nan",
            "speed_kmh": "nan",
            "brake_pct": "nan",
            "soc_pct": "nan",
            "total_laps": "nan",
        },
        {"dist_to_next_brake_m": "nan", "corner_radius_m": "nan"},
    )
    # The payload gained "status"/"fault_reason" on purpose: a NaN packet is a
    # fault the driver must see, not a quiet zero. lift_cue itself is unchanged.
    assert payload["lift_cue"] in (0, 1)
    assert set(payload) == {"lift_cue", "status", "fault_reason"}
    assert payload["status"] == "fault"


def test_engine_issues_a_critical_cue_at_low_soc() -> None:
    engine = StrategyEngine()
    decision = engine.step(
        {
            "time_s": 30.0,
            "lap": 21,
            "lap_distance_m": 400.0,
            "total_distance_m": 20000.0,
            "speed_kmh": 70.0,
            "throttle_pct": 60.0,
            "brake_pct": 0.0,
            "bus_voltage_v": 420.0,
            "bus_current_a": 60.0,
            "soc_pct": 3.5,
            "cum_energy_kwh": 4.6,
            "total_laps": 22,
        },
        # Inside the per-approach lift point: at 70 km/h the cue starts around
        # 26 m before the zone, so 50 m is legitimately before the lift point.
        {"braking_zone": 0, "dist_to_next_brake_m": 20.0, "corner_radius_m": 100.0},
    )
    assert decision.mode.value == "ENERGY_CRITICAL"
    assert decision.driver_state.cue.value in {"RED", "YELLOW"}
    assert decision.lift_cue is True


def test_engine_resets_when_a_new_stint_starts() -> None:
    engine = StrategyEngine()
    engine.step(
        {"time_s": 100.0, "lap": 10, "soc_pct": 50.0, "total_laps": 22},
        {"dist_to_next_brake_m": 50.0},
    )
    engine.step(
        {"time_s": 0.0, "lap": 1, "soc_pct": 90.0, "total_laps": 22},
        {"dist_to_next_brake_m": 50.0},
    )
    decision = engine.step(
        {"time_s": 0.1, "lap": 1, "soc_pct": 90.0, "total_laps": 22},
        {"dist_to_next_brake_m": 50.0},
    )
    assert decision.projected_finish_soc_pct > 50.0


def test_step_latency_is_well_inside_the_bc_hacks_budget() -> None:
    engine = StrategyEngine()
    telemetry = {
        "time_s": 0.0,
        "lap": 1,
        "lap_distance_m": 0.0,
        "total_distance_m": 0.0,
        "speed_kmh": 80.0,
        "throttle_pct": 90.0,
        "brake_pct": 0.0,
        "bus_voltage_v": 500.0,
        "bus_current_a": 30.0,
        "soc_pct": 90.0,
        "cum_energy_kwh": 0.0,
        "total_laps": 22,
    }
    track = {"dist_to_next_brake_m": 60.0, "corner_radius_m": 100.0}
    started = time.perf_counter()
    for index in range(500):
        telemetry["time_s"] = index * 0.1
        engine.step_payload(telemetry, track)
    average_ms = (time.perf_counter() - started) * 1000.0 / 500
    assert average_ms < 1.0
