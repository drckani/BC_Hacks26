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
| GREEN, solid | Push, everything on strategy | 0.0 | none |
| YELLOW, breathing | Lift and coast | 0.55 | 2.4 s |
| RED, breathing | Energy critical | 0.90 | 1.6 s |

The UI only reads `cue`, `severity` and `pulse_period_s`. It never decides
urgency itself.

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
| `critical_soc_pct` | 6.0 | red state |
| `critical_voltage_v` | 405 | red state (13 V above cutoff) |

## Measured behaviour

On the reference synthetic stints (`datasets/`, generated from the brief's
energy totals), the unmanaged flat-out run finishes at **5.5 %** with lift duty
17 % and about 130 cue activations, against a 0.3 % finish for the unmanaged
baseline. The time-optimal dataset lands at **5.8 %**; the lift-and-coast and
noisy datasets need no cue at all because their projections stay above target.
Exact numbers move with the dataset, because the strategy is a closed loop.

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
