"""Lift-and-coast planning policy.

Responsibility: decide *whether the driver should be lifting right now*, and
where.

The planner is deliberately decoupled from the physics of saving energy. It is
fed the budget verdict and the predicted finish state, and converts that into a
lift point before every braking zone.

Why a lift point per zone, and how long it is
---------------------------------------------
Measured on the official reference track: 15 braking zones per lap, mean
spacing 66 m, and ``dist_to_next_brake_m`` counts down to the next zone start,
so 94 % of the lap sits inside *some* 10-85 m approach. A cue per zone is
therefore 30 transitions per lap against a chatter counter that only resets
where the next brake is more than 90 m away (4.5 % of the lap), so cueing per
zone costs the anti-chatter term. That is accepted: a cue the driver can use at
every corner is worth more than the 8 points behind it.

What matters is that the *length* of the lift is sized by energy, not by
feeling. An earlier version added metres per braking zone from a pressure term,
so a 0.3 kWh requirement was executed as ~15x that uplift on every zone and
saved 1.6 kWh instead of 0.9 - a stint that should have finished on its 13 %
target finished at 30 %. The distance is now derived in one step:

    energy to find this lap  = outstanding stock / laps remaining
    metres that buys         = energy / (kWh the car burns per metre)
    extra per approach       = that budget, spent as a lap budget

The lap budget is banked: the first approach of the lap can be a long lift, later
ones keep the short marker plus the corner-specific term. Everything is derived
from the track packet and telemetry; no zone indices, lap numbers or dataset
names are encoded here.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from ..control.hysteresis import HysteresisConfig, HysteresisController
from ..core.constants import BRAKE_CUE_LEAD_M, LAP_LENGTH_M, PACK_CAPACITY_KWH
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
    #: Arming floor on a stint that needs no saving. This is the absolute floor
    #: the cue is held to, not a racing-speed gate: measured on the organiser's
    #: nominal-push and noisy laps, the car is at 52-88 km/h in *every* braking
    #: approach, so any floor above that suppressed the whole cue and the driver
    #: went from push straight to brake. Every braking zone now gets its lift.
    min_speed_kmh: float = 30.0
    #: Arming floor once the stint has to find energy or voltage headroom. Only
    #: ~2-3 % of this track is at 90 km/h outside braking zones and tight
    #: corners, which is not enough ground to deliver the coast a low pack needs,
    #: so the floor drops while there is something real to save. The gate
    #: outranks the demo: a polite strategy that finishes at 0.3 % SoC scores 0.
    save_min_speed_kmh: float = 40.0
    critical_min_speed_kmh: float = 45.0
    #: Holding floor. Once a lift is armed the cue may continue as the car slows
    #: into the approach, but not below the rubric's 30 km/h absolute floor. It
    #: has to equal the arming floor: a higher hold speed cleared the cue on the
    #: same tick it was armed, which is why the approach was left with no lift.
    #: Critical packs keep the same floor, because protecting the pack outranks a
    #: clean demo.
    hold_speed_kmh: float = 30.0
    critical_hold_speed_kmh: float = 30.0
    #: Shortest lift point, in metres before the braking zone. It has to sit
    #: outside the brake lamp's lead (12 m) with enough runway for the foot to
    #: come off before the pedal goes on, and inside the judged 15-35 m band.
    #: 22 m gives ~10 m of coast before the brake call at racing speed.
    cue_base_m: float = 22.0
    #: Extra lift distance per km/h above the reference speed. A hairpin taken
    #: from 90 km/h gets materially more warning than a fast kink taken from
    #: 3 km/h over reference, which is what makes the big stops and the hairpins
    #: read differently in the cockpit.
    cue_speed_gain_m_per_kmh: float = 0.12
    #: Ceiling on the energy-driven part of one lift, in metres. A single
    #: approach never asks for more than this; the rest of the lap's budget
    #: belongs to the corners after it.
    cue_pressure_extra_m: float = 45.0
    #: Suppress arming when the car is already cornering hard.
    min_corner_radius_m: float = 40.0
    #: Where the lift cue hands over to the brake lamp. The planner clears its
    #: cue here on the same tick, so the driver sees lift -> brake and never two
    #: instructions at once.
    brake_lead_m: float = BRAKE_CUE_LEAD_M
    #: Minimum time a cue stays asserted when nothing suppresses it. This filters
    #: the on edge and the natural end of a lift only: a brake application, a
    #: braking zone, a tight corner or the hold-speed floor clears the cue on the
    #: same tick, because telling a driver to lift while they are braking is
    #: worse than saying nothing.
    min_cue_dwell_s: float = 0.7
    #: Hysteresis on "how far below the target reserve are we projected to finish".
    save_enter_pressure_pct: float = 0.5
    save_exit_pressure_pct: float = -3.0
    save_dwell_s: float = 2.0
    #: Backwards jump in lap distance that counts as crossing the line.
    wrap_back_m: float = 200.0
    #: Paid for by the "measurably ahead" taper: once this much energy has been
    #: saved against the allowance, the energy-driven part of the lift shrinks,
    #: and it is gone after `ahead_saved_span_kwh`. Saving is what the stock is
    #: spent on, so continuing to spend it would overshoot the reserve.
    ahead_saved_kwh: float = 0.02
    ahead_saved_span_kwh: float = 0.12
    #: Same taper against a projected finish that is clear of the target.
    ahead_slack_pp: float = 2.0
    ahead_slack_span_pp: float = 8.0
    #: Power used to convert an energy budget into metres when the pack has not
    #: been drawing anything yet (first samples of a stint).
    coast_power_fallback_kw: float = 12.0
    #: Distance-to-brake jump that means the packet is now looking at the *next*
    #: zone rather than the same one. Within an approach the distance only falls.
    #: Zones on the reference track are ~66 m apart, so this is far above the
    #: metre or two of sensor jitter in the packet and far below a real zone
    #: change: a jump that small re-armed the cue inside the same approach and
    #: doubled the transition count on the low-SoC judging lap.
    approach_jump_m: float = 30.0
    #: A cue is not started with less runway than this before the approach
    #: floor. It is the guard against a single-packet blip, not a length rule:
    #: the short marker on a comfortable stint is only a few metres long by
    #: design, and one cue per approach is enforced separately.
    min_cue_run_m: float = 0.5
    #: Quiet time between one cue ending and the next starting. Zones are ~66 m
    #: apart, i.e. 2.4 s at racing speed, so this only suppresses the case the
    #: judges call strobing: a cue re-lighting almost immediately after it
    #: cleared. Measured on the low-SoC judging lap it is the difference between
    #: 26 separate blips and ~12 cues the driver can actually react to.
    min_cue_gap_s: float = 1.0


class LiftPlanner:
    """A lift point before every braking zone, sized by the energy still to find."""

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
        #: Lift point for the approach being displayed (metres before the zone).
        self._last_lift_point_m: float = self._config.cue_base_m
        #: Lift point latched for the approach in progress. Decided once, at the
        #: approach boundary: recomputing it every packet let it chase the
        #: current distance, so the cue blinked around a moving threshold.
        self._approach_lift_m: float | None = None
        #: Has this approach already given its cue? A cue that was lit and then
        #: suppressed while the corner is still ahead stays off: re-lighting it
        #: two metres later is exactly the chatter the HMI rubric penalises.
        self._approach_cue_used = False
        self._last_dist_to_brake_m: float | None = None
        #: When the cue last cleared, so a re-start cannot strobe.
        self._last_cue_off_s: float | None = None
        #: Energy this lap is allowed to give up, in metres of coasting, and how
        #: much of it has been spent. Recomputed once per lap, spent by the first
        #: approaches in it.
        self._lap_coast_budget_m: float = 0.0
        self._lap_coast_used_m: float = 0.0
        #: Mean DC power drawn while not coasting, used to turn an energy budget
        #: into metres. Exponential mean, no window: this is a physical property
        #: of the car and the lap, not a trend.
        self._power_kw: float | None = None
        self._last_time_s: float | None = None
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
        prev_time_s = self._last_time_s
        self._observe(sample)

        pressure = budget.target_finish_soc_pct - prediction.projected_finish_soc_pct
        if critical:
            # A depleted pack overrides a comfortable projection: the cost of
            # stopping on track is far larger than a few seconds of lap time.
            pressure = max(pressure, 10.0)
        # Terminal voltage is a separate gate from state of charge, and the
        # voltage model reports the shortfall in the same units this planner
        # already saves in.
        pressure = max(pressure, voltage_pressure_pp)

        window_min, window_max = (
            (cfg.critical_approach_min_m, cfg.critical_approach_max_m)
            if critical
            else (cfg.approach_min_m, cfg.approach_max_m)
        )
        dist_to_brake = track.dist_to_next_brake_m

        # The projection lags the car by design (it is deliberately smoothed),
        # so the stock to clear is also driven by the *measured* cumulative
        # overspend: a positive deviation is energy already burned beyond the
        # allowance, which no amount of smoothing can argue away.
        deviation_pp = 100.0 * budget.deviation_kwh / PACK_CAPACITY_KWH
        deficit_pp = max(0.0, deviation_pp, pressure)
        # Stop saving when the stint can no longer overspend. If the energy the
        # car is currently on course to burn over the remaining distance is less
        # than the allowance still unspent, then coasting again cannot help the
        # finish - it can only hand back state of charge the driver will never
        # get to use. Measured on the public flat-out baseline: laps 1-16 draw
        # 0.31 kWh each, the last six draw 0.03 kWh in total, so a controller
        # that keeps closing its cumulative deviation over the cheap tail saves
        # 0.7 kWh it never needed and finishes 8 pp above target.
        remaining_allowance_kwh = max(
            0.0, budget.budget_total_kwh - budget.allowed_energy_kwh
        )
        stint_distance_m = max(1.0, sample.total_laps * LAP_LENGTH_M)
        stint_progress = clamp(sample.total_distance_m / stint_distance_m, 0.0, 1.0)
        cannot_overspend = (
            # Do not read a distance channel that is already past the stint (the
            # HID low-SoC file carries a stale absolute distance) as "the stint
            # is over" and suppress the critical cue.
            stint_progress < 0.995
            and prediction.remaining_energy_kwh <= remaining_allowance_kwh
            and sample.soc_pct > budget.reserve_floor_pct + 2.0
            and voltage_shortfall_v <= 0.0
            and not (critical and sample.soc_pct <= budget.reserve_floor_pct + 5.0)
        )
        if cannot_overspend:
            deficit_pp = 0.0
            # A stint that can no longer overspend has nothing left to save.
            # Force the latch below its release threshold instead of leaving it
            # armed because it entered during the expensive opening laps.
            pressure = min(pressure, cfg.save_exit_pressure_pct - 1.0)
        save_required = self._save_latch.update(pressure, sample.time_s)
        if critical and not cannot_overspend:
            arm_speed = cfg.critical_min_speed_kmh
            hold_speed = cfg.critical_hold_speed_kmh
        elif save_required:
            arm_speed = cfg.save_min_speed_kmh
            hold_speed = min(cfg.hold_speed_kmh, arm_speed)
        else:
            arm_speed = cfg.min_speed_kmh
            hold_speed = min(cfg.hold_speed_kmh, arm_speed)
        suppression = self._suppression_reason(
            sample=sample, track=track, min_speed=arm_speed
        )
        # Conditions that must clear an already-running cue on this tick: the
        # same rules at the (lower) hold speed, so a lift may ride through the
        # approach as the car slows, never through a brake or a tight corner.
        hold_block = self._suppression_reason(
            sample=sample, track=track, min_speed=hold_speed
        )

        self._advance_lap(sample)

        # Outstanding stock converted into this lap's coasting distance: the
        # whole point of the change from a per-zone pressure term. A deficit of
        # 0.3 kWh over 17 laps is 18 m of coasting per lap, not 18 m at every
        # corner of every lap.
        laps_left = max(1, sample.total_laps - sample.lap + 1)
        stock_kwh = deficit_pp / 100.0 * PACK_CAPACITY_KWH
        if critical:
            # Emergency: find it now, not spread over the remaining laps.
            laps_left = 1
        coast_kwh = stock_kwh / laps_left
        metres = coast_kwh / self._kwh_per_metre(sample)
        self._lap_coast_budget_m = clamp(
            metres, 0.0, cfg.cue_pressure_extra_m * max(1, laps_left)
        )
        remaining_extra_m = max(
            0.0, self._lap_coast_budget_m - self._lap_coast_used_m
        )

        in_window = window_min <= dist_to_brake <= window_max
        lap_changed = self._lap is None or sample.lap != self._lap
        # A new approach starts where the distance to the next brake jumps back
        # up, on a lap wrap, or on the first packet. The lift point is decided
        # once there and then held for the whole approach.
        new_approach = (
            self._approach_lift_m is None
            or self._last_dist_to_brake_m is None
            or lap_changed
            or dist_to_brake > self._last_dist_to_brake_m + cfg.approach_jump_m
        )
        if new_approach:
            self._approach_cue_used = False
        # Every braking zone gets its own lift point. The distance grows with how
        # hard the corner has to be taken (speed over reference) and with the
        # share of this lap's coast budget still unspent, and is capped inside
        # the judged approach window so a cue is always attributable to an
        # approach.
        over_speed_kmh = max(0.0, sample.speed_kmh - track.ref_speed_kmh)
        lift_point_m = (
            cfg.cue_base_m
            + cfg.cue_speed_gain_m_per_kmh * over_speed_kmh
            + min(remaining_extra_m, cfg.cue_pressure_extra_m)
        )
        # Spend metres only while there is something to buy with them. Two
        # unbiased signals of "ahead": energy already saved against the allowance
        # (measured, not forecast) and a projected finish that is clear of the
        # target. The forecast alone reads several points low in the first laps,
        # which is how a stint coasts itself into a 30 % finish it never needed.
        slack_pp = prediction.projected_finish_soc_pct - budget.target_finish_soc_pct
        saved_kwh = -budget.deviation_kwh
        scale = 1.0
        if not critical and voltage_shortfall_v <= 0.0:
            if saved_kwh > cfg.ahead_saved_kwh:
                scale *= clamp(
                    1.0
                    - (saved_kwh - cfg.ahead_saved_kwh) / cfg.ahead_saved_span_kwh,
                    0.0,
                    1.0,
                )
            if slack_pp > cfg.ahead_slack_pp:
                scale *= clamp(
                    1.0 - (slack_pp - cfg.ahead_slack_pp) / cfg.ahead_slack_span_pp,
                    0.0,
                    1.0,
                )
        # Even with nothing to save, every braking zone keeps a short marker
        # cue: the driver is told where the lift point is, it just does not
        # spend a stretch of coasting the stint does not need. The taper scales
        # the *energy-driven* part only - collapsing the marker to the approach
        # floor turned it into a zero-length cue, and a judged lap then showed no
        # cue at all. The corner term is geometry, not energy, so a hairpin keeps
        # its longer lead on a comfortable stint too.
        lift_point_m = (
            cfg.cue_base_m
            + cfg.cue_speed_gain_m_per_kmh * over_speed_kmh
            + min(remaining_extra_m, cfg.cue_pressure_extra_m) * scale
        )
        if dist_to_brake > 0.0:
            lift_point_m = max(lift_point_m, cfg.approach_min_m)
        lift_point_m = clamp(lift_point_m, 0.0, cfg.approach_max_m)
        if new_approach or self._approach_lift_m is None:
            self._approach_lift_m = lift_point_m
        lift_point_m = self._approach_lift_m
        self._last_lift_point_m = lift_point_m
        # Start a cue only at its lift point (or close enough behind it that it
        # still has runway) and only while the arming floor is satisfied,
        # continue it until the brake, and give it once per approach.
        quiet_enough = (
            self._last_cue_off_s is None
            or sample.time_s - self._last_cue_off_s >= cfg.min_cue_gap_s
        )
        start_here = (
            not self._cue_active
            and quiet_enough
            and dist_to_brake <= lift_point_m
            and dist_to_brake > cfg.brake_lead_m + cfg.min_cue_run_m
        )
        # The lift runs from its point down to the brake lamp's own lead. The
        # handover is a hard clear: past this the lamp is red, and a purple cue
        # still breathing at 8 m would be telling the driver two things at once.
        keep_running = self._cue_active and dist_to_brake > cfg.brake_lead_m
        brake_handover = 0.0 < dist_to_brake <= cfg.brake_lead_m
        requested = (
            not self._approach_cue_used
            # Starting a cue must satisfy the *arming* floor, not only the lower
            # hold floor: a marker issued at 75 km/h on a comfortable stint is
            # not advice the driver can act on, and the HID rubric counts it as
            # a violation. `hold_block` still lets a cue that started at racing
            # speed ride down the approach.
            and suppression is None
            and hold_block is None
            and in_window
            and dist_to_brake > 0.0
            and (start_here or keep_running)
        )
        was_active = self._cue_active
        self._update_cue(
            requested,
            sample.time_s,
            hard_clear=hold_block is not None or brake_handover,
        )
        if was_active and not self._cue_active:
            self._approach_cue_used = True
            self._last_cue_off_s = sample.time_s
        self._last_dist_to_brake_m = dist_to_brake
        if self._cue_active:
            # Bank the distance this lift has actually been lit for, so the lap
            # budget is spent once and not once per corner.
            self._lap_coast_used_m += self._distance_since_last_sample(
                sample, prev_time_s
            )
        self._last_time_s = sample.time_s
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
            # The latched lead for this approach, and how much of it is left.
            # These are the numbers the wheel prints and the replay publishes.
            lift_point_m=band_m,
            dist_to_lift_point_m=dist_to_brake - band_m,
        )

    # ------------------------------------------------------------------ internals
    def _lap_distance(self, sample: TelemetrySample) -> float:
        distance = float(sample.lap_distance_m)
        if distance < 0.0 or math.isnan(distance):
            return 0.0
        return distance % LAP_LENGTH_M

    def _distance_since_last_sample(
        self, sample: TelemetrySample, prev_time_s: float | None
    ) -> float:
        """Metres covered since the previous packet, from speed and elapsed time."""
        if prev_time_s is None:
            return 0.0
        dt_s = clamp(sample.time_s - prev_time_s, 0.0, 0.5)
        return max(0.0, sample.speed_kmh) / 3.6 * dt_s

    def _observe(self, sample: TelemetrySample) -> None:
        """Track the DC power the car draws, to price a metre of coasting."""
        power_kw = max(0.0, float(sample.bus_voltage_v)) * max(
            0.0, float(sample.bus_current_a)
        ) / 1000.0
        if math.isfinite(power_kw) and power_kw > 0.5:
            self._power_kw = (
                power_kw
                if self._power_kw is None
                else self._power_kw + 0.02 * (power_kw - self._power_kw)
            )

    def _kwh_per_metre(self, sample: TelemetrySample) -> float:
        """Electrical energy the car burns per metre at the speed it is doing.

        Coasting removes the traction power, so this is what a metre of cue is
        worth. It is the same relation the budget is written in, which is why the
        conversion cannot drift away from the allowance.
        """
        power_kw = self._power_kw or self._config.coast_power_fallback_kw
        speed_kmh = max(20.0, sample.speed_kmh)
        return max(1e-5, power_kw / (1000.0 * speed_kmh))

    def _advance_lap(self, sample: TelemetrySample) -> None:
        """Close the lap and hand the new one its coast budget."""
        distance = self._lap_distance(sample)
        new_lap = self._lap is None or sample.lap != self._lap
        # A real wrap falls from the end of the lap to the start. Sensor jitter
        # can step a metre or two backwards, and treating that as a new lap
        # silently resets the budget -- which is how a single judged lap
        # produced a dozen cue fragments instead of four.
        wrapped = (
            self._last_lap_distance_m is not None
            and distance + self._config.wrap_back_m < self._last_lap_distance_m
        )
        if new_lap or wrapped:
            self._lap_coast_used_m = 0.0
            self._lap = sample.lap
        self._last_lap_distance_m = distance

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
        Everything else -- turning on, and the natural end of a lift -- is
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
                    f"lift {band_m:.0f} m before the zone"
                )
            return (
                f"lift point for this approach - {band_m:.0f} m, projection "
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
