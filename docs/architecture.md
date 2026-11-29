# Architecture

## The dependency rule

```
frontend  ──HTTP──▶  backend  ──▶  strategy
```

Dependencies only ever point right. The strategy package imports nothing from
FastAPI, pandas, NumPy or React; it is standard-library Python with typed
dataclasses. That constraint is what makes the engine testable at 10 Hz in
milliseconds and portable to an embedded HMI later.

The BC Hacks adapter points in the same direction: `team_submission.py` →
`fsae_strategy.bc_hacks` → `fsae_strategy.engine`. It contains no control logic.

## Strategy package

Each module owns one decision, and each is replaceable without touching the
others.

| Module | Responsibility | Replaced when |
| --- | --- | --- |
| `input/telemetry_filter.py` | reject sensor spikes, smooth voltage/current | a Kalman filter or CAN-level conditioning exists |
| `energy/predictor.py` | project finish SoC from energy rate | a learned / segment-based predictor exists |
| `energy/budget.py` | cumulative allowance and deviation | an optimisation-based budget exists |
| `planning/lift_planner.py` | choose whether to cue, where | a lap-time-optimal planner exists |
| `planning/track_model.py` | zones, corners, lift windows, map geometry | track data comes from a lap-time simulator |
| `control/hysteresis.py` | threshold latches with dwell | never, it is a primitive |
| `control/driver_state.py` | cue colour and urgency policy | a different HMI (audio, haptics) is added |
| `analysis/lap_analyzer.py` | per-lap summaries | richer stint analytics arrive |
| `replay/replay_controller.py` | canonical playback semantics | streaming/live replay is added |
| `engine.py` | compose the pipeline, own config | the pipeline topology changes |

`StrategyEngine` is the only class a consumer needs. `step()` returns a
`StrategyDecision` containing the cue, the mode, the driver state, the reason
string and the projected reserve. `step_payload()` narrows that to the BC Hacks
contract.

The decision also carries the driver sequence — `drivePhase` (`PUSH` → `LIFT` →
`BRAKE` → `CORNER`) and `driverLift`, plus the latched lift lead (`liftLeadM`,
`distToLiftPointM`). The replay publishes them verbatim, so the cockpit renders
the phase the planner chose; the wheel never derives a phase of its own.

### Why the reason string exists

A cue without an explanation is unmaintainable at a race weekend. Every branch in
the planner writes the rule that fired ("save mode armed — waiting for next
braking approach", "budget above allowance — projected finish 9.4 % < target
13.0 %"). The dashboard renders it verbatim, so interpretation and implementation
cannot drift apart.

## Backend

```
api/routes.py          HTTP surface, error mapping
services/replay.py     session discovery + replay memoisation
simulation/runner.py   closed loop: engine ↔ plant, baseline comparison
simulation/plant.py    longitudinal physics + series-resistance pack
datasets.py            robust CSV ingestion, session catalogue
```

The **plant** lives in the backend, not the strategy package, because the
controller must never depend on the simulator used to evaluate it. It follows
the judging harness's integration conventions exactly: the recorded signed energy
delta (including regen) is accumulated, catch-up energy is charged per 0.1 s
sample, the strategy sees voltage from the measured pack current, and the frame
records voltage from the requested power. That is why the dashboard's energy and
finish SoC match `test.py` for the five stints instead of drifting into a
separate illustrative model.

The replay keeps that judging input as `powerKw` and also publishes `powerViKw`,
calculated from the rounded voltage and current shown in the same frame. The
telemetry chart displays both channels so source-data disagreement is visible;
it does not imply that the judging input and the sensor product are identical.

### Replay pipeline

1. Load and clean the dataset once (cached per session).
2. Reset a fresh `StrategyEngine` for the stint.
3. Step row by row: build the telemetry packet from plant state plus the row's
   measured current, call the engine, apply the cue and the row's signed energy
   delta to the plant, record a frame.
4. Repeat with the cue forced to zero to produce the unmanaged baseline series.
5. Attach baseline channels to the frames, run `LapAnalyzer`, serialise.

The result is immutable and deterministic, so the API caches the whole bundle in
memory. The browser downloads it once and scrubs locally at display rate; no
per-frame round trips, and both interfaces are guaranteed to be looking at the
same run.

## Frontend

- `hooks/useRaceWorkspace.ts` owns session discovery, replay fetching and
  client-side replay caching.
- `hooks/useReplayClock.ts` owns transport state (play, pause, step, seek,
  speed). Its semantics mirror `fsae_strategy.replay.ReplayController`, which is
  the canonical implementation and is unit tested.
- `simulation/trackPath.ts` turns lap distance into a 3D pose (position, yaw,
  curvature) by interpolating the supplied track polyline.
- `components/cockpit/scene` is the 3D driver simulation: chassis, suspension,
  steering wheel, cue LEDs, circuit. It reads a fractional frame ref inside
  `useFrame`, so the scene animates at display rate without React re-renders.
- `components/cockpit` renders intent only. It contains no thresholds.
- `components/dashboard` renders analysis and the strategy's own explanation:
  decision engine, energy ledger, lift timeline, animated track map, lap ledger.
- `lib/energy.ts` derives the presentation metrics (margins, budgets, decision
  chain) from frame fields; it never invents a value.

The cue colour, urgency and breathing period arrive in the frame from the
strategy layer (`driver_state`), so the HMI doctrine is enforced in one place:
`control/driver_state.py`.

## Adding a new strategy module

1. Implement the protocol (`EnergyPredictor`, or an `evaluate` with the same
   signature as `LiftPlanner`).
2. Pass it into `StrategyEngine` (constructor injection, already the case).
3. Expose any new thresholds in `describe_config()` so the dashboard can explain
   them.

No route, component or frame-schema change is required until the new module
produces genuinely new information for the UI.
