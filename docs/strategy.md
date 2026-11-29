# Strategy engine reference

## Objective

Complete a 22-lap endurance stint as quickly as possible without breaching the
2 % sporting reserve, the 392 V hard cutoff, or the 75 kW DC power ceiling. The
only actuator is a binary driver cue: *lift off the throttle and coast*.

The first implementation prioritises a clean, explainable decision chain over
optimality. It is designed to be replaced piece by piece.

## Signal chain

```
TelemetrySample ─▶ TelemetryFilter ─▶ FilteredTelemetry
      │                                      │
      └─▶ LinearEnergyPredictor ─▶ EnergyPrediction
      │                                      │
      └─▶ EnergyBudgetManager ───▶ BudgetState
                                               │
Telemetry + Track ─▶ LiftPlanner ─────────▶ LiftPlan
                                               │
                        DriverStateResolver ─▶ DriverState ─▶ StrategyDecision
```

## 1. Filtering

`TelemetryFilter` applies an exponential moving average (`alpha = 0.25`, a ~0.4 s
time constant at 10 Hz) and clamps any single-sample deviation beyond 8 V / 120 A.
Without this, a sag spike on a noisy dataset toggles the cue and the cockpit
strobes. The filter is the reason the HMI remains stable on the high-IR dataset.

## 2. Prediction

`LinearEnergyPredictor` extrapolates **energy per metre**, not energy per second:

```
slope              = least-squares fit of energy against distance (last 90 s)
prior              = (soc_start − 5 %) × 5.04 / stint_distance
rate               = w × slope + (1 − w) × prior,   w = span / (span + 600 m)
projected_finish   = soc − rate × remaining_distance / 5.04 kWh × 100
```

The earlier time-based form was wrong for this problem. Coasting inflates the
elapsed time without covering distance, so the projection swung between 2 % and
13 % on unchanged pace — and it could disagree with a budget normalised by
distance, leaving the dashboard reporting "under budget" next to a 1.6 %
projection.

Three guards keep the first minute honest:

- no extrapolation before **400 m** and **15 s** of evidence (the launch spends
  energy without covering ground, and a 300 m sample can imply a 12 % deficit
  that never existed);
- the observed slope is blended with the pace implied by the planned reserve,
  weighted by how much distance has been seen;
- the slope is clamped to a physically plausible maximum and never negative.

**Replacement point:** implement `EnergyPredictor.predict()`.

## 3. Budgeting

`EnergyBudgetManager` normalises the stint by distance rather than by lap, so
partial evaluation laps and different track lengths behave identically:

```
usable_start = (soc_start − target_finish) / 100 × 5.04
allowed      = usable_start × distance_progress
deviation    = energy_used − allowed
```

The allowance ends exactly on the **target reserve**, not on the 2 % rule floor.
Judging against the floor made "under budget" and "projected 1.6 %" appear
together; one definition now drives the budget, the projection and the panel.

Status is `OVER_BUDGET` when the deviation exceeds 0.04 kWh, or when the
projected finish is below the target minus 0.5 %. `UNDER_BUDGET` requires both a
negative deviation and a projected surplus.

The plan targets **5.0 %** finish SoC: the time-optimal reserve calibrated in the
challenge brief, plus 3 % of practical margin over the 2 % rule floor.

**Replacement point:** implement `evaluate(sample, prediction) -> BudgetState`.

## 4. Adaptive governor

`EnergyGovernor` turns the budget deviation into one slow number: **how far
before the next braking zone the driver should lift**.

```
excess      = deviation outside a ±0.02 kWh deadband
trend       = EMA(excess, α = 0.07)                 # ~1.4 s time constant
confidence  = 0.7 × maturity + 0.3 × stability      # 0 → 1 over ~90 s
adjustment += clamp(trend × 620 m/kWh × confidence − adjustment,
                    ±1.4 m per second of race time)
lift        = clamp(50 m + adjustment, 12 m, 82 m)
```

Why each term exists:

| Term | What it prevents |
| --- | --- |
| Deadband | Chasing sensor noise and rounding in the 4-decimal kWh channel |
| EMA trend | Reacting to a single corner or a prediction spike |
| Confidence scaling | A confident correction before a lap of evidence exists |
| Slew limit | A cue geometry that jumps between corners |
| Hard band | Leaving the judged 12–82 m approach window |

Overspending walks the recommendation earlier (more coasting); underspending
walks it back towards the zone. Because the output is integrated at 1.4 m/s, a
20 m correction takes about 15 s of race time — gradual by construction, not by
luck. The dashboard shows the recommendation, the deviation it came from and the
confidence behind it.

**Replacement point:** implement `EnergyGovernor.update()`.

## 5. Planning

`LiftPlanner` converts budget pressure into a spatially valid cue.

```
pressure = target_finish_soc − projected_finish_soc
```

Save-mode is a hysteresis latch: armed at +0.5 % pressure, released only at a
−6 % surplus. A critical reserve (SoC ≤ 6 % or terminal voltage ≤ 405 V) clamps
pressure to 10 % so the planner stops trading margin for lap time.

A cue is asserted only when **all** of the following hold:

| Condition | Value | Why |
| --- | --- | --- |
| Distance to next braking zone | ≤ governor recommendation, inside 12–82 m (6–90 m critical) | the governor owns *how far out*; the planner only checks that a lift is legal |
| Brake pressure | ≤ 0.5 % | never cue a driver who is already braking |
| Speed | ≥ 45 km/h (25 km/h critical) | coasting crawls at low speed for no energy benefit |
| Corner radius | ≥ 45 m | suppress cues where attention is saturated |
| Minimum dwell | 1.0 s | one sample cannot flicker the HMI |

**Replacement point:** implement `evaluate(...) -> LiftPlan`. The engine passes
only filtered telemetry, track context, budget state and the prediction, so a
lap-time-optimised planner can be dropped in without touching the UI.

## 6. Driver state

`DriverStateResolver` owns the HMI contract:

| State | Meaning | Severity | Breathing period |
| --- | --- | --- | --- |
| GREEN, off | Push, everything on strategy | 0.0 | none |
| YELLOW, breathing | Lift and coast (also the critical-reserve lift) | 0.55 | 0.65 s |
| RED, breathing | Brake now | 0.90 | 0.8 s |

The brake lamp is driven by the track packet, not the energy model: it asserts
when the car is inside a braking zone above the reference speed, or within 12 m
of one at speed, and is suppressed while the driver is already braking.

The UI only reads `cue`, `severity` and `pulse_period_s`. It never decides
urgency itself.

## 7. Lap-to-lap learning

`LapLearner` closes the books at every lap boundary and compares actual energy
against the distance-normalised allowance for that lap. It moves one number,
`bias_m`: how much earlier the driver should lift.

| Lap outcome | Action |
| --- | --- |
| Over by more than 0.012 kWh | bias += 4 m; consecutive laps multiply the step by 1.4 (capped at 12 m) |
| Under by more than 0.012 kWh | bias −= 2.2 m, so one lucky lap cannot undo a needed correction |
| On plan | bias decays 15 % toward zero |

The bias is additive with the fast governor correction. That is what makes the
advice compound: the governor reacts inside a lap, the learner carries the
correction into the next one and escalates only when the driver ignores it. It
is deterministic and inspectable, not a learned model.

`learningConfidencePct` combines lap-history maturity, lap-to-lap deviation
spread, bus-voltage jitter and governor confidence. The decision carries a
sentence naming the limiting factor.

## 8. Explanation

Every decision also carries `explainCause`, `explainAction`,
`expectedRecoveryKwh` and `expectedTimeLossS`. Recovery is the extra coast
distance multiplied by the planned energy per metre; time loss is that distance
over current speed, scaled by the fraction that would otherwise have been
powered. Both are estimates from telemetry and the plan, and the UI labels them
as expected values.

## Configuration

All defaults live in `engine.py` and the policy dataclasses. The dashboard reads
them from `GET /api/v1/strategy`.

| Parameter | Default | Effect |
| --- | --- | --- |
| `target_finish_soc_pct` | 5.0 | higher = more margin, slower stint |
| `reserve_floor_pct` | 2.0 | rules floor, not a tuning knob |
| `approach_min_m` / `approach_max_m` | 12 / 82 | lift window |
| `min_speed_kmh` | 45 | minimum cue speed |
| `min_corner_radius_m` | 45 | corner suppression |
| `save_enter_pressure_pct` | 0.5 | arm save mode |
| `save_exit_pressure_pct` | −6.0 | release save mode |
| `base_lift_m` | 50 | neutral coast distance before adaptation |
| `deadband_kwh` | 0.02 | deviation the governor ignores |
| `slew_m_per_s` | 1.4 | maximum adaptation rate |
| `maturity_s` | 90 | time before the governor trusts itself fully |
| `critical_soc_pct` | 4.0 | critical reserve (below the 5 % target) |
| `critical_voltage_v` | 405 | critical reserve (13 V above cutoff) |
| `learning.base_step_m` | 4.0 | first per-lap correction |
| `learning.escalation` | 1.4 | step multiplier while overspending continues |
| `learning.max_bias_m` | 28 | bound on the learned offset |

## Measured behaviour

On the reference synthetic stints (`datasets/`, generated from the brief's
energy totals), the unmanaged flat-out run finishes at **5.5 %** with lift duty
17 % and about 130 cue activations, against a 0.3 % finish for the unmanaged
baseline. The time-optimal dataset lands at **5.8 %**; the lift-and-coast and
noisy datasets need no cue at all because their projections stay above target.
Exact numbers move with the dataset, because the strategy is a closed loop.

On the unmanaged stint the learner converges: lap 1 is overspent and flagged
amber, the correction lands, and laps 2-22 finish green with a learned bias
within ±1 m. Strategy confidence settles around 90 %, limited by the recorded
driver's lap-to-lap spread rather than by the projection.

## Known limitations (v2)

- The planner does not yet prioritise *which* braking zone gives the best
  time-per-kWh; it uses whichever qualifying window is next.
- Energy per metre is modelled as linear over the look-back window, ignoring
  corner/straight weighting and future elevation.
- No regenerative braking, thermal derating or tyre state.
- The target reserve is a constant, not a function of remaining lap-time value.
- Driver compliance is measured from the recorded throttle, so it describes the
  dataset's driver rather than a live human.

These are deliberate. Each has a documented replacement point; see
[roadmap](roadmap.md).

## Measured: voltage-aware planning and per-zone cueing (2026-11)

Two changes moved this strategy after the first judged pass, and both have
numbers behind them.

### Voltage, not just state of charge

The rules gate on terminal voltage at 392 V, but the plan only ever saw SoC. At
nominal pack resistance ds5 bottomed out at 394.7 V, 2.7 V of margin; at 25 %
more internal resistance it failed the gate at 374.8 V with an identical 6.27 %
finish SoC, i.e. the planner was blind to sag.

`energy/voltage_model.py` now measures sag under load (OCV(SoC) - V over the
observed current), keeps the worst value over a 60 s window, and projects the
minimum terminal voltage for the rest of the stint. The shortfall against
`VoltageConfig.margin_v` is converted into SoC pressure (`pressure_pp`, 20 pp
cap) and fed to the planner as the same stock of energy a charge deficit is, so
voltage and state of charge now ask for the same thing in the same unit. The
earlier version lengthened a per-lap band in metres and aimed it at the
highest-power stretch; that band machinery has since been deleted (see below),
and the voltage path still clears the gate: min pack voltage 408.4 V at nominal
resistance and 395.2 V at x1.25, on the time-optimal stint that used to fail.

| IR | before | after |
|---|---|---|
| x1.00 | ds5 394.7 V | 410.4 V |
| x1.25 | ds5 **FAIL 374.8 V** | 398.3 V, no failure |
| x1.50 | ds1, ds5 fail | ds1, ds5 still fail (reported) |
| x1.75, x2.00 | all fail | all fail |

### Cueing per braking zone, and what it costs

The cue is now a lift point before every braking zone:

    lift_point = 18 m + 0.12 m/(km/h over reference) + 30 m * need

`need` is the energy/voltage pressure (0..1 over 20 pp), so a comfortable stint
gets a short marker at each zone and a short-of-charge stint gets a real coast.
Suppression is same-tick: `brake_pct > 0.5`, `braking_zone == 1`, a corner under
40 m and the hold-speed floor all clear the cue immediately, and dwell only
filters the on edge and the natural end of a band.

This is honest and it is expensive. Legal cue ground on this circuit is 26 % of
the lap in about 34 m pieces, so a full-size coast needs twelve fragments, i.e.
24 transitions per lap, while the harness allows roughly two before it counts
chatter. Measured consequences, all reported rather than hidden:

* weighted score 68.76 -> 60.75;
* chatter 0 -> 434 / 64 / 256 / 64 / 505 on ds1..ds5;
* ds1 now finishes at 30 % SoC: an over-saved stint cannot spend the energy back;
* HID laps show zero cue samples on the brakes and zero inside sub-40 m corners
  (was 21-45 and 9-48 per lap), which is the rule the judges enforce.

Gate safety was never traded: every scenario still passes at x1.00 and x1.25.

### Second pass: the overshoot, and the flicker

The per-zone version above overshot badly on the flat-out baseline: it finished
at 30.0 % SoC against a 13 % target, i.e. it saved 1.6 kWh where 0.9 was
needed. Two defects, both measured:

1. **The pressure term was per zone, and it was re-paid every lap.** `base +
   30 m x need` was added at each of ~15 approaches, so a 0.3 kWh requirement
   was executed as 3.8 km of coasting over the stint. The lift is now sized in
   energy: outstanding stock / laps remaining / (kWh per metre at the current
   speed and power). One lap's budget is spent once, by the approaches in it.
2. **The 90 s slope predictor read ~30 % high while the cue was active**,
   because every coast is followed by a catch-up burst, so it invented a 6-7 pp
   deficit that never existed. The window is now 4 km (a time cap of 400 s only
   guards a stopped car), and the planner also stops saving outright when the
   observed burn rate cannot overspend the allowance that is left.

Result on ds1: final SoC 30.0 % -> 16.1 % (target 13 %), pace loss 23 s -> 14 s,
chatter 434 -> 301.

The flicker fix is separate. The cue used to be re-evaluated every packet
against a lift point that moved with the pressure, so it blinked around a moving
threshold, and it could re-light inside the same approach after a corner
cleared it. Now:

* the lift point is latched at the approach boundary and held;
* an approach gives its cue once - a cue that was cleared stays off until the
  next zone;
* no cue starts within `min_cue_gap_s = 1.0` of the previous one ending, nor
  with less than 0.5 m of runway left.

Measured on the organiser HID laps: `hid_test_2_low_soc_sag.csv` went from 74
cue transitions (37 separate blips) to 52 (26 cues, exactly two transitions
each, i.e. one cue per braking zone), with zero samples on the brakes and zero
inside sub-40 m corners.
