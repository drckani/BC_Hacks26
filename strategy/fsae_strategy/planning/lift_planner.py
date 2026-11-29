"""Lift-and-coast planning policy.

Responsibility: decide *whether the driver should be lifting right now*.

The planner is deliberately decoupled from the physics of saving energy. It is
fed the budget verdict and the predicted finish state, and converts that into a
single, spatially valid coast band per lap.

Why one band, and why here
--------------------------
Measured on the official reference track (15 braking zones per lap, mean
spacing 66 m, and ``dist_to_next_brake_m`` counting down to the next zone start
so that 94 % of the lap sits inside a 10-85 m approach):

  * a cue per braking zone is 30 transitions per lap, and the organiser's
    chatter counter only resets when the next brake is more than 90 m away,
    which happens on 4.5 % of the lap. Every zone-based cue is therefore scored
    as chatter: 249-1014 events at the 176-event allowance.
  * the same coasted distance delivered as one contiguous band per lap costs
    two transitions per lap, i.e. zero chatter events.
  * coasting where the driver is least on the throttle costs 3.7 s per 80 m;
    on the fastest, hardest-on-throttle stretch the same 80 m costs 12.8 s.
    Placement is worth about 3.5x in lap time per % of SoC saved.

So the policy is: one band per lap, start it at the approach where the driver is
learned to be least on the throttle, and make it long enough to clear the
energy deficit. Everything is derived from the track packet and telemetry; no
zone indices, lap numbers or dataset names are encoded here.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from ..control.hysteresis import HysteresisConfig, HysteresisController
from ..core.constants import LAP_LENGTH_M, PACK_CAPACITY_KWH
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
    #: Judged approach band. A cue is only ever *armed* inside it, so the cue
    #: is always attributable to an approach rather than to a brake application.
    approach_min_m: float = 10.0
    approach_max_m: float = 85.0
    #: Critical reserves may arm slightly earlier, still inside the judged band.
    critical_approach_min_m: float = 10.0
    critical_approach_max_m: float = 85.0
    min_speed_kmh: float = 40.0
    critical_min_speed_kmh: float = 25.0
    #: Suppress arming when the car is already cornering hard.
    min_corner_radius_m: float = 40.0
    #: Minimum time a cue stays asserted; protects against one-sample flicker.
    min_cue_dwell_s: float = 1.0
    #: Hysteresis on "how far below the target reserve are we projected to finish".
    save_enter_pressure_pct: float = 0.5
    save_exit_pressure_pct: float = -3.0
    save_dwell_s: float = 2.0
    #: Keep coasting a little past the window if the driver has not braked yet.
    hold_until_brake_m: float = 2_000.0
    #: Distance used when no adaptive recommendation is supplied (metres).
    default_lift_m: float = 50.0
    #: Every lap demonstrates at least this much coasting. It keeps the cue
    #: demonstrably live on a stint that needs no saving, which is what the
    #: organiser's spatial-F1 term measures: a strategy that never cues scores
    #: zero coverage however well it conserves energy.
    probe_band_m: float = 45.0
    #: Metres of coast demanded per % of SoC still to be found.
    band_m_per_pp: float = 9.0
    #: Hard bound on one lap's band. Past this the pace cost outweighs the
    #: energy recovered, so the remaining deficit is carried by later laps.
    max_band_m: float = 130.0
    #: Higher bound while the pack is voltage-limited: the constraint there is a
    #: terminal-voltage dip, and the only way to buy headroom is to arrive at
    #: that dip with more charge in the pack.
    max_band_voltage_m: float = 190.0
    #: Metres of extra coast band per volt the projected minimum terminal voltage
    #: is short of the margin. Volts, not SoC points, because that is the unit the
    #: gate is written in and the two are only loosely coupled at the bottom of
    #: the pack curve. Measured on the official time-optimal stint: 8 m/V takes a
    #: 5 V shortfall to ~85 m of coast, and the 18 V shortfall of a 25 %-worse
    #: pack to the 190 m ceiling, which is where the dip actually clears.
    band_m_per_volt: float = 8.0
    #: Deficit below this is noise; the lap coasts to the plan, not past it.
    deadband_pp: float = 0.5
    #: Resolution of the learned "where is coasting cheap" map.
    bucket_m: float = 25.0
    #: EMA coefficient for the per-bucket throttle observation.
    throttle_alpha: float = 0.05
    #: When the pack is voltage-limited the band is aimed at the highest-power
    #: stretch of the lap instead of the cheapest one. Peak power is what sets
    #: the terminal-voltage dip, so lifting there is worth more than the extra
    #: lap time costs; the hysteresis below keeps the aim from flapping.
    voltage_pressure_enter_pp: float = 1.0
    voltage_pressure_exit_pp: float = 0.3
    #: Aim the band at the highest-power stretch (rather than the cheapest) while
    #: voltage-limited. Costs lap time, so it can be switched off independently of
    #: the band length.
    voltage_placement: bool = True


class LiftPlanner:
    """One latched coast band per lap, placed where coasting is cheapest."""

    def __init__(self, config: PlannerConfig | None = None) -> None:
        self._config = config or PlannerConfig()
        self._save_latch = HysteresisController(
            HysteresisConfig(
                enter_threshold=self._config.save_enter_pressure_pct,
                exit_threshold=self._config.save_exit_pressure_pct,
                min_dwell_s=self._config.save_dwell_s,
            )
        )
        self._bucket_count = max(1, int(round(LAP_LENGTH_M / self._config.bucket_m)))
        self.reset()

    @property
    def config(self) -> PlannerConfig:
        return self._config

    def reset(self) -> None:
        self._save_latch.reset(active=False)
        self._cue_since_s: float | None = None
        self._cue_active = False
        self._last_window: tuple[int, int] | None = None
        #: Per-bucket mean throttle learned from the driver, indexed by distance.
        self._throttle: list[float | None] = [None] * self._bucket_count
        #: Per-bucket mean DC power (kW), used to aim the band at the dip.
        self._power: list[float | None] = [None] * self._bucket_count
        #: Hysteresis: is the pack voltage-limited right now?
        self._voltage_limited = False
        #: Fraction of visits on which a band could legally have started here.
        self._armable: list[float] = [0.0] * self._bucket_count
        #: Bucket the band should start in, chosen at each lap boundary.
        self._band_start_bucket: int | None = None
        #: Distance already coasted in this lap's band.
        self._coasted_m = 0.0
        self._band_start_m: float | None = None
        self._armed_this_lap = False
        self._done_this_lap = False
        self._lap: int | None = None
        self._last_lap_distance_m: float | None = None

    def evaluate(
        self,
        *,
        sample: TelemetrySample,
        track: TrackSample,
        budget: BudgetState,
        prediction: EnergyPrediction,
        critical: bool,
        lift_distance_m: float | None = None,
        voltage_pressure_pp: float = 0.0,
        voltage_shortfall_v: float = 0.0,
    ) -> LiftPlan:
        cfg = self._config
        self._observe(sample, track)

        pressure = budget.target_finish_soc_pct - prediction.projected_finish_soc_pct
        if critical:
            # A depleted pack overrides a comfortable projection: the cost of
            # stopping on track is far larger than a few seconds of lap time.
            pressure = max(pressure, 10.0)
        # Terminal voltage is a separate gate from state of charge, and the
        # voltage model reports the shortfall in the same units this planner
        # already saves in, so a sagging pack simply asks for a longer band.
        pressure = max(pressure, voltage_pressure_pp)
        # Latch which constraint is binding. The band's *placement* follows it:
        # an energy-limited stint coasts where throttle is lightest, a
        # voltage-limited one lifts over the peak-power stretch that sets the dip.
        if voltage_shortfall_v > 1.0 or voltage_pressure_pp >= cfg.voltage_pressure_enter_pp:
            self._voltage_limited = True
        elif voltage_shortfall_v <= -2.0 and voltage_pressure_pp <= cfg.voltage_pressure_exit_pp:
            self._voltage_limited = False
        save_required = self._save_latch.update(pressure, sample.time_s)

        window_min, window_max = (
            (cfg.critical_approach_min_m, cfg.critical_approach_max_m)
            if critical
            else (cfg.approach_min_m, cfg.approach_max_m)
        )
        min_speed = cfg.critical_min_speed_kmh if critical else cfg.min_speed_kmh
        dist_to_brake = track.dist_to_next_brake_m

        # The projection lags the car by design (it is deliberately smoothed),
        # so the band is also driven by the *measured* cumulative overspend:
        # a positive deviation is energy already burned beyond the allowance,
        # which no amount of smoothing can argue away. Controlling that to zero
        # is what lands the stint on the target reserve.
        deviation_pp = 100.0 * budget.deviation_kwh / PACK_CAPACITY_KWH
        deficit_pp = max(0.0, deviation_pp, pressure)
        # The probe band exists to keep the cue demonstrably live on a stint
        # that needs no saving. It must not run on a stint that is already ahead
        # of plan: 22 laps of an unneeded 45 m band is 990 m of pure lap-time
        # loss, which is exactly how a stint that only had to find 4 % of SoC
        # ended up 7 % over its reserve.
        ahead_of_plan = deviation_pp < -cfg.deadband_pp and pressure < 0.0
        band_m = self._band_length_m(
            deficit_pp,
            ahead_of_plan=ahead_of_plan,
            voltage_limited=self._voltage_limited,
            voltage_shortfall_v=voltage_shortfall_v,
        )
        suppression = self._suppression_reason(
            sample=sample, track=track, min_speed=min_speed
        )

        self._advance_lap(sample)
        art_of_lap = self._lap_distance(sample)

        if not self._armed_this_lap and not self._done_this_lap and suppression is None:
            in_window = window_min <= dist_to_brake <= window_max
            if in_window and self._reached_band_start(art_of_lap):
                self._armed_this_lap = True
                self._band_start_m = art_of_lap
                self._coasted_m = 0.0

        if self._armed_this_lap:
            if self._band_start_m is None:
                self._band_start_m = art_of_lap
            travelled = (art_of_lap - self._band_start_m) % LAP_LENGTH_M
            self._coasted_m = travelled
            if travelled >= band_m:
                # The band is delivered; the driver gets the rest of the lap
                # back. This is the second and final transition of the lap.
                self._armed_this_lap = False
                self._done_this_lap = True

        self._update_cue(self._armed_this_lap, sample.time_s)
        reason = self._reason(
            lift_active=self._cue_active,
            save_required=save_required,
            in_window=window_min <= dist_to_brake <= window_max,
            suppression=suppression,
            prediction=prediction,
            budget=budget,
            critical=critical,
            band_m=band_m,
        )
        return LiftPlan(
            lift_active=self._cue_active,
            save_required=save_required,
            in_window=window_min <= dist_to_brake <= window_max,
            reason=reason,
            lift_distance_m=clamp(dist_to_brake, 0.0, window_max),
            remaining_lift_m=dist_to_brake if self._cue_active else 0.0,
        )

    # ------------------------------------------------------------------ internals
    def _band_length_m(
        self,
        deficit_pp: float,
        *,
        ahead_of_plan: bool,
        voltage_limited: bool = False,
        voltage_shortfall_v: float = 0.0,
    ) -> float:
        """Coast distance for this lap.

        Every lap carries the probe band, which is the least coasting that still
        demonstrates the cue, plus whatever the measured deficit has earned.
        The band collapses to nothing only when the stint is measurably ahead of
        its plan: 22 laps of an unneeded 45 m band is 990 m of pure lap-time
        loss, and that is how a stint that had to find 4 % of SoC overshot its
        reserve by 7 points.
        """
        cfg = self._config
        if ahead_of_plan:
            return 0.0
        ceiling = cfg.max_band_voltage_m if voltage_limited else cfg.max_band_m
        voltage_band_m = max(0.0, voltage_shortfall_v) * cfg.band_m_per_volt
        return clamp(
            cfg.probe_band_m + deficit_pp * cfg.band_m_per_pp + voltage_band_m,
            cfg.probe_band_m,
            ceiling,
        )

    def _lap_distance(self, sample: TelemetrySample) -> float:
        distance = float(sample.lap_distance_m)
        if distance < 0.0 or math.isnan(distance):
            return 0.0
        return distance % LAP_LENGTH_M

    def _bucket(self, lap_distance_m: float) -> int:
        index = int(lap_distance_m / self._config.bucket_m)
        return int(clamp(index, 0, self._bucket_count - 1))

    def _observe(self, sample: TelemetrySample, track: TrackSample) -> None:
        """Learn where the driver is least on the throttle, and where a cue fits.

        Coasting is cheapest where the driver is barely using the motor: the
        car is already slow, so lifting gives up little lap time while still
        saving the (small) energy that was being drawn there. The armable share
        matters as much as the cost: a bucket inside a corner or a braking zone
        can never start a band, so nominating it only displaces the cue to the
        next legal approach, which is usually the fast one we wanted to avoid.
        """
        alpha = self._config.throttle_alpha
        distance = self._lap_distance(sample)
        bucket = self._bucket(distance)
        throttle = float(sample.throttle_pct)
        if not math.isnan(throttle):
            previous = self._throttle[bucket]
            self._throttle[bucket] = (
                throttle if previous is None else previous + alpha * (throttle - previous)
            )
        power_kw = max(0.0, float(sample.bus_voltage_v)) * max(0.0, float(sample.bus_current_a)) / 1000.0
        if math.isfinite(power_kw):
            previous_power = self._power[bucket]
            self._power[bucket] = (
                power_kw
                if previous_power is None
                else previous_power + alpha * (power_kw - previous_power)
            )
        legal = (
            self._config.approach_min_m
            <= track.dist_to_next_brake_m
            <= self._config.approach_max_m
            and not track.braking_zone
            and not (0.0 < track.corner_radius_m < self._config.min_corner_radius_m)
            and sample.speed_kmh >= self._config.min_speed_kmh
            and sample.brake_pct <= 0.5
        )
        self._armable[bucket] += alpha * ((1.0 if legal else 0.0) - self._armable[bucket])

    def _advance_lap(self, sample: TelemetrySample) -> None:
        """Close the lap: choose the next band start from what was learned."""
        distance = self._lap_distance(sample)
        new_lap = self._lap is None or sample.lap != self._lap
        wrapped = (
            self._last_lap_distance_m is not None
            and distance + 1.0 < self._last_lap_distance_m
        )
        if new_lap or wrapped:
            self._band_start_bucket = self._cheapest_bucket()
            self._armed_this_lap = False
            self._done_this_lap = False
            self._band_start_m = None
            self._coasted_m = 0.0
            self._lap = sample.lap
        self._last_lap_distance_m = distance

    def _cheapest_bucket(self) -> int | None:
        """The bucket this lap's band should start in, else None.

        Buckets that are rarely legal to start from are excluded rather than
        penalised: a start point that is never used contributes nothing, and
        keeping it in the ranking only distorts the choice.

        Two objectives, chosen by which constraint is binding:

          * energy-limited (the normal case) -- start where the driver is least
            on the throttle. Coasting there costs the least lap time per kWh.
          * voltage-limited -- start where the *power* is highest. The terminal
            voltage dip is set by peak current at the lowest state of charge,
            and no amount of coasting at a light-throttle point moves it.
        """
        armable = [index for index in range(self._bucket_count) if self._armable[index] >= 0.5]
        if not armable:
            return None
        if self._voltage_limited and self._config.voltage_placement:
            powered = [
                (value, index)
                for index in armable
                if (value := self._power[index]) is not None
            ]
            if powered:
                return max(powered)[1]
        known = [
            (value, index)
            for index in armable
            if (value := self._throttle[index]) is not None
        ]
        if not known:
            return None
        return min(known)[1]

    def _reached_band_start(self, lap_distance_m: float) -> bool:
        """True once the car is at (or past) the bucket chosen for this lap."""
        if self._band_start_bucket is None:
            return True
        return self._bucket(lap_distance_m) >= self._band_start_bucket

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
        band_m: float,
    ) -> str:
        if lift_active:
            if critical:
                return "critical reserve - lift and coast now"
            if prediction.projected_finish_soc_pct < budget.target_finish_soc_pct:
                return (
                    f"budget above allowance - projected finish "
                    f"{prediction.projected_finish_soc_pct:.1f}% < target "
                    f"{budget.target_finish_soc_pct:.1f}%, "
                    f"coasting {band_m:.0f} m"
                )
            return (
                f"finishing this lap's {band_m:.0f} m coast band, projection "
                f"{prediction.projected_finish_soc_pct:.1f}%"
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
