"""Voltage-aware planning.

The rules gate on three numbers, but the strategy used to plan against only two
of them: state of charge and energy. Terminal voltage was monitored (the driver
lamp goes amber near the floor) yet never *projected*, so the coasting plan was
identical whether the pack's internal resistance was nominal or 25 % higher.
Measured through the organiser harness, that is the difference between finishing
at 394.7 V and failing the 392 V cutoff outright.

This module closes that gap:

  * it estimates the pack's internal resistance from the sag actually observed
    (``OCV(SoC) - V_terminal`` divided by the current that caused it), so a pack
    that is hotter or more worn than nominal is measured rather than assumed;
  * it remembers the worst sag over a rolling window, which is the part of the
    future the energy projection cannot see;
  * it projects the *minimum terminal voltage for the rest of the stint* by
    applying that worst sag to the open-circuit voltage at the projected finish
    state of charge, and turns any shortfall against the configured margin into
    an extra "pressure" the planner already understands (percentage points of
    SoC still to be found).

Because the pressure is expressed in the planner's own units, a tight voltage
margin simply lengthens (and, through the learned placement, re-aims) the coast
band. Nothing else in the control chain needs a special case, and the safety
gates stay where they belong: in the physics, not in an override.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

from ..core.constants import (
    LAP_LENGTH_M,
    PACK_CUTOFF_VOLTAGE_V,
    PACK_INTERNAL_RESISTANCE_OHM,
    TARGET_FINISH_SOC_PCT,
    open_circuit_slope,
    open_circuit_voltage,
)
from ..core.types import TelemetrySample
from ..core.vehicle import clamp


@dataclass(frozen=True, slots=True)
class VoltageConfig:
    """Tuning surface for the voltage projection.

    ``margin_v`` is the whole point of this module: the projected minimum
    terminal voltage must stay this far above the 392 V BMS cutoff, not merely
    above it. 8 V is about 2 % of pack voltage and roughly 1.8 % SoC at the
    bottom of the curve, which is a coast band of ~15-20 m per lap: enough to
    absorb the lap-to-lap scatter of a real stint without spending race time on
    margin nobody needs.
    """

    margin_v: float = 10.0
    #: How far ahead the worst observed sag is remembered. One lap is ~50 s;
    #: 60 s therefore covers a full lap of corner phases, including the one
    #: heavy-traction exit that sets the dip.
    sag_window_s: float = 60.0
    #: Current below this is not a load case and its sag is not evidence.
    min_load_current_a: float = 30.0
    #: Terminal voltage below this is a dropout, not a pack reading.
    min_plausible_voltage_v: float = 300.0
    #: Fallbacks while resistance is still being learned.
    nominal_resistance_ohm: float = PACK_INTERNAL_RESISTANCE_OHM
    min_resistance_ohm: float = 0.15
    max_resistance_ohm: float = 2.50
    #: EMA coefficient for the resistance estimate (per 100 ms sample).
    resistance_alpha: float = 0.04
    #: A shortfall beyond this is treated as an emergency, not a trim.
    critical_shortfall_v: float = 12.0
    #: Over-drive on the pressure so the loop settles above the margin instead
    #: of asymptotically at it.
    escalation_gain: float = 1.25
    #: Distance over which the finish-state forecast is treated as noise. The
    #: launch phase burns far more charge per metre than the rest of the lap, so
    #: anything shorter than a full lap says the pack will be empty by lap 12.
    forecast_min_distance_m: float = LAP_LENGTH_M
    #: Equivalent distance of belief in the planned rate when blending the
    #: measured slope, exactly as the energy predictor does.
    forecast_prior_distance_m: float = 3.0 * LAP_LENGTH_M
    #: Largest drop from the *current* state of charge the forecast may assume.
    #: No stint here can spend more than this over 22 laps, and it stops an
    #: early steep slope from inventing a crisis.
    forecast_max_drop_pp: float = 45.0


@dataclass(frozen=True, slots=True)
class VoltageProjection:
    """What the pack is expected to do to the terminal voltage by the flag."""

    ocv_now_v: float
    projected_finish_ocv_v: float
    projected_min_voltage_v: float
    margin_v: float
    sag_v: float
    resistance_ohm: float
    load_current_a: float
    #: SoC points the planner should still find to keep the voltage floor.
    pressure_pp: float
    #: Volts of projected shortfall against (cutoff + margin). Negative = slack.
    shortfall_v: float
    critical: bool


class VoltageModel:
    """Measured pack resistance plus a projected terminal-voltage floor."""

    def __init__(self, config: VoltageConfig | None = None) -> None:
        self._config = config or VoltageConfig()
        self.reset()

    @property
    def config(self) -> VoltageConfig:
        return self._config

    def _forecast_finish_soc(
        self, sample: TelemetrySample, fallback: float | None
    ) -> float:
        """Finish SoC from the measured SoC-per-metre slope."""
        if self._start_soc_pct is None or self._start_distance_m is None:
            return sample.soc_pct
        span_m = sample.total_distance_m - self._start_distance_m
        if span_m < self._config.forecast_min_distance_m:
            # Not enough of the stint observed to forecast anything. Holding the
            # *current* charge is the only honest answer, and it keeps a bad
            # first-lap energy projection from triggering a voltage escalation.
            return sample.soc_pct
        drop_pp = self._start_soc_pct - sample.soc_pct
        measured_rate = max(0.0, drop_pp) / max(1.0, span_m)
        stint_distance_m = max(1.0, sample.total_laps * LAP_LENGTH_M)
        planned_rate = max(0.0, self._start_soc_pct - TARGET_FINISH_SOC_PCT) / stint_distance_m
        weight = span_m / (span_m + self._config.forecast_prior_distance_m)
        rate_pp_per_m = weight * measured_rate + (1.0 - weight) * planned_rate
        remaining_m = max(0.0, stint_distance_m - sample.total_distance_m)
        forecast = sample.soc_pct - rate_pp_per_m * remaining_m
        low = sample.soc_pct - self._config.forecast_max_drop_pp
        return clamp(min(forecast, sample.soc_pct), low, sample.soc_pct)

    def reset(self) -> None:
        self._sags: deque[tuple[float, float]] = deque()
        self._resistance = self._config.nominal_resistance_ohm
        self._last_time_s: float | None = None
        self._peak_current_a = 0.0
        self._worst_voltage_v = float("inf")
        self._load_samples = 0
        self._start_soc_pct: float | None = None
        self._start_distance_m: float | None = None

    def update(self, sample: TelemetrySample) -> None:
        """Fold one packet into the sag history and the resistance estimate."""
        cfg = self._config
        if sample.bus_voltage_v < cfg.min_plausible_voltage_v:
            return
        now_s = sample.time_s
        self._last_time_s = now_s
        if self._start_soc_pct is None:
            self._start_soc_pct = sample.soc_pct
            self._start_distance_m = sample.total_distance_m

        current_a = abs(sample.bus_current_a)
        ocv_v = open_circuit_voltage(sample.soc_pct)
        sag_v = ocv_v - sample.bus_voltage_v

        self._worst_voltage_v = min(self._worst_voltage_v, sample.bus_voltage_v)
        if current_a >= cfg.min_load_current_a and sag_v > 0.0:
            self._load_samples += 1
            self._peak_current_a = max(self._peak_current_a * 0.995, current_a)
            self._sags.append((now_s, sag_v))
            # Resistance from this single load case, smoothed: the sag includes
            # transient terms, so one sample is a bound, not a measurement.
            observed_r = clamp(
                sag_v / current_a,
                cfg.min_resistance_ohm,
                cfg.max_resistance_ohm,
            )
            self._resistance += cfg.resistance_alpha * (observed_r - self._resistance)

        horizon_s = max(0.0, now_s - cfg.sag_window_s)
        while self._sags and self._sags[0][0] < horizon_s:
            self._sags.popleft()

    def project(
        self,
        sample: TelemetrySample,
        projected_finish_soc_pct: float | None = None,
    ) -> VoltageProjection:
        """Project the minimum terminal voltage for the rest of the stint.

        ``projected_finish_soc_pct`` is accepted for callers that already have
        one, but the model prefers its own forecast: a distance-normalised slope
        measured from the car cannot be talked into a -11 % finish by the launch
        phase swallowing energy at zero distance, which is what an
        energy-per-metre extrapolation does in the first laps.
        """
        cfg = self._config
        projected_finish_soc_pct = self._forecast_finish_soc(sample, projected_finish_soc_pct)
        worst_sag_v = max((sag for _, sag in self._sags), default=0.0)
        # The projection is open-circuit voltage at the finish minus the worst
        # sag actually observed under load. It deliberately does *not* pin itself
        # to the lowest voltage seen so far: a launch dip at 90 % SoC is not
        # evidence about the terminal voltage at 10 % SoC, and using it as a
        # floor made every stint look voltage-critical in its first lap.
        projected_min_v = open_circuit_voltage(projected_finish_soc_pct) - worst_sag_v
        margin_v = projected_min_v - PACK_CUTOFF_VOLTAGE_V
        shortfall_v = cfg.margin_v - margin_v

        pressure_pp = 0.0
        if shortfall_v > 0.0:
            # Convert volts into SoC points with the local slope of the pack
            # curve: near the bottom of the curve 1 pp is worth ~3 V, higher up
            # nearly 2 V, so a fixed V-per-point conversion would badly
            # mis-price the same shortfall at different states of charge.
            slope_v_per_pp = open_circuit_slope(projected_finish_soc_pct)
            pressure_pp = (shortfall_v / slope_v_per_pp) * cfg.escalation_gain

        return VoltageProjection(
            ocv_now_v=open_circuit_voltage(sample.soc_pct),
            projected_finish_ocv_v=open_circuit_voltage(projected_finish_soc_pct),
            projected_min_voltage_v=projected_min_v,
            margin_v=margin_v,
            sag_v=worst_sag_v,
            resistance_ohm=self._resistance,
            load_current_a=self._peak_current_a,
            pressure_pp=clamp(pressure_pp, 0.0, 20.0),
            shortfall_v=shortfall_v,
            critical=shortfall_v >= cfg.critical_shortfall_v,
        )
