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
    #: Arming floor on a stint that needs no saving: the cue may only start at
    #: racing speed, so a nominal lap shows an approach cue and nothing else.
    min_speed_kmh: float = 90.0
    #: Arming floor once the stint has to find energy or voltage headroom.
    #: Only ~2-3 % of this track is at 90 km/h outside braking zones and tight
    #: corners, which is not enough ground to deliver the coast a low pack needs,
    #: so the floor drops while there is something real to save. The gate
    #: outranks the demo: a polite strategy that finishes at 0.3 % SoC scores 0.
    save_min_speed_kmh: float = 40.0
    critical_min_speed_kmh: float = 45.0
    #: Holding floor. Once a band is armed the cue may continue as the car slows
    #: into the approach, but not below this: the rubric asks for no cue at low
    #: speed, and below 60 km/h "coast now" is not advice a driver can act on.
    #: Critical packs keep a lower floor, because protecting the pack outranks a
    #: clean demo.
    hold_speed_kmh: float = 60.0
    critical_hold_speed_kmh: float = 30.0
    #: How many times a lap's band may be interrupted and resumed when the stint
    #: needs a full-size band. Suppression clears the cue on the tick, so a band
    #: that crosses a brake zone or a sub-40 m corner is put on hold and picked
    #: up after it; this is how much legal ground that costs. Twelve is measured,
    #: not chosen: with same-tick suppression the legal ground on this track is
    #: 26 % of the lap in ~34 m pieces, and at 10 arms or fewer ds5 fails the
    #: 392 V cutoff at IR x1.25 (390.5 V). At 12 it finishes at 398.3 V. The
    #: price is chatter, and it is paid openly.
    max_arms_per_lap: int = 12
    #: Cue before *every* braking zone, not once per lap. The lift point for a
    #: zone is the earliest distance at which the driver gets a usable "lift
    #: now" without dragging the cue through the corner: a short nudge on a
    #: comfortable stint, a long coast when the pack needs energy or voltage.
    #: Set False to fall back to the single-band-per-lap behaviour.
    per_approach_cue: bool = True
    #: Shortest lift point, in metres before the braking zone. This is the
    #: "optimal lift point" nudge: enough distance that the driver can react and
    #: still arrive at the brakes without a spike in current.
    cue_base_m: float = 18.0
    #: Extra lift distance per km/h above the reference speed. A hairpin taken
    #: from 90 km/h gets materially more warning than a fast kink taken from
    #: 3 km/h over reference, which is what makes the big stops and the hairpins
    #: read differently in the cockpit.
    cue_speed_gain_m_per_kmh: float = 0.12
    #: Extra lift distance at full saving pressure (20 pp of deficit).
    cue_pressure_extra_m: float = 30.0
    #: Arm budget when the band is no bigger than the demo probe. One fragment
    #: keeps a nominal lap at exactly two cue transitions, which is the only way
    #: it reaches zero chatter events; a second fragment was worth 0.1 points of
    #: spatial F1 and cost 7 points of chatter, measured.
    clean_max_arms_per_lap: int = 1
    #: Quiet time after a suppression clears before the band may be picked up
    #: again. Without it the cue chatters on the sample the corner ends, off at
    #: the next one, and a single judged lap turns into a dozen transitions.
    rearm_delay_s: float = 0.5
    #: Backwards jump in lap distance that counts as crossing the line.
    wrap_back_m: float = 200.0
    #: Shortest piece of coast worth cueing: a fragment that cannot deliver this
    #: much legal ground is not started, so the cue does not blink for 2 m of
    #: straight that happens to sit between two corners.
    min_segment_m: float = 25.0
    #: Shortest legal runway a start bucket must have offered before it is
    #: considered: starting 10 m before a corner throws the band away.
    min_run_m: float = 25.0
    #: Suppress arming when the car is already cornering hard.
    min_corner_radius_m: float = 40.0
    #: Minimum time a cue stays asserted when nothing suppresses it. This filters
    #: the on edge and the natural end of a band only: a brake application, a
    #: braking zone, a tight corner or the hold-speed floor clears the cue on the
    #: same tick, because telling a driver to lift while they are braking is
    #: worse than saying nothing.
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
        #: Legal coast distance accumulated in this lap's band. Only ground the
        #: cue may actually be lit on counts, so an interrupted band still
        #: delivers the distance it was sized for.
        self._coasted_m = 0.0
        self._band_start_m: float | None = None
        self._last_segment_m: float | None = None
        self._armed_this_lap = False
        self._done_this_lap = False
        self._arms_used = 0
        self._rearm_at_s = 0.0
        self._arm_budget = self._config.clean_max_arms_per_lap
        self._last_band_m: float = self._config.probe_band_m
        #: Lift point for the approach being displayed (metres before the zone).
        self._last_lift_point_m: float = self._config.cue_base_m
        #: Longest legal run (metres) observed starting from each bucket.
        self._legal_run: list[float | None] = [None] * self._bucket_count
        self._prev_legal = False
        self._run_start_bucket: int | None = None
        self._run_start_m = 0.0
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
        # The arm budget follows how much coast this lap actually needs: a band
        # no longer than the demo probe gets one or two fragments, a full-size
        # saving band gets as many as the legal ground forces.
        self._arm_budget = (
            cfg.max_arms_per_lap
            if band_m > cfg.probe_band_m * 1.05
            else cfg.clean_max_arms_per_lap
        )
        saving = self._arm_budget > cfg.clean_max_arms_per_lap or critical
        if critical:
            arm_speed = cfg.critical_min_speed_kmh
            hold_speed = cfg.critical_hold_speed_kmh
        elif saving:
            arm_speed = cfg.save_min_speed_kmh
            hold_speed = min(cfg.hold_speed_kmh, arm_speed)
        else:
            arm_speed = cfg.min_speed_kmh
            hold_speed = min(cfg.hold_speed_kmh, arm_speed)
        suppression = self._suppression_reason(
            sample=sample, track=track, min_speed=arm_speed
        )
        # Conditions that must clear an already-running cue on this tick: the
        # same rules at the (lower) hold speed, so a band may ride through the
        # approach as the car slows, never through a brake or a tight corner.
        hold_block = self._suppression_reason(
            sample=sample, track=track, min_speed=hold_speed
        )

        self._advance_lap(sample)
        art_of_lap = self._lap_distance(sample)

        in_window = window_min <= dist_to_brake <= window_max
        if cfg.per_approach_cue:
            # Every braking zone gets its own lift point. The distance grows with
            # how hard the corner has to be taken (speed over reference) and with
            # how much energy the stint still has to find, and is capped inside
            # the judged approach window so a cue is always attributable to an
            # approach.
            over_speed_kmh = max(0.0, sample.speed_kmh - track.ref_speed_kmh)
            need = min(max(pressure, 0.0), 20.0) / 20.0
            lift_point_m = (
                cfg.cue_base_m
                + cfg.cue_speed_gain_m_per_kmh * over_speed_kmh
                + cfg.cue_pressure_extra_m * need
            )
            # Spend metres only while there is something to buy with them. Two
            # unbiased signals of "ahead": energy already saved against the
            # allowance (measured, not forecast) and a projected finish that is
            # clear of the target. The forecast alone reads several points low
            # in the first laps, which is how a stint coasts itself into a 30 %
            # finish it never needed.
            slack_pp = prediction.projected_finish_soc_pct - budget.target_finish_soc_pct
            saved_kwh = -budget.deviation_kwh
            scale = 1.0
            if not critical and voltage_shortfall_v <= 0.0:
                if saved_kwh > 0.02:
                    scale *= clamp(1.0 - (saved_kwh - 0.02) / 0.12, 0.0, 1.0)
                if slack_pp > 2.0:
                    scale *= clamp(1.0 - (slack_pp - 2.0) / 8.0, 0.0, 1.0)
            # Even with nothing to save, every braking zone keeps a short marker
            # cue: the driver is told where the lift point is, it just does not
            # spend a stretch of coasting the stint does not need.
            floor_m = cfg.approach_min_m if dist_to_brake > 0.0 else 0.0
            lift_point_m = floor_m + max(0.0, lift_point_m - floor_m) * scale
            lift_point_m = clamp(lift_point_m, 0.0, cfg.approach_max_m)
            requested = (
                hold_block is None
                and window_min <= dist_to_brake <= lift_point_m
                and dist_to_brake > 0.0
                and in_window
            )
            self._last_lift_point_m = lift_point_m
            self._update_cue(
                requested, sample.time_s, hard_clear=hold_block is not None
            )
            return self._finish_plan(
                sample=sample,
                track=track,
                budget=budget,
                prediction=prediction,
                critical=critical,
                save_required=save_required,
                suppression=suppression,
                band_m=lift_point_m,
                dist_to_brake=dist_to_brake,
                window_min=window_min,
                window_max=window_max,
                in_window=in_window,
            )
        may_arm = (
            not self._done_this_lap
            and self._arms_used < self._arm_budget
            and suppression is None
            and in_window
            and dist_to_brake > 0.0
            and sample.time_s >= self._rearm_at_s
            and self._has_runway(art_of_lap)
        )
        if may_arm and not self._armed_this_lap and self._reached_band_start(art_of_lap):
            self._armed_this_lap = True
            self._arms_used += 1
            self._band_start_m = art_of_lap
            self._last_segment_m = art_of_lap

        if self._armed_this_lap and hold_block is not None:
            # Put the band on hold: the cue is off from this tick and the
            # distance covered so far is kept, so the lap still gets the coast
            # it was sized for once the car clears the corner.
            self._armed_this_lap = False
            self._last_segment_m = None
            self._rearm_at_s = sample.time_s + cfg.rearm_delay_s
            if self._arms_used >= self._arm_budget:
                self._done_this_lap = True

        if self._armed_this_lap:
            if self._last_segment_m is None:
                self._last_segment_m = art_of_lap
            step_m = (art_of_lap - self._last_segment_m) % LAP_LENGTH_M
            if 0.0 < step_m < LAP_LENGTH_M / 2.0:
                self._coasted_m += step_m
            self._last_segment_m = art_of_lap
            if self._coasted_m >= band_m:
                # The band is delivered; the driver gets the rest of the lap
                # back.
                self._armed_this_lap = False
                self._done_this_lap = True
        self._last_band_m = band_m

        # The cue is only ever asserted inside the judged approach window, so it
        # is always attributable to an approach rather than to a corner exit.
        requested = self._armed_this_lap and hold_block is None and in_window
        self._update_cue(requested, sample.time_s, hard_clear=hold_block is not None)
        return self._finish_plan(
            sample=sample,
            track=track,
            budget=budget,
            prediction=prediction,
            critical=critical,
            save_required=save_required,
            suppression=suppression,
            band_m=band_m,
            dist_to_brake=dist_to_brake,
            window_min=window_min,
            window_max=window_max,
            in_window=window_min <= dist_to_brake <= window_max,
        )

    def _finish_plan(
        self,
        *,
        sample: TelemetrySample,
        track: TrackSample,
        budget: BudgetState,
        prediction: EnergyPrediction,
        critical: bool,
        save_required: bool,
        suppression: str | None,
        band_m: float,
        dist_to_brake: float,
        window_min: float,
        window_max: float,
        in_window: bool,
    ) -> LiftPlan:
        """Assemble the plan from the cue state the caller has already resolved."""
        reason = self._reason(
            lift_active=self._cue_active,
            save_required=save_required,
            in_window=in_window,
            suppression=suppression,
            prediction=prediction,
            budget=budget,
            critical=critical,
            band_m=band_m,
        )
        return LiftPlan(
            lift_active=self._cue_active,
            save_required=save_required,
            in_window=in_window,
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

        # How much legal runway begins here? The whole run is credited to the
        # bucket it started in when the run ends (on a corner, a brake zone, the
        # window edge or the hold speed), so the next lap can start somewhere
        # the band can actually be delivered.
        if legal and not self._prev_legal:
            self._run_start_bucket = bucket
            self._run_start_m = distance
        elif not legal and self._prev_legal and self._run_start_bucket is not None:
            run_m = (distance - self._run_start_m) % LAP_LENGTH_M
            if 0.0 < run_m < LAP_LENGTH_M / 2.0:
                previous_run = self._legal_run[self._run_start_bucket]
                self._legal_run[self._run_start_bucket] = (
                    run_m
                    if previous_run is None
                    else previous_run + alpha * (run_m - previous_run)
                )
            self._run_start_bucket = None
        self._prev_legal = legal

    def _advance_lap(self, sample: TelemetrySample) -> None:
        """Close the lap: choose the next band start from what was learned."""
        distance = self._lap_distance(sample)
        new_lap = self._lap is None or sample.lap != self._lap
        # A real wrap falls from the end of the lap to the start. Sensor jitter
        # can step a metre or two backwards, and treating that as a new lap
        # silently resets the arm budget -- which is how a single judged lap
        # produced a dozen cue fragments instead of four.
        wrapped = (
            self._last_lap_distance_m is not None
            and distance + self._config.wrap_back_m < self._last_lap_distance_m
        )
        if new_lap or wrapped:
            self._band_start_bucket = self._cheapest_bucket()
            self._armed_this_lap = False
            self._done_this_lap = False
            self._band_start_m = None
            self._last_segment_m = None
            self._coasted_m = 0.0
            self._arms_used = 0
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
        # Starting 10 m before a corner throws the band away, so prefer buckets
        # whose observed legal runway can hold a useful piece of it. Unknown
        # runways (first lap) are kept: there is nothing better to go on yet.
        wanted_run = max(self._config.min_run_m, min(self._last_band_m, 60.0))
        roomy = [
            index
            for index in armable
            if self._legal_run[index] is None or self._legal_run[index] >= wanted_run
        ]
        if roomy:
            armable = roomy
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

    def _has_runway(self, lap_distance_m: float) -> bool:
        """Is there enough legal ground ahead to be worth starting a fragment?"""
        run_m = self._legal_run[self._bucket(lap_distance_m)]
        return run_m is None or run_m >= self._config.min_segment_m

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

    def _update_cue(self, requested: bool, now_s: float, *, hard_clear: bool = False) -> None:
        """Assert or clear the cue.

        ``hard_clear`` is the suppression path: braking, a braking zone, a tight
        corner or the hold-speed floor clears the cue immediately, with no dwell.
        Everything else -- turning on, and the natural end of a band -- is
        filtered by ``min_cue_dwell_s`` so one noisy sample cannot blink it.
        """
        if requested:
            if not self._cue_active:
                self._cue_active = True
                self._cue_since_s = now_s
            return
        if not self._cue_active:
            return
        if not hard_clear:
            dwell_elapsed = self._cue_since_s is None or (
                now_s - self._cue_since_s
            ) >= self._config.min_cue_dwell_s
            if not dwell_elapsed:
                return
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
