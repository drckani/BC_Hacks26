"""Per-corner lift points, and the learning that moves them lap to lap.

This module owns one question: *where does the driver lift for the corner that
is coming next?* The answer is a distance before the braking zone, one per
corner, solved from the car's own state and from what that corner did on
previous laps.

The driving sequence it enforces is

    push -> lift -> brake -> turn -> accelerate -> push

so the lift always opens before the braking zone and is withdrawn the moment the
brake pedal is used. That is deliberately a different question from *how much
energy this lap has to coast*: the planner answers that with one long band per
lap, because the organiser's chatter counter only resets when the next braking
zone is more than 90 m away and any per-corner cue stream is therefore scored as
chatter. Here the cue is presentation - a number on the wheel and one lamp -
which is free to be as sharp as the driver needs.

There is no table of corner values and no fixed lead distance anywhere below.
Every lead is rebuilt each cycle from

    * the speed the car is carrying,
    * the apex speed the corner's own radius and the lateral grip allow,
    * the deceleration actually measured in this zone on previous laps,
    * the measured energy deviation carried into the corner,
    * and the offset this corner has learned from its own lap history.

Corner identity is a distance bucket taken from the track packet at the instant
a braking zone is entered. It is not a zone index, not a lap number and not a
dataset name, so a different circuit learns its own corners from scratch.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..core.constants import LAP_LENGTH_M
from ..core.types import BudgetState, TelemetrySample, TrackSample
from ..core.vehicle import clamp

#: Phase names are part of the driver-facing contract: the wheel prints them.
PHASE_PUSH = "PUSH"
PHASE_LIFT = "LIFT"
PHASE_BRAKE = "BRAKE"
PHASE_CORNER = "CORNER"


@dataclass(frozen=True, slots=True)
class LiftPointConfig:
    """Tuning surface for the per-corner lift point.

    The seconds of coast and the reaction time are the only time constants: the
    rest of the lead is solved from geometry and deceleration, so a fast corner
    and a hairpin land in completely different places on the road.
    """

    #: Coast time granted before the brakes: 1.6 s at 90 km/h is ~40 m.
    lead_time_s: float = 1.6
    #: Time for the driver's foot to move, then the car to settle.
    reaction_time_s: float = 0.32
    #: Fraction of the theoretical braking distance the lift must precede.
    brake_margin: float = 1.4
    #: Extra lead per percent of SoC the stint is behind its allowance.
    budget_gain_m_per_pp: float = 8.0
    #: Cap on the budget term, so a deep deficit cannot push the lift a
    #: quarter-lap away from the corner it belongs to.
    budget_cap_m: float = 22.0
    #: A lift closer than this to the corner is a brake, not a lift.
    min_lead_m: float = 22.0
    #: Inside this fraction of the minimum lead there is not enough road left to
    #: lift usefully, so no cue is raised at all rather than a token one.
    cue_floor_fraction: float = 0.75
    #: Beyond this the driver is coasting down a straight with no corner in
    #: sight, which costs lap time for very little energy.
    max_lead_m: float = 120.0
    #: The lift must fit inside the straight that leads to its own corner: never
    #: more than this share of the distance since the previous zone's exit.
    straight_fraction: float = 0.72
    #: Rolling resistance that a coasting car has to overcome, newtons.
    rolling_resistance_n: float = 42.0
    #: Aero drag, newtons per (m/s)^2 at this car's frontal area and Cd.
    aero_drag_n_per_mps2: float = 0.78
    #: Braking deceleration used until this corner has been measured.
    default_decel_m_s2: float = 11.0
    #: Weight of a new lap's measured deceleration.
    decel_alpha: float = 0.35
    #: Lateral grip used to derive apex speed from corner radius.
    lateral_g: float = 1.2
    #: Apex speed used when no radius is in the packet, as a share of entry.
    fallback_apex_fraction: float = 0.45
    #: Below this the car is not racing and no lift is worth asking for. Kept
    #: well under any corner speed so a slow hairpin cannot make the lamp
    #: flicker on a speed threshold.
    min_cue_speed_kmh: float = 15.0
    #: How long the brake keeps the lamp off after the last pressure sample.
    brake_hold_s: float = 0.35
    #: Width of the distance bucket that identifies a corner.
    zone_bucket_m: float = 5.0
    #: First correction after a corner overspends (metres of earlier lift).
    learn_step_m: float = 4.0
    #: Consecutive overspends escalate instead of repeating the same advice.
    learn_escalation: float = 1.35
    learn_max_step_m: float = 12.0
    #: Underspend relaxes an offset at this share of a first correction.
    learn_recovery: float = 0.5
    #: Bound on one corner's learned offset either side of its physical lead.
    max_offset_m: float = 30.0
    #: Energy deviation inside this band is noise, not driver behaviour.
    tolerance_kwh: float = 0.004
    #: On-plan laps before a corner's offset is frozen.
    settle_laps: int = 2


@dataclass(slots=True)
class ZoneProfile:
    """What one braking zone has taught the strategy so far."""

    key: int
    start_m: float
    v_entry_kmh: float
    v_apex_kmh: float
    radius_m: float
    length_m: float
    decel_m_s2: float
    offset_m: float = 0.0
    laps_seen: int = 0
    streak: int = 0
    on_plan_laps: int = 0
    settled: bool = False
    last_delta_kwh: float = 0.0

    def to_state(self) -> dict[str, float | int | bool]:
        return {
            "zoneM": round(self.start_m, 1),
            "entrySpeedKmh": round(self.v_entry_kmh, 1),
            "apexSpeedKmh": round(self.v_apex_kmh, 1),
            "radiusM": round(self.radius_m, 1),
            "lengthM": round(self.length_m, 1),
            "decelMps2": round(self.decel_m_s2, 2),
            "offsetM": round(self.offset_m, 1),
            "deltaKwh": round(self.last_delta_kwh, 4),
            "lapsSeen": self.laps_seen,
            "settled": self.settled,
        }


@dataclass(frozen=True, slots=True)
class LiftPointState:
    """This cycle's answer for the corner ahead."""

    phase: str
    lift: bool
    #: Metres before the braking zone at which the lift opens.
    lead_m: float
    #: Metres until that lift point; negative once it has been passed.
    to_lift_m: float
    #: Absolute lap distance of the braking zone the lead belongs to.
    zone_m: float
    offset_m: float
    laps_learned: int
    settled: bool


@dataclass(slots=True)
class _ActiveZone:
    key: int
    start_m: float
    entry_speed_kmh: float
    energy_at_entry_kwh: float
    allowed_at_entry_kwh: float
    min_speed_kmh: float
    min_radius_m: float
    peak_decel_m_s2: float


class LiftPointModel:
    """Solves the lift point for the next corner and learns each corner's offset."""

    def __init__(self, config: LiftPointConfig | None = None) -> None:
        self._config = config or LiftPointConfig()
        self.reset()

    @property
    def config(self) -> LiftPointConfig:
        return self._config

    def reset(self) -> None:
        self._zones: dict[int, ZoneProfile] = {}
        self._active: _ActiveZone | None = None
        self._armed_key: int | None = None
        self._latched_key: int | None = None
        self._latched_lead_m = 0.0
        self._braked_for_key: int | None = None
        self._brake_hold_until_s = 0.0
        self._zone_key: int | None = None
        self._zone_start_m = 0.0
        self._energy_at_lift_kwh = 0.0
        self._allowed_at_lift_kwh = 0.0
        self._lap_length_m = LAP_LENGTH_M
        self._previous: TelemetrySample | None = None
        self._prev_exit_m: float | None = None
        self._state = LiftPointState(PHASE_PUSH, False, 0.0, 0.0, 0.0, 0.0, 0, False)

    @property
    def state(self) -> LiftPointState:
        return self._state

    def zones(self) -> list[dict[str, float | int | bool]]:
        """Learned corners, ordered by position, for the engineer dashboard."""
        return [
            profile.to_state()
            for profile in sorted(self._zones.values(), key=lambda item: item.start_m)
        ]

    # ------------------------------------------------------------------ update
    def update(
        self,
        *,
        sample: TelemetrySample,
        track: TrackSample,
        budget: BudgetState,
    ) -> LiftPointState:
        self._track_lap_length(sample)

        if track.braking_zone:
            if self._active is None:
                self._enter_zone(sample, track, budget)
            else:
                self._observe_in_zone(sample, track)
        elif self._active is not None:
            self._leave_zone(sample, budget)

        state = self._solve(sample, track, budget)
        self._previous = sample
        self._state = state
        return state

    # ------------------------------------------------------------------ geometry
    def _track_lap_length(self, sample: TelemetrySample) -> None:
        """Estimate the lap length from the data instead of assuming one.

        ``lap_distance_m`` never exceeds the circuit length, so the running
        maximum over a stint is the length. The constant is only the starting
        guess before any lap has been driven.
        """
        if sample.lap_distance_m > self._lap_length_m:
            self._lap_length_m = sample.lap_distance_m
        elif sample.lap_distance_m < 0.25 * self._lap_length_m:
            # The grid data starts a lap at zero; keep the estimate honest when
            # a circuit is shorter than the constant.
            self._lap_length_m = max(self._lap_length_m, sample.lap_distance_m + 1.0)

    def _lap_distance(self, sample: TelemetrySample, distance_m: float) -> float:
        return distance_m % max(1.0, self._lap_length_m)

    def _key(self, distance_m: float) -> int:
        bucket = max(1.0, self._config.zone_bucket_m)
        return int(round(distance_m / bucket))

    def _upcoming_zone(
        self, sample: TelemetrySample, dist_to_brake_m: float, in_zone: bool
    ) -> tuple[int, float]:
        """Committed identity and start distance of the next braking zone."""
        if in_zone and self._active is not None:
            # Inside a zone the car's own distance moves; the zone it belongs to
            # does not.
            return self._active.key, self._active.start_m
        length = max(1.0, self._lap_length_m)
        raw = self._lap_distance(
            sample, sample.lap_distance_m + (0.0 if in_zone else dist_to_brake_m)
        )
        if self._zone_key is None:
            self._zone_key = self._key(raw)
            self._zone_start_m = raw
            return self._zone_key, self._zone_start_m
        gap = raw - self._zone_start_m
        if gap > 0.5 * length:
            gap -= length
        elif gap < -0.5 * length:
            gap += length
        if abs(gap) > max(1.0, self._config.zone_bucket_m):
            # A different zone: the previous one has been passed.
            self._zone_key = self._key(raw)
            self._zone_start_m = raw
        return self._zone_key, self._zone_start_m

    def _enter_zone(
        self, sample: TelemetrySample, track: TrackSample, budget: BudgetState
    ) -> None:
        start = self._lap_distance(sample, sample.lap_distance_m)
        key = self._key(start)
        entry_speed = (
            self._previous.speed_kmh if self._previous is not None else sample.speed_kmh
        )
        self._active = _ActiveZone(
            key=key,
            start_m=start,
            entry_speed_kmh=max(entry_speed, sample.speed_kmh),
            energy_at_entry_kwh=sample.cum_energy_kwh,
            allowed_at_entry_kwh=budget.allowed_energy_kwh,
            min_speed_kmh=max(0.0, sample.speed_kmh),
            min_radius_m=track.corner_radius_m if track.corner_radius_m > 0 else 0.0,
            peak_decel_m_s2=0.0,
        )

    def _observe_in_zone(self, sample: TelemetrySample, track: TrackSample) -> None:
        active = self._active
        assert active is not None
        if sample.speed_kmh > 0:
            active.min_speed_kmh = min(active.min_speed_kmh or sample.speed_kmh, sample.speed_kmh)
        if track.corner_radius_m > 0:
            active.min_radius_m = (
                track.corner_radius_m
                if active.min_radius_m <= 0
                else min(active.min_radius_m, track.corner_radius_m)
            )
        if sample.g_long < 0:
            active.peak_decel_m_s2 = max(active.peak_decel_m_s2, abs(sample.g_long) * 9.81)

    def _leave_zone(self, sample: TelemetrySample, budget: BudgetState) -> None:
        cfg = self._config
        active = self._active
        assert active is not None
        self._active = None

        end = self._lap_distance(sample, sample.lap_distance_m)
        length = (end - active.start_m) % max(1.0, self._lap_length_m)
        self._prev_exit_m = end
        # The brake owns this corner for the rest of the lap: it can never
        # reopen a lift for the zone the driver has just braked through.
        self._braked_for_key = active.key
        profile = self._zones.get(active.key)
        measured_decel = active.peak_decel_m_s2
        if profile is None:
            profile = ZoneProfile(
                key=active.key,
                start_m=active.start_m,
                v_entry_kmh=active.entry_speed_kmh,
                v_apex_kmh=active.min_speed_kmh,
                radius_m=active.min_radius_m,
                length_m=length,
                decel_m_s2=measured_decel if measured_decel > 1.0 else cfg.default_decel_m_s2,
            )
            self._zones[active.key] = profile
        else:
            alpha = clamp(cfg.decel_alpha, 0.0, 1.0)
            profile.v_entry_kmh = max(profile.v_entry_kmh, active.entry_speed_kmh)
            profile.v_apex_kmh = (
                active.min_speed_kmh
                if profile.v_apex_kmh <= 0
                else (1 - alpha) * profile.v_apex_kmh + alpha * active.min_speed_kmh
            )
            if active.min_radius_m > 0:
                profile.radius_m = (
                    active.min_radius_m
                    if profile.radius_m <= 0
                    else (1 - alpha) * profile.radius_m + alpha * active.min_radius_m
                )
            profile.length_m = max(profile.length_m, length)
            if measured_decel > 1.0:
                profile.decel_m_s2 = (
                    (1 - alpha) * profile.decel_m_s2 + alpha * measured_decel
                )
        profile.laps_seen += 1

        # Energy spent from the lift point to the zone exit, against the
        # allowance over the same distance. The lift point is what this module
        # controls, so anything else would learn the wrong lesson.
        armed = self._armed_key == active.key
        energy_start = self._energy_at_lift_kwh if armed else active.energy_at_entry_kwh
        allowed_start = self._allowed_at_lift_kwh if armed else active.allowed_at_entry_kwh
        spent = sample.cum_energy_kwh - energy_start
        allowed = budget.allowed_energy_kwh - allowed_start
        deviation = spent - allowed
        profile.last_delta_kwh = deviation
        self._learn(profile, deviation)
        self._armed_key = None

    # ------------------------------------------------------------------ learning
    def _learn(self, profile: ZoneProfile, deviation_kwh: float) -> None:
        """Move this corner's offset by one gradual step.

        The rule is the one a race engineer uses on the radio: an overspend buys
        a bigger move than an underspend, repeats escalate, and a corner that is
        on plan twice in a row is left alone. Nothing here can jump.
        """
        cfg = self._config
        tolerance = cfg.tolerance_kwh
        if deviation_kwh > tolerance:
            profile.streak += 1
            profile.on_plan_laps = 0
            profile.settled = False
            step = min(
                cfg.learn_max_step_m,
                cfg.learn_step_m * (cfg.learn_escalation ** (profile.streak - 1)),
            )
            profile.offset_m = clamp(
                profile.offset_m + step, -cfg.max_offset_m, cfg.max_offset_m
            )
        elif deviation_kwh < -tolerance:
            profile.streak = 0
            profile.on_plan_laps = 0
            profile.settled = False
            profile.offset_m = clamp(
                profile.offset_m - cfg.learn_step_m * cfg.learn_recovery,
                -cfg.max_offset_m,
                cfg.max_offset_m,
            )
        else:
            profile.streak = 0
            profile.on_plan_laps += 1
            if profile.on_plan_laps >= cfg.settle_laps:
                # Braking is repeatable enough to trust: hold the offset, so a
                # late-braking lap cannot drag a settled corner backwards.
                profile.settled = True

    # ------------------------------------------------------------------ solving
    def _solve(
        self, sample: TelemetrySample, track: TrackSample, budget: BudgetState
    ) -> LiftPointState:
        cfg = self._config
        in_zone = track.braking_zone != 0
        # Brake pressure is noisy at the tenth-of-a-bar level. A 0.7 s hold
        # keeps one brake application from re-lighting the lamp between samples,
        # which is the difference between a cue and a flicker.
        if sample.brake_pct > 1.0:
            self._brake_hold_until_s = max(
                self._brake_hold_until_s, sample.time_s + cfg.brake_hold_s
            )
        braking = sample.brake_pct > 1.0 or sample.time_s < self._brake_hold_until_s
        dist_to_brake = max(0.0, track.dist_to_next_brake_m)

        # The upcoming zone is tracked with hysteresis rather than re-derived
        # from a sum each cycle. `lap_distance_m` and `dist_to_next_brake_m` are
        # independently rounded, so their sum moves by a metre between samples;
        # bucketing that sum directly makes the corner's identity flicker on a
        # bucket edge and the lamp with it.
        key, zone_abs = self._upcoming_zone(sample, dist_to_brake, in_zone)
        profile = self._zones.get(key)

        if in_zone:
            # The brake pedal owns the corner from here: no lift cue can be
            # live inside a braking zone, and nothing can be latched through it.
            self._latched_key = None
            phase = PHASE_BRAKE if braking else PHASE_CORNER
            return LiftPointState(
                phase=phase,
                lift=False,
                lead_m=self._lead_m(sample, track, profile, budget, key, zone_abs),
                to_lift_m=0.0,
                zone_m=zone_abs,
                offset_m=profile.offset_m if profile else 0.0,
                laps_learned=profile.laps_seen if profile else 0,
                settled=bool(profile and profile.settled),
            )

        lead = self._lead_m(sample, track, profile, budget, key, zone_abs)

        # The lead is re-solved every cycle from the current speed, which falls
        # as soon as the driver lifts. Without a latch the cue would chatter on
        # the boundary between "just before" and "just after" the point. Once
        # the point is passed, this corner keeps the lead it was given until the
        # brakes are used or the zone is entered.
        if self._latched_key == key:
            lead = self._latched_lead_m
        to_lift = dist_to_brake - lead

        # A corner the driver has already braked for is done: the lamp must not
        # come back on in the last metres before the zone, which is what made
        # the old cue read push -> lift -> corner instead of lift -> brake.
        if self._braked_for_key is not None and self._braked_for_key != key:
            self._braked_for_key = None

        slow = sample.speed_kmh < cfg.min_cue_speed_kmh
        # Too close to brake usefully: a lift here would only cost the corner.
        too_late = dist_to_brake < cfg.min_lead_m * cfg.cue_floor_fraction

        if braking:
            # The brake closes a corner only when the driver was actually asked
            # to lift for it. A mid-straight dab of brake must not swallow the
            # lift prompt for the next corner.
            if self._latched_key == key:
                self._braked_for_key = key
            self._latched_key = None
            phase = PHASE_BRAKE
        elif self._braked_for_key == key:
            self._latched_key = None
            phase = PHASE_PUSH
        elif to_lift <= 0.0 and dist_to_brake > 0.0 and not slow and not too_late:
            if self._latched_key != key:
                self._latched_key = key
                self._latched_lead_m = lead
            phase = PHASE_LIFT
        else:
            self._latched_key = None
            phase = PHASE_PUSH

        # Arm the energy book exactly when the driver passes the lift point, so
        # the deviation this corner learns is the deviation this lift caused.
        if phase == PHASE_LIFT and self._armed_key != key:
            self._armed_key = key
            self._energy_at_lift_kwh = sample.cum_energy_kwh
            self._allowed_at_lift_kwh = budget.allowed_energy_kwh
        elif phase == PHASE_PUSH and self._armed_key == key:
            self._armed_key = None

        # One light, one meaning: lit exactly while the driver should be off the
        # throttle and before the brakes. The speed gate is part of the phase so
        # the lamp cannot flicker on it.
        lift = phase == PHASE_LIFT
        return LiftPointState(
            phase=phase,
            lift=lift,
            lead_m=lead,
            to_lift_m=to_lift,
            zone_m=zone_abs,
            offset_m=profile.offset_m if profile else 0.0,
            laps_learned=profile.laps_seen if profile else 0,
            settled=bool(profile and profile.settled),
        )

    def _available_straight_m(self, key: int, zone_abs_m: float) -> float | None:
        """Distance from the previous corner's exit to this corner's braking zone.

        A lift belongs before *its* corner. Without this bound a fast corner's
        solved lead can reach back past the corner the driver has just driven,
        which is what puts the lamp on in the middle of a straight.
        """
        length = max(1.0, self._lap_length_m)
        best: float | None = None
        for profile in self._zones.values():
            if profile.key == key:
                continue
            exit_m = profile.start_m + max(0.0, profile.length_m)
            gap = (zone_abs_m - exit_m) % length
            if gap <= 1.0:
                continue
            best = gap if best is None else min(best, gap)
        return best

    def _lead_m(
        self,
        sample: TelemetrySample,
        track: TrackSample,
        profile: ZoneProfile | None,
        budget: BudgetState,
        key: int,
        zone_abs_m: float,
    ) -> float:
        """Where to lift for this corner, in metres before its braking zone.

        Three terms, all physical:

        * rolling plus aero drag give the force a coasting car sheds, so the
          energy this corner owes converts straight into a distance;
        * the braking distance of this corner (from the speed carried into it
          and the apex speed its radius allows) sets how far back the brakes
          start, and the lift has to open before that;
        * the reaction time covers the driver's foot leaving the pedal.

        The result is bounded by the straight that actually exists before the
        corner, so no two corners land in the same place and none of them lands
        in the middle of a straight.
        """
        cfg = self._config
        speed_m_s = max(sample.speed_kmh / 3.6, 0.0)

        if profile is not None and profile.v_apex_kmh > 0:
            apex_m_s = profile.v_apex_kmh / 3.6
            decel = profile.decel_m_s2
        else:
            # First pass through this corner: the packet only carries the
            # geometry under the car, so the apex speed comes from the local
            # radius when there is one, and from the entry speed otherwise.
            radius = track.corner_radius_m if track.corner_radius_m > 8.0 else 0.0
            apex_m_s = (
                min(speed_m_s, (cfg.lateral_g * 9.81 * radius) ** 0.5)
                if radius > 0
                else speed_m_s * cfg.fallback_apex_fraction
            )
            decel = cfg.default_decel_m_s2

        apex_m_s = min(apex_m_s, speed_m_s)
        braking_distance_m = max(
            0.0, (speed_m_s * speed_m_s - apex_m_s * apex_m_s) / (2.0 * max(1.0, decel))
        )

        # Energy this corner should shed: the stint's deficit, shared across the
        # corners the car has actually seen. Converted to distance by the drag
        # force at the speed the driver would coast at.
        corners_known = max(1, len(self._zones))
        share_j = max(0.0, budget.deviation_kwh) / corners_known * 3.6e6
        drag_n = cfg.rolling_resistance_n + cfg.aero_drag_n_per_mps2 * speed_m_s * speed_m_s
        energy_m = share_j / max(40.0, drag_n)

        physical = braking_distance_m * cfg.brake_margin + speed_m_s * cfg.reaction_time_s + energy_m
        physical = clamp(physical, cfg.min_lead_m, cfg.max_lead_m)

        straight_m = self._available_straight_m(key, zone_abs_m)
        if straight_m is None and self._prev_exit_m is not None:
            straight_m = (zone_abs_m - self._prev_exit_m) % max(1.0, self._lap_length_m)
        if straight_m is not None and straight_m > 1.0:
            physical = min(physical, max(cfg.min_lead_m, straight_m * cfg.straight_fraction))

        offset_m = profile.offset_m if profile is not None else 0.0
        # The learned offset is applied outside the physical clamp: clamping it
        # in would make every settled corner read exactly like the bound and
        # hide the learning the driver is meant to feel.
        return clamp(physical + offset_m, 0.4 * cfg.min_lead_m, cfg.max_lead_m)


__all__ = [
    "LiftPointConfig",
    "LiftPointModel",
    "LiftPointState",
    "ZoneProfile",
    "PHASE_BRAKE",
    "PHASE_CORNER",
    "PHASE_LIFT",
    "PHASE_PUSH",
]
