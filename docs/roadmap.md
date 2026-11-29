# Roadmap

The v1 architecture was chosen so these additions are extensions, not rewrites.
Each item names the extension point that already exists.

## Near term

**Zone prioritisation.** Today the planner uses whichever qualifying braking-zone
approach is next. Ranking windows by wasted-drag energy per second of lap time
requires track knowledge, not new plumbing: build the ranking in
`planning/track_model.py`, consume it in `LiftPlanner`.

**Adaptive reserve.** Replace the constant 13 % target with a value derived from
remaining lap-time value and pack temperature. Implement a new
`EnergyBudgetManager` policy; `BudgetState` stays the same.

**HID hardware bridge.** The driver-state contract is already transport
independent (`cue`, `severity`, `pulsePeriodSec`). A websocket bridge can drive an
ESP32 LED array or buzzer from the same frames with no engine change.

**Live telemetry.** `ReplayRunner` is a loop over frames. Accept a stream source
instead of a CSV, keep the same `StrategyEngine`, and the cockpit becomes a live
display. `ReplayController` will need a live mode; the transport semantics are
already isolated.

## Strategy extensions

| Feature | Extension point |
| --- | --- |
| Regenerative braking | `core/vehicle.py` + plant; `EnergyPredictor` must model negative power, budget sign flips |
| Battery temperature | extend `PackModel` and add a derating stage before `LiftPlanner` |
| Learned energy prediction | new `EnergyPredictor` implementation (track-segmented regression or model-based) |
| Multi-motor / torque vectoring | extend the plant and add an allocation stage; driver cue is unchanged |
| Pit strategy | new planner that emits *pit* intent as a sibling to `lift_cue`; frame schema grows additively |
| Multiple tracks | already data-driven: drop a `track.csv` and matching telemetry; `TrackModel` handles geometry |
| Driver coaching | `LapAnalyzer` outputs the per-lap ledger; a coaching module can compare laps on the same track model |
| Vehicle setup optimisation | run the replay runner as a batch over setup parameters; the simulation is deterministic and headless |

## Platform

- Persist runs and annotations (currently in-memory memoisation) for post-event review.
- Multi-user sessions with roles (engineer, driver, observer) and a shared cursor.
- A strategy comparison view: run two configurations against one dataset and diff
  the lap ledger.
- Exportable briefing packs (PDF) generated from the lap table and lift timeline.

## Explicit non-goals for v1

- Real-time embedded deployment (the engine is portable, but no hot-path C
  optimisation has been done).
- Race-control integration.
- Full vehicle dynamics; the plant is quasi-steady and documented as such.
