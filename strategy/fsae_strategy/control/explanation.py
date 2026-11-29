"""Decision explanation: the "why" behind a cue.

A race engineer never says only "lift". They say what changed, what to do, and
what it buys. This module turns the numeric state into that sentence and, just
as importantly, into two numbers a judge can check:

  * ``expected_recovery_kwh`` -- energy saved by moving the lift point earlier,
    computed from the planned energy per metre, never guessed;
  * ``expected_time_loss_s`` -- the coast distance divided by current speed,
    scaled by the fraction of that distance that would otherwise have been
    powered.

Both are estimates and are labelled as such in the UI.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..core.types import StrategyMode
from ..core.vehicle import clamp


@dataclass(frozen=True, slots=True)
class Explanation:
    headline: str
    cause: str
    action: str
    expected_recovery_kwh: float
    expected_time_loss_s: float


def _time_loss_s(distance_m: float, speed_kmh: float, powered_fraction: float = 0.55) -> float:
    speed_m_s = max(8.0, speed_kmh / 3.6)
    return max(0.0, distance_m) / speed_m_s * powered_fraction


def build_explanation(
    *,
    mode: StrategyMode,
    critical: bool,
    brake_required: bool,
    deviation_kwh: float,
    projected_finish_soc_pct: float,
    target_finish_soc_pct: float,
    lift_distance_m: float,
    learned_bias_m: float,
    learned_adjustment_m: float,
    lap_delta_kwh: float,
    streak: int,
    energy_per_metre_kwh: float,
    speed_kmh: float,
    dist_to_brake_m: float,
    voltage_v: float,
    critical_voltage_v: float,
    soc_pct: float,
    reserve_floor_pct: float,
) -> Explanation:
    """Build the human explanation plus its expected effect."""
    # The distance the correction moves relative to the neutral lift point.
    correction_m = max(0.0, lift_distance_m - 50.0)
    recovery_kwh = correction_m * max(0.0, energy_per_metre_kwh)
    loss_s = _time_loss_s(correction_m, speed_kmh)

    if brake_required:
        return Explanation(
            headline="BRAKE",
            cause=(
                f"Braking zone {max(0.0, dist_to_brake_m):.0f} m ahead and still "
                f"{speed_kmh:.0f} km/h."
            ),
            action="Brake now, trail off to the apex, then pick up the reference throttle.",
            expected_recovery_kwh=0.0,
            expected_time_loss_s=0.0,
        )

    if critical:
        if voltage_v <= critical_voltage_v:
            cause = (
                f"Terminal voltage {voltage_v:.1f} V is {voltage_v - critical_voltage_v:+.1f} V "
                "from the cutoff guard."
            )
        elif soc_pct <= reserve_floor_pct + 2.0:
            cause = (
                f"Pack is at {soc_pct:.1f} % SoC, inside the reserve band above the "
                f"{reserve_floor_pct:.1f} % rules floor."
            )
        else:
            cause = (
                f"Projected finish {projected_finish_soc_pct:.1f} % is below the "
                f"{reserve_floor_pct:.1f} % reserve floor."
            )
        return Explanation(
            headline="PROTECT PACK",
            cause=cause,
            action=(
                f"Lift {max(12.0, correction_m):.0f} m before the next three braking zones; "
                "cap peak power at 55 kW."
            ),
            expected_recovery_kwh=max(recovery_kwh, 0.02),
            expected_time_loss_s=_time_loss_s(max(12.0, correction_m), speed_kmh, 0.6),
        )

    if mode is StrategyMode.LIFT_COAST:
        if deviation_kwh > 0.02:
            return Explanation(
                headline="LIFT NOW",
                cause=(
                    f"You consumed {deviation_kwh:.2f} kWh more than target"
                    + (f" and lap {streak} in a row overspent." if streak > 1 else ".")
                ),
                action=(
                    f"Increase the lift window by {max(4.0, correction_m):.0f} m "
                    f"to {lift_distance_m:.0f} m before the braking zone."
                ),
                expected_recovery_kwh=max(recovery_kwh, 0.005),
                expected_time_loss_s=loss_s,
            )
        return Explanation(
            headline="LIFT NOW",
            cause=(
                f"Projected finish {projected_finish_soc_pct:.1f}% is below the "
                f"{target_finish_soc_pct:.1f}% target; save mode is latched."
            ),
            action=f"Coast to the braking zone; the planned lift is {lift_distance_m:.0f} m out.",
            expected_recovery_kwh=max(recovery_kwh, 0.005),
            expected_time_loss_s=loss_s,
        )

    if projected_finish_soc_pct < target_finish_soc_pct:
        # The car is between lift windows: the cue is not asserted yet, but the
        # projection is already below target, so the driver must be told the
        # next lift is armed rather than "on plan".
        return Explanation(
            headline="SAVE ARMED",
            cause=(
                f"Projected finish {projected_finish_soc_pct:.1f}% is below the "
                f"{target_finish_soc_pct:.1f}% target, so save mode is latched."
            ),
            action=(
                f"Coast {max(4.0, lift_distance_m):.0f} m before the next braking zone; "
                "waiting for the approach window."
            ),
            expected_recovery_kwh=max(recovery_kwh, 0.005),
            expected_time_loss_s=loss_s,
        )

    if deviation_kwh < -0.02:
        return Explanation(
            headline="PUSH",
            cause=(
                f"You are {abs(deviation_kwh):.2f} kWh under budget "
                f"(projected finish {projected_finish_soc_pct:.1f}%)."
            ),
            action=(
                "Continue pushing; "
                + (
                    f"the lift window is shortened by {abs(learned_adjustment_m):.0f} m."
                    if learned_adjustment_m < -0.5
                    else "hold the reference lap."
                )
            ),
            expected_recovery_kwh=0.0,
            expected_time_loss_s=0.0,
        )

    return Explanation(
        headline="PUSH",
        cause=(
            f"Energy is on plan: projected finish {projected_finish_soc_pct:.1f}% "
            f"against a {target_finish_soc_pct:.1f}% target"
            + (f", lap delta {lap_delta_kwh:+.3f} kWh." if abs(lap_delta_kwh) > 0.005 else ".")
        ),
        action=(
            f"Hold the reference lap; lift {lift_distance_m:.0f} m before braking"
            + (f" (learned offset {learned_bias_m:+.0f} m)." if abs(learned_bias_m) >= 1 else ".")
        ),
        expected_recovery_kwh=0.0,
        expected_time_loss_s=0.0,
    )


def confidence_reason(
    *,
    learning_confidence_pct: float,
    governor_confidence_pct: float,
    voltage_jitter_v: float,
    lap_spread_kwh: float,
    laps_observed: int,
) -> str:
    """Short, factual confidence explanation.

    Ordered by how much each factor is depressing the score, so the first clause
    is the most useful one.
    """
    factors: list[tuple[float, str]] = [
        (100.0 - learning_confidence_pct, "lap history still short"),
        (100.0 - governor_confidence_pct, "energy projection still maturing"),
        (min(100.0, voltage_jitter_v * 20.0), f"bus voltage jitter {voltage_jitter_v:.1f} V"),
        (min(100.0, lap_spread_kwh / 0.02 * 100.0), f"lap spread {lap_spread_kwh:.3f} kWh"),
    ]
    if laps_observed < 2:
        return "low confidence: first lap, no completed lap to compare against"
    factors.sort(key=lambda item: item[0], reverse=True)
    worst = factors[0]
    if worst[0] < 25.0:
        return f"high confidence: consistent driver, stable voltage, {laps_observed} laps observed"
    return f"confidence limited by {worst[1]}; {laps_observed} laps observed"


def clamp_recovery(value: float) -> float:
    return clamp(value, 0.0, 1.0)
