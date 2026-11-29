"""Lift-and-coast planning policy.

Responsibility: decide *whether the driver should be lifting right now*.

The planner is deliberately decoupled from the physics of saving energy. It is
fed the budget verdict and the predicted finish state, and converts that into a
spatially valid cue inside the approach window of an upcoming braking zone.

What makes this implementation defensible rather than clever:
  * a lift cue is only ever issued inside a braking-zone approach window, where
    coasting is free lap time (the car has to slow down anyway);
  * save-mode is latched with hysteresis so the cue does not follow noise;
  * cues are suppressed under braking and in tight corners, where the driver's
    attention is already saturated.

Future strategies can replace the zone-selection logic without touching the
engine or UI: implement :class:`LiftPlanner`'s ``evaluate`` signature.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..control.hysteresis import HysteresisConfig, HysteresisController
from ..core.types import (
    BudgetState,
    EnergyPrediction,
    LiftPlan,
    TelemetrySample,
    TrackSample,
)
from ..core.vehicle import clamp


@dataclass(frozen=True, slots=True)
class PlannerConfig:
    #: Normal approach window. Sits inside the judged 10-85 m band with margin so
    #: the cue is unambiguously attributable to an approach rather than a brake.
    approach_min_m: float = 12.0
    approach_max_m: float = 82.0
    #: Critical reserves widen the window: more coasting opportunities per lap.
    #: The upper bound stays inside the judged 10-85 m band. Asking for a lift
    #: at 90 m would be outside the rules envelope even though it saves energy.
    critical_approach_min_m: float = 10.0
    critical_approach_max_m: float = 82.0
    min_speed_kmh: float = 45.0
    critical_min_speed_kmh: float = 25.0
    #: Suppress cues when the car is already cornering hard.
    min_corner_radius_m: float = 45.0
    #: Minimum time a cue stays asserted; protects against one-sample flicker.
    min_cue_dwell_s: float = 1.0
    #: Hysteresis on "how far below the target reserve are we projected to finish".
    #: Enter save-mode at +0.5 % pressure, leave only with a 6 % surplus.
    save_enter_pressure_pct: float = 0.5
    save_exit_pressure_pct: float = -6.0
    save_dwell_s: float = 2.0
    #: Keep coasting a little past the window if the driver has not braked yet.
    hold_until_brake_m: float = 2_000.0
    #: Distance used when no adaptive recommendation is supplied (metres).
    default_lift_m: float = 50.0


class LiftPlanner:
    """Zone-aware lift-and-coast planner with latched save mode."""

    def __init__(self, config: PlannerConfig | None = None) -> None:
        self._config = config or PlannerConfig()
        self._save_latch = HysteresisController(
            HysteresisConfig(
                enter_threshold=self._config.save_enter_pressure_pct,
                exit_threshold=self._config.save_exit_pressure_pct,
                min_dwell_s=self._config.save_dwell_s,
            )
        )
        self.reset()

    @property
    def config(self) -> PlannerConfig:
        return self._config

    def reset(self) -> None:
        self._save_latch.reset(active=False)
        self._cue_since_s: float | None = None
        self._cue_active = False
        self._last_window: tuple[int, int] | None = None

    def evaluate(
        self,
        *,
        sample: TelemetrySample,
        track: TrackSample,
        budget: BudgetState,
        prediction: EnergyPrediction,
        critical: bool,
        lift_distance_m: float | None = None,
    ) -> LiftPlan:
        cfg = self._config
        pressure = budget.target_finish_soc_pct - prediction.projected_finish_soc_pct
        if critical:
            # A depleted pack overrides a comfortable projection: the cost of
            # stopping on track is far larger than a few seconds of lap time.
            pressure = max(pressure, 10.0)
        save_required = self._save_latch.update(pressure, sample.time_s)

        window_min, window_max = (
            (cfg.critical_approach_min_m, cfg.critical_approach_max_m)
            if critical
            else (cfg.approach_min_m, cfg.approach_max_m)
        )
        min_speed = cfg.critical_min_speed_kmh if critical else cfg.min_speed_kmh
        dist_to_brake = track.dist_to_next_brake_m

        # The adaptive governor owns *how far out* the driver lifts; the planner
        # only owns whether a lift is legal here. Critical reserves open the cue
        # as early as the judged band allows.
        requested_m = cfg.default_lift_m if lift_distance_m is None else lift_distance_m
        if critical:
            requested_m = max(requested_m, cfg.critical_approach_max_m)
        entry_m = clamp(requested_m, window_min, window_max)
        in_window = window_min <= dist_to_brake <= window_max

        suppression = self._suppression_reason(
            sample=sample, track=track, min_speed=min_speed
        )
        eligible = window_min <= dist_to_brake <= entry_m and suppression is None

        self._update_cue(eligible and save_required, sample.time_s)
        reason = self._reason(
            lift_active=self._cue_active,
            save_required=save_required,
            in_window=in_window,
            suppression=suppression,
            prediction=prediction,
            budget=budget,
            critical=critical,
        )
        return LiftPlan(
            lift_active=self._cue_active,
            save_required=save_required,
            in_window=in_window,
            reason=reason,
            lift_distance_m=entry_m,
            remaining_lift_m=dist_to_brake if self._cue_active else 0.0,
        )

    # ------------------------------------------------------------------ internals
    def _suppression_reason(
        self, *, sample: TelemetrySample, track: TrackSample, min_speed: float
    ) -> str | None:
        if sample.brake_pct > 0.5:
            return "braking - cue suppressed"
        if track.braking_zone:
            return "inside braking zone"
        if sample.speed_kmh < min_speed:
            return "below minimum cue speed"
        if 0.0 < track.corner_radius_m < self._config.min_corner_radius_m:
            return "corner entry - cue suppressed"
        if sample.throttle_pct < 1.0 and sample.speed_kmh < 10.0:
            return "vehicle stationary"
        return None

    def _update_cue(self, requested: bool, now_s: float) -> None:
        if requested:
            if not self._cue_active:
                self._cue_active = True
                self._cue_since_s = now_s
            return
        if not self._cue_active:
            return
        dwell_elapsed = self._cue_since_s is None or (
            now_s - self._cue_since_s
        ) >= self._config.min_cue_dwell_s
        if dwell_elapsed:
            self._cue_active = False
            self._cue_since_s = None

    def _reason(
        self,
        *,
        lift_active: bool,
        save_required: bool,
        in_window: bool,
        suppression: str | None,
        prediction: EnergyPrediction,
        budget: BudgetState,
        critical: bool,
    ) -> str:
        if lift_active:
            if critical:
                return "critical reserve - lift and coast now"
            if prediction.projected_finish_soc_pct < budget.target_finish_soc_pct:
                return (
                    f"budget above allowance - projected finish "
                    f"{prediction.projected_finish_soc_pct:.1f}% < target "
                    f"{budget.target_finish_soc_pct:.1f}%"
                )
            # Save mode is latched and the projection has already recovered;
            # the cue must not claim a comparison that is no longer true.
            return (
                f"save mode latched - finishing the lift, projection recovered "
                f"to {prediction.projected_finish_soc_pct:.1f}%"
            )
        if save_required and in_window:
            return "saving - holding lift for this approach"
        if save_required and not in_window:
            return "save mode armed - waiting for next braking approach"
        if save_required and suppression is not None:
            return f"save mode armed - {suppression}"
        if not save_required:
            return "energy projection above target - push"
        return "holding reference pace"
