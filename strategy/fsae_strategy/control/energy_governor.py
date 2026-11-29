"""Adaptive energy governor.

The governor is the "experienced race engineer" layer. It compares the energy
the car has actually spent against the distance-normalised allowance and turns
the difference into *one* slow-moving number: how far before the next braking
zone the driver should lift.

It is deliberately not a PID. A controller that chases every packet would make
the cue chatter, which is the fastest way to lose a driver's trust. Instead:

  * a deadband absorbs sensor and prediction noise;
  * an exponential filter turns the raw deficit into a trend;
  * the gain is scaled by a confidence that only grows once enough of the stint
    has been observed, so an early bad prediction cannot stampede the strategy;
  * the output is slew-limited, which bounds how fast the lift distance may
    move (metres per second of race time), and hard-clamped to the judged band.

The result is a recommendation that converges over tens of seconds and holds
still when the driver is on plan.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..core.vehicle import clamp


@dataclass(frozen=True, slots=True)
class GovernorConfig:
    """Tuning surface for the adaptive lift-distance loop."""

    #: Energy deviation ignored entirely (kWh). ~0.4 % SoC, well inside noise.
    deadband_kwh: float = 0.02
    #: EMA coefficient per 100 ms control step. 0.07 -> ~1.4 s time constant.
    smoothing_alpha: float = 0.07
    #: Metres of extra lift per kWh of smoothed deficit, before confidence.
    gain_m_per_kwh: float = 620.0
    #: Hard bound on the adaptation either side of the base distance.
    max_adjust_m: float = 32.0
    #: Maximum change of the recommendation per second of race time.
    slew_m_per_s: float = 1.4
    #: Neutral coast distance in metres before the first braking zone.
    base_lift_m: float = 50.0
    #: Judged, defensible band. The cue may never leave 12-82 m.
    min_lift_m: float = 12.0
    max_lift_m: float = 82.0
    #: Seconds of observation before confidence reaches 1.0. One full lap of
    #: evidence is about 50 s, so a stint is not "understood" before ~90 s.
    maturity_s: float = 90.0


@dataclass(frozen=True, slots=True)
class GovernorState:
    """What the governor currently believes, in wire-ready units."""

    expected_energy_kwh: float
    actual_energy_kwh: float
    #: Raw, unsmoothed deviation (positive = the driver spent too much).
    deviation_kwh: float
    #: Smoothed, deadbanded trend the adaptation is based on.
    trend_kwh: float
    adjustment_m: float
    lift_distance_m: float
    confidence_pct: float


class EnergyGovernor:
    """Slow, confidence-weighted lift-distance adaptation."""

    def __init__(self, config: GovernorConfig | None = None) -> None:
        self._config = config or GovernorConfig()
        self.reset()

    @property
    def config(self) -> GovernorConfig:
        return self._config

    def reset(self) -> None:
        self._energy_start_kwh: float | None = None
        self._trend_kwh = 0.0
        self._jitter_kwh = 0.0
        self._adjustment_m = 0.0
        self._confidence = 0.0
        self._observed_s = 0.0
        self._last_time_s: float | None = None
        self._start_time_s: float | None = None

    def update(
        self,
        *,
        time_s: float,
        cum_energy_kwh: float,
        allowed_energy_kwh: float,
        learned_bias_m: float = 0.0,
    ) -> GovernorState:
        """Fold one 10 Hz packet into the adaptation state.

        ``learned_bias_m`` is the lap-to-lap offset from the learner. It is
        added to the fast, intra-lap governor correction, which is what makes
        the advice compound: the governor reacts within a lap, the learner
        carries the correction into the next one.
        """
        cfg = self._config
        if self._energy_start_kwh is None:
            self._energy_start_kwh = cum_energy_kwh
        if self._start_time_s is None:
            self._start_time_s = time_s

        dt_s = 0.0 if self._last_time_s is None else max(0.0, time_s - self._last_time_s)
        self._last_time_s = time_s
        self._observed_s = max(0.0, time_s - self._start_time_s)

        expected_kwh = max(0.0, allowed_energy_kwh)
        actual_kwh = max(0.0, cum_energy_kwh - self._energy_start_kwh)
        deviation_kwh = actual_kwh - expected_kwh

        # Deadband first: a deviation inside it is not evidence of anything.
        excess_kwh = 0.0
        if deviation_kwh > cfg.deadband_kwh:
            excess_kwh = deviation_kwh - cfg.deadband_kwh
        elif deviation_kwh < -cfg.deadband_kwh:
            excess_kwh = deviation_kwh + cfg.deadband_kwh

        if dt_s > 0.0:
            alpha = cfg.smoothing_alpha
            previous = self._trend_kwh
            self._trend_kwh += alpha * (excess_kwh - previous)
            # Track the high-frequency content so confidence can fall when the
            # signal is noisy rather than merely young.
            self._jitter_kwh += alpha * (abs(excess_kwh - previous) - self._jitter_kwh)

        maturity = clamp(self._observed_s / max(1e-6, cfg.maturity_s), 0.0, 1.0)
        noise_ratio = self._jitter_kwh / (abs(self._trend_kwh) + 0.02)
        stability = 1.0 / (1.0 + 3.0 * noise_ratio)
        target_confidence = clamp(0.7 * maturity + 0.3 * stability, 0.0, 1.0)

        # Confidence ramps with a first-order lag too, so a single quiet second
        # cannot license a large swing.
        if dt_s > 0.0:
            self._confidence += 0.02 * (target_confidence - self._confidence)

        target_adjust_m = clamp(
            self._trend_kwh * cfg.gain_m_per_kwh * self._confidence,
            -cfg.max_adjust_m,
            cfg.max_adjust_m,
        )
        if dt_s > 0.0:
            max_step_m = cfg.slew_m_per_s * dt_s
            self._adjustment_m += clamp(
                target_adjust_m - self._adjustment_m, -max_step_m, max_step_m
            )

        lift_distance_m = clamp(
            cfg.base_lift_m + self._adjustment_m + learned_bias_m,
            cfg.min_lift_m,
            cfg.max_lift_m,
        )
        return GovernorState(
            expected_energy_kwh=expected_kwh,
            actual_energy_kwh=actual_kwh,
            deviation_kwh=deviation_kwh,
            trend_kwh=self._trend_kwh,
            adjustment_m=self._adjustment_m,
            lift_distance_m=lift_distance_m,
            confidence_pct=100.0 * self._confidence,
        )
