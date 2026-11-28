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

`LinearEnergyPredictor` fits a least-squares slope to the last 45 s of cumulative
energy and extrapolates over the remaining distance:

```
remaining_distance = total_laps × 993.85 − total_distance
remaining_time     = remaining_distance / mean_speed
projected_finish   = soc − rate × remaining_time / 5.04 kWh × 100
```

Using the driver's own mean speed makes the projection absorb the effect of
coasting already applied. The rate is clamped to be non-negative (no regen on
this car).

**Replacement point:** implement `EnergyPredictor.predict()`.

## 3. Budgeting

`EnergyBudgetManager` normalises the stint by distance rather than by lap, so
partial evaluation laps and different track lengths behave identically:

```
usable_start = (soc_start − reserve_floor) / 100 × 5.04
allowed      = usable_start × distance_progress
deviation    = energy_used − allowed
```

Status is `OVER_BUDGET` when the deviation exceeds 0.04 kWh, or when the
projected finish is below the target minus 0.5 %. `UNDER_BUDGET` requires both a
negative deviation and a projected surplus.

The plan targets **5.0 %** finish SoC: the time-optimal reserve calibrated in the
challenge brief, plus 3 % of practical margin over the 2 % rule floor.

**Replacement point:** implement `evaluate(sample, prediction) -> BudgetState`.

## 4. Planning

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
| Distance to next braking zone | 12–82 m (6–90 m critical) | coasting is nearly free lap time here, and it sits inside the judged 10–85 m approach band |
| Brake pressure | ≤ 0.5 % | never cue a driver who is already braking |
| Speed | ≥ 45 km/h (25 km/h critical) | coasting crawls at low speed for no energy benefit |
| Corner radius | ≥ 45 m | suppress cues where attention is saturated |
| Minimum dwell | 1.0 s | one sample cannot flicker the HMI |

**Replacement point:** implement `evaluate(...) -> LiftPlan`. The engine passes
only filtered telemetry, track context, budget state and the prediction, so a
lap-time-optimised planner can be dropped in without touching the UI.

## 5. Driver state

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
| `critical_soc_pct` | 6.0 | red state |
| `critical_voltage_v` | 405 | red state (13 V above cutoff) |

## Measured behaviour

On the reference synthetic stints (`datasets/`, generated from the brief's
energy totals), the engine holds the 2 % gate and ends above the 5 % target while
issuing 1–3 cue activations per lap on constrained stints and none on stints with
ample margin. Exact numbers move with the dataset, because the planner is a
closed loop — that is the point.

## Known limitations (v1)

- The planner does not yet prioritise *which* braking zone gives the best
  time-per-kWh; it uses whichever qualifying window is next.
- Energy rate is modelled as linear in time, ignoring corner/straight weighting.
- No regenerative braking, thermal derating or tyre state.
- The target reserve is a constant, not a function of remaining lap-time value.

These are deliberate. Each has a documented replacement point; see
[roadmap](roadmap.md).
