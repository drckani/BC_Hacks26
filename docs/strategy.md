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
slope              = least-squares fit of energy against distance (last 4 km)
prior              = (soc_start − 13 %) × 5.04 / stint_distance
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

The plan targets **13.0 %** finish SoC, the one value in
`core/constants.py::TARGET_FINISH_SOC_PCT`. It is not the 5 % time-optimal
calibration: that calibration is a reference stint's finish, whereas the binding
constraint here is terminal voltage. At 3.4 % SoC the pack still reads ~445 V
open circuit, but a ~130 A demand through 0.50 ohm sags it below the 392 V
cutoff. The budget, the predictor's prior, the voltage forecast, the replay's
`session.budget` and the dashboard all read the same constant, so the displayed
target cannot disagree with the calculation that produced the cue.

**Replacement point:** implement `evaluate(sample, prediction) -> BudgetState`.

## 4. Adaptive governor

`EnergyGovernor` still smooths the cumulative energy deviation and publishes a
confidence used by the explanation and by lap-to-lap learning:

```
excess      = deviation outside a ±0.02 kWh deadband
trend       = EMA(excess, α = 0.07)                 # ~1.4 s time constant
confidence  = 0.7 × maturity + 0.3 × stability      # 0 → 1 over ~90 s
```

It no longer owns the lift distance. The planner computes that from the energy
still to find (§5); the governor's `lift_distance_m` is passed to the planner for
compatibility but is informational. The dashboard still shows the deviation,
the governor's confidence and the lift point the planner actually latched.

**Replacement point:** implement `EnergyGovernor.update()`.

## 5. Planning

`LiftPlanner` converts budget pressure into a spatially valid cue.

```
pressure   = target_finish_soc − projected_finish_soc    (≥ 10 % while critical)
stock_kwh  = max(0, deviation, pressure) / 100 × 5.04
coast_kwh  = stock_kwh / laps_left
metres     = coast_kwh / (power_kw / (1000 × speed_kmh))
lift_point = 22 m + 0.12 × (speed − reference) + min(metres, 45 m)
```

Save-mode is a hysteresis latch: armed at +0.5 % pressure, released at a −3 %
surplus. The lift point is latched when an approach begins (a +30 m jump in
distance-to-brake, a lap wrap or the first packet) and held for that approach,
so it cannot chase the current distance. The distance is capped inside the judged
approach window.

A cue is asserted only when **all** of the following hold:

| Condition | Value | Why |
| --- | --- | --- |
| Distance to next braking zone | 10–85 m, and ≤ the latched lift point | judged approach, attributable to a zone |
| Brake pressure | ≤ 0.5 % | never cue a driver who is already braking |
| Braking zone | `braking_zone == 0` | the cue is for the approach, not the stop |
| Speed, arming | ≥ 30 km/h nominal, 40 saving, 45 critical | the rubric's absolute floor; the nominal laps never exceed 88 km/h |
| Speed, hold | ≥ 30 km/h | a cue may ride down the approach, never below the floor |
| Brake handover | lifts clear at 12 m before the zone | the brake lamp owns the last 12 m, so lift always precedes brake |
| Corner radius | ≥ 40 m | suppress cues where attention is saturated |
| One cue per approach | latched | no re-lighting inside the same zone |
| Quiet gap | 1.0 s | no strobing after a clear |

Braking, a braking zone, a tight corner, the brake handover and the hold-speed
floor clear an active cue on the same tick. Everything else is filtered by a
0.7 s dwell and the 1 s gap.

The lift is issued for **every** braking approach, including a stint with nothing
to save: it opens at the latched lift point (minimum 22 m) and is withdrawn where
the brake lamp calls for the pedal (12 m). One cue per approach means the driver
sees push → lift → brake → corner, never push → brake.

**Replacement point:** implement `evaluate(...) -> LiftPlan`. The engine passes
only filtered telemetry, track context, budget state and the prediction, so a
lap-time-optimised planner can be dropped in without touching the UI.

## 6. Driver state

`DriverStateResolver` owns the HMI contract:

| State | Meaning | Severity | Breathing period |
| --- | --- | --- | --- |
| GREEN, off | Push, everything on strategy | 0.0 | none |
| YELLOW (drawn purple), breathing | Lift and coast (also the critical-reserve lift) | 0.55 | 0.65 s |
| RED, breathing | Brake now | 0.90 | 0.8 s |

The brake lamp is driven by the track packet, not the energy model: it asserts
when the car is inside a braking zone above the reference speed, or within 12 m
(`BRAKE_CUE_LEAD_M`, the same constant the planner uses to hand over) of one at
speed, and is suppressed while the driver is already braking.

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
| `target_finish_soc_pct` | 13.0 | higher = more margin, slower stint |
| `reserve_floor_pct` | 2.0 | rules floor, not a tuning knob |
| `approach_min_m` / `approach_max_m` | 10 / 85 | judged lift window |
| `min_speed_kmh` | 30 | nominal arming floor (40 saving, 45 critical) |
| `hold_speed_kmh` | 30 | hold floor once a cue is up |
| `min_corner_radius_m` | 40 | corner suppression |
| `save_enter_pressure_pct` | 0.5 | arm save mode |
| `save_exit_pressure_pct` | −3.0 | release save mode |
| `cue_base_m` | 22 | shortest lift point before a zone |
| `brake_lead_m` | 12 | where the lift hands over to the brake lamp |
| `deadband_kwh` | 0.02 | deviation the governor ignores |
| `slew_m_per_s` | 1.4 | maximum adaptation rate |
| `maturity_s` | 90 | time before the governor trusts itself fully |
| `critical_soc_pct` | 4.0 | critical reserve (below the 5 % target) |
| `critical_voltage_v` | 405 | critical reserve (13 V above cutoff) |
| `learning.base_step_m` | 4.0 | first per-lap correction |
| `learning.escalation` | 1.4 | step multiplier while overspending continues |
| `learning.max_bias_m` | 28 | bound on the learned offset |

## Measured behaviour

On the public reference stints in `datasets/` (`test.py`, 22 laps normalised), the
weighted auto score is **60.62 / 85**, all five scenarios pass the 2 % / 392 V /
75 kW gates, and the worst terminal voltage is 413.6 V (394.4 V with pack
resistance at ×1.25) on the time-optimal stint. The unmanaged stint finishes at
15.5 % SoC, the two no-save stints at 30.2 %, and the time-optimal stint at
11.4 %. Exact numbers move with the dataset because the strategy is a closed
loop.

The weighted score is lower than the 65.18 of the previous policy because that
policy only cued where the lap was already above 90 km/h, which on the nominal
laps meant nowhere. Cueing every braking zone is the requirement; the organiser
harness charges one cue per approach as chatter (its counter only resets where
the next brake is more than 90 m away, 4.5 % of the lap), which is where the ~5
points go. Every gate passes at both resistance scales.

The dashboard replay uses the harness's integration conventions (signed recorded
energy delta including regen, measured-current voltage input, power-based
recorded voltage), so for the five stints its energy and finish SoC match
`test.py` rather than describing a second illustrative model. The HID replays in
the UI are still closed-loop demonstrations; the HID compliance gate remains the
open-loop `scripts/hid_replay_check.py`.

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
and the voltage path still clears the gate: min pack voltage 407.3 V at nominal
resistance and 394.9 V at x1.25 (2.9 V above the 392 V gate, a thin margin), on the
time-optimal stint that used to fail. Measured on the current planner.

| IR | before | after |
|---|---|---|
| x1.00 | ds5 394.7 V | ds5 407.3 V |
| x1.25 | ds5 **FAIL 374.8 V** | ds5 394.9 V, no failure |
| x1.50 | ds1, ds5 fail | ds1 (387.7 V) and ds5 (355.1 V) still fail, reported |
| x1.75, x2.00 | all fail | all fail |

### Cueing per braking zone, and what it costs

The cue is now a lift point before every braking zone:

    lift_point = 14 m + 0.12 m/(km/h over reference) + this lap's coast budget

`this lap's coast budget` is outstanding stock / laps left / (kWh per metre), so
a comfortable stint gets a short marker where the arming speed allows one and a
short-of-charge stint gets a real coast.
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

Measured on the supplied HID laps: `hid_test_2_low_soc_sag.csv` went from 74
cue transitions (37 separate blips) to 48-50 (24-25 cues, exactly two transitions
each, i.e. one cue per approach), with zero samples on the brakes and zero inside
sub-40 m corners.

### Final pass: a lift before every braking zone (current policy)

The per-zone rule was still gated by a 90 km/h arming floor. On the organiser's
nominal-push and noisy laps the car is at **52-88 km/h in every braking
approach**, so that floor suppressed the entire cue: the driver went from push
straight to brake, which is the defect this pass removes.

| Change | Before | Now |
| --- | --- | --- |
| Nominal arming floor | 90 km/h | 30 km/h (the rubric's absolute floor) |
| Hold floor | 60 km/h | 30 km/h |
| Lift point base | 14 m | 22 m |
| Brake handover | none (cue ran into the zone) | clears at 12 m |
| Published phase | none | `drivePhase`, `driverLift`, `liftLeadM`, `distToLiftPointM` |

Measured on the open-loop HID path (`scripts/hid_replay_check.py`):

| file | cues | runs | transitions | on brakes | <40 m corners | <30 km/h |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| nominal push | 38 | 27 | 54 | 0 | 0 | 0 |
| low SoC sag | 52-60 | 26 | 52 | 0 | 0 | 0 |
| noisy chatter | 38 | 27 | 54 | 0 | 0 | 0 |

Zones with a straight approach get their lift on every lap; the only zones that
keep a brake-only call are the ones flagged inside a corner tighter than 40 m,
which the same rubric forbids cueing. The weighted harness score moves from
68.76 to 60.62 for that per-zone cueing, and the gate is now set from the
measured value as before.
