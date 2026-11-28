"""Behaviour of the adaptive energy governor.

These assertions encode the promise made to the driver: the recommendation is
gradual, bounded, immune to noise inside the deadband, and never reacts before
there is enough evidence to justify a change.
"""

from __future__ import annotations

from fsae_strategy.control.energy_governor import EnergyGovernor, GovernorConfig


class _Stint:
    """Minimal closed-loop driver used to exercise the governor."""

    def __init__(self, governor: EnergyGovernor) -> None:
        self.governor = governor
        self.time_s = 0.0
        self.energy_kwh = 0.0
        self.allowed_kwh = 0.0
        self.state = governor.update(
            time_s=0.0, cum_energy_kwh=0.0, allowed_energy_kwh=0.0
        )

    def drive(self, *, steps: int, energy_per_step: float, allowed_per_step: float) -> None:
        for _ in range(steps):
            self.time_s = round(self.time_s + 0.1, 6)
            self.energy_kwh += energy_per_step
            self.allowed_kwh += allowed_per_step
            self.state = self.governor.update(
                time_s=self.time_s,
                cum_energy_kwh=self.energy_kwh,
                allowed_energy_kwh=self.allowed_kwh,
            )


def test_recommendation_starts_at_the_base_distance() -> None:
    governor = EnergyGovernor()
    state = governor.update(time_s=0.0, cum_energy_kwh=0.0, allowed_energy_kwh=0.0)
    assert state.lift_distance_m == GovernorConfig().base_lift_m
    assert state.confidence_pct == 0.0


def test_overspending_increases_lift_distance_gradually() -> None:
    stint = _Stint(EnergyGovernor())
    stint.drive(steps=400, energy_per_step=0.0045, allowed_per_step=0.0035)
    assert stint.state.deviation_kwh > 0.0
    assert stint.state.lift_distance_m > stint.governor.config.base_lift_m
    # Each individual step is slew-limited: no visible jump in the cue geometry.
    before = stint.state.lift_distance_m
    stint.drive(steps=1, energy_per_step=0.0045, allowed_per_step=0.0035)
    step_m = abs(stint.state.lift_distance_m - before)
    assert step_m <= stint.governor.config.slew_m_per_s * 0.1 + 1e-6


def test_recommendation_is_bounded_by_the_judged_band() -> None:
    stint = _Stint(EnergyGovernor())
    stint.drive(steps=2_000, energy_per_step=0.02, allowed_per_step=0.001)
    assert stint.state.lift_distance_m <= stint.governor.config.max_lift_m
    assert stint.state.lift_distance_m >= stint.governor.config.min_lift_m


def test_underspending_pulls_the_recommendation_back() -> None:
    stint = _Stint(EnergyGovernor())
    stint.drive(steps=500, energy_per_step=0.006, allowed_per_step=0.003)
    peak = stint.state.lift_distance_m
    stint.drive(steps=1_500, energy_per_step=0.0005, allowed_per_step=0.003)
    assert peak > stint.governor.config.base_lift_m
    assert stint.state.lift_distance_m < peak
    assert stint.state.lift_distance_m < stint.governor.config.base_lift_m


def test_noise_inside_the_deadband_does_not_move_the_strategy() -> None:
    governor = EnergyGovernor()
    allowed_per_step = 0.002
    allowed = 0.0
    for index in range(600):
        allowed += allowed_per_step
        jitter = 0.01 if index % 2 == 0 else -0.01
        state = governor.update(
            time_s=index * 0.1,
            cum_energy_kwh=allowed + jitter,
            allowed_energy_kwh=allowed,
        )
    assert abs(state.adjustment_m) < 1.0
    assert abs(state.lift_distance_m - governor.config.base_lift_m) < 1.0


def test_exactly_on_plan_keeps_the_recommendation_still() -> None:
    stint = _Stint(EnergyGovernor())
    stint.drive(steps=900, energy_per_step=0.002, allowed_per_step=0.002)
    assert abs(stint.state.lift_distance_m - stint.governor.config.base_lift_m) < 0.5


def test_confidence_grows_with_observation_time() -> None:
    stint = _Stint(EnergyGovernor())
    early = stint.state.confidence_pct
    stint.drive(steps=400, energy_per_step=0.002, allowed_per_step=0.002)
    assert early == 0.0
    assert stint.state.confidence_pct > 50.0
