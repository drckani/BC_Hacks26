# FVolt — FSAE EV

FVolt (Formula Volt) is a Formula Student Electric endurance platform: an energy strategy
engine, a driver cockpit, and a pit-wall replay system built as one platform
rather than a demo script.

This repository is the BC Hacks FSAE EV Energy Strategy submission, but the
competition module is deliberately just one consumer of the platform. The
strategy engine has no dependency on the web stack, the UI has no strategy logic
in it, and every stage of the control pipeline is a replaceable object.

## Submission status

- **Interface**: `team_submission.py` exposes `step(telemetry, track)` and returns
  `{"lift_cue": 0|1}` plus `status` / `fault_reason`; no network or filesystem
  access, ~0.7 ms per call.
- **Hard gates**: 5/5 public scenarios pass SoC ≥ 2 %, 392 V and 75 kW, at pack
  resistance ×1.00 and ×1.25 (worst min pack 413.6 V / 394.4 V).
- **Harness score**: **60.62 / 85** weighted (CI floor 60.1). The lift is now
  issued before **every** braking approach, which costs the organiser's
  anti-chatter term by design; the previous 68.76 came from laps that issued no
  cue at all.
- **HID cue gate**: 27 lifts per lap on the nominal-push and noisy laps, 0 on the
  brakes, 0 in sub-40 m corners, 0 below 30 km/h, one cue per approach.
- **Unvalidated**: the private judging assets, the ESP32 sketch (never compiled
  or flashed) and the CI workflow itself (not observed running from here).

```
┌──────────────────────────── engine (Python, dependency-free) ───────────────────────────┐
│ telemetry → TelemetryFilter → EnergyPredictor → EnergyBudgetManager → EnergyGovernor     │
│            → LiftPlanner → Hysteresis → DriverStateResolver → StrategyDecision { cue }   │
└───────────────┬───────────────────────────────────────────────┬─────────────────────────┘
                │                                               │
      BC Hacks step() adapter                          FastAPI replay service
                │                                               │
     organiser judging harness                     ┌──────────┴──────────┐
                                                     │                     │
                                              Driver cockpit      Engineering dashboard
                                              (intent only)       (why the cue fired)
```

## The two interfaces

**Driver cockpit** — a real-time 3D Formula SAE cockpit rendered with React
Three Fiber: spaceframe, sidepods, nose, outboard front suspension, compact
steering wheel and a digital dash. The circuit is the supplied track geometry,
moving under a car fixed at the driver's eye, so the camera genuinely drives the
lap and leans with lateral g. The only changing element is a seven-LED cue bar
at the top centre of the wheel: steady green (push), slow purple breath (lift),
faster red breath (critical). The dash carries speed, strategy, distance to
braking and a pack bar — nothing else. Implementation:
`frontend/src/components/cockpit`.

**Engineering dashboard** — the pit-wall surface and the explanation engine.
Replay transport, stint KPIs, a four-stage decision chain (deviation →
projection → recovery plan → next lift), an energy ledger with margins, lap
budget and confidence, SoC / voltage / current / power channels against the
unmanaged baseline, a lift timeline, an animated track map with completed and
planned windows, and a per-lap ledger. Implementation:
`frontend/src/components/dashboard`.

Both views read the same replay frame stream and the same display clock, so they
can never disagree about where the car is or what the strategy is asking for.

## Quick start

Requirements: Python 3.11+, Node 20+.

```bash
# 1. Python environment
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt

# 2. Data: datasets/ holds the public reference CSVs (five stints, track.csv,
#    three HID laps): challenge schema, 994 m track CSV, 22-lap stints. The private
#    judging files are not included. .gitattributes stops Git rewriting line
#    endings. The deterministic generator writes a separate synthetic set:
#      .venv/bin/python scripts/generate_datasets.py   # writes datasets_synthetic/

# 3. Backend — terminal A
PYTHONPATH=strategy:backend .venv/bin/python -m uvicorn race_engineer.main:app \
  --host 0.0.0.0 --port 8000

# 4. Cockpit — terminal B
cd frontend && npm install && npm run dev
```

### If Vite says "Failed to resolve import @react-three/fiber"

The 3D cockpit added `three`, `@react-three/fiber` and `@react-three/drei` to
`frontend/package.json`. Vite reports a stale `node_modules` as a missing import
inside the file that imports it. Install once and restart:

```bash
cd frontend && npm ci && npm run dev
```

`npm run dev` and `npm run build` now run `scripts/ensure-deps.mjs` first and
print this exact instruction instead of a transform traceback.

### If the cockpit says the replay format is stale

The API and the cockpit must be running the same commit. A backend left running
from before a pull serves a replay without the newer fields, and the UI used to
fail with `Cannot read properties of undefined (reading 'toFixed')`.

Restart the backend so it rebuilds replays with the current strategy engine:

```bash
make restart
```

`make restart` stops whatever is listening on port 8000 first — a forgotten
uvicorn would otherwise keep the port and the stale replay — then starts the
current API with `--reload`.

Every replay now carries a `replaySchema` number. The cockpit compares it with
the version it was built against and says so precisely (`this cockpit speaks
replay schema 3, but … returned no schema marker`), including which origin
answered, so a stray `VITE_API_BASE` in `frontend/.env.local` is visible too.

Open <http://localhost:3000>. The Vite dev server proxies `/api` to port 8000.
`make api`, `make web`, `make data`, `make test` wrap the same commands.

## Repository layout

```
strategy/fsae_strategy/     control engine (no I/O, no web dependencies)
  core/                     typed contracts, vehicle + pack model, constants
  input/                    telemetry conditioning
  energy/                   prediction and per-lap budgeting policies
  planning/                 track intelligence and lift-and-coast planning
  control/                  hysteresis, driver state policy
  analysis/                 per-lap analysis
  replay/                   transport-agnostic playback state machine
  engine.py                 composition root — the only import consumers need
  bc_hacks.py               competition adapter (dictionary marshalling only)

backend/race_engineer/      FastAPI platform API
  datasets.py               dataset discovery + robust CSV ingestion
  simulation/plant.py       reference longitudinal plant (physics, not controller)
  simulation/runner.py      closed-loop replay assembly + baseline run
  services/                 orchestration and memoisation
  api/                      HTTP surface

frontend/src/               React + TypeScript cockpit and dashboard
shared/src/contracts.ts     wire contracts used by the client
datasets/                   track + telemetry CSVs and their provenance
scripts/                    reproducible dataset generator
docs/                       architecture, strategy, HMI doctrine, API, roadmap
team_submission.py          BC Hacks entry point — forwards to the engine
```

## Strategy at a glance

The first implementation is intentionally simple and deliberately easy to
replace. It answers one question at 10 Hz: *should the driver lift now?*

1. **Filter** — EMA plus spike rejection on voltage/current so noisy telemetry
   never reaches a decision.
2. **Predict** — rolling least-squares energy rate extrapolated over the
   remaining distance at the driver's observed average speed.
3. **Budget** — cumulative energy allowance normalised by distance. The stint is
   planned to finish at 13 % SoC: one voltage-driven policy target, shared by
   the budget, the predictor prior, the voltage forecast and the API descriptor.
4. **Plan** — save-mode is latched with hysteresis, and **every** braking
   approach gets one lift point (22 m minimum before the zone), sized by the
   energy still to find. The cue opens inside the judged 10–85 m window, arms at
   the rubric's 30 km/h floor (40 km/h while saving, 45 km/h critical), hands
   over to the brake lamp 12 m out, and never fires under braking or in tight
   corners. The driver always sees push → lift → brake.
5. **Present** — the cue maps to green / purple / red with urgency expressed as
   breathing amplitude, never as flicker.

Every threshold is exposed in `StrategyConfig` and narrated in the dashboard's
decision panel. Full rationale and tuning table: [docs/strategy.md](docs/strategy.md).

## BC Hacks integration

`team_submission.py` exposes the required `step(telemetry, track)` and forwards
straight to `StrategyEngine`. There is no duplicated logic, so the judges run the
same controller the cockpit shows. The dashboard's closed-loop plant follows the
harness's integration conventions (signed recorded energy including regen, the
measured-current strategy voltage), so for the five stints its energy and finish
SoC match `test.py` instead of presenting a second illustrative model.

The organiser harness is committed unmodified as `test.py` at the repository root.
It is the source of truth for scoring; do not edit it. Run it against the
public reference data in `datasets/` exactly as the judges do:

```bash
python test.py --strategy team_submission.py --data-dir datasets --json-out results.json
MIN_MEAN_SCORE=60.1 python scripts/check_score.py results.json  # exit 1 below the floor
```

### Measured result on the public reference datasets

`test.py` on the files committed in `datasets/`, 22 laps normalised, all five
scenarios clear every hard gate. These files match the organiser schema and
durations, but no independent checksum was supplied, so this is a local
reference result, not an independently authenticated official score:

| Scenario | Baseline | Now | Delta | End SoC | Min V | Chatter |
|---|---:|---:|---:|---:|---:|---:|
| ds1_unmanaged | 33.67 | **42.04** | +8.37 | 15.5 % | 425 V | 249 -> 348 |
| ds2_lift_coast | 78.00 | **71.28** | -6.72 | 30.2 % | 439 V | 0 -> 356 |
| ds3_hard_push | 60.79 | **67.63** | +6.84 | 36.8 % | 455 V | 108 -> 352 |
| ds4_noisy_ir | 78.00 | **71.28** | -6.72 | 30.2 % | 424 V | 0 -> 356 |
| ds5_time_optimal | 49.43 | **48.55** | -0.88 | 11.4 % | 414 V | 214 -> 356 |
| **Weighted mean** | **60.47** | **60.62** | **+0.15** | | | |

All five scenarios clear every gate, at nominal pack resistance and at x1.25
(`scripts/stress_ir_sweep.py`: worst min pack 413.6 V nominal, 394.4 V at
×1.25). The score is now dominated by the harness's anti-chatter term: one lift
before every braking zone is two transitions per approach, and its counter only
resets on the 4.5 % of the lap more than 90 m from a brake, so all five stints
pay it (348-356 events). That is the deliberate cost of the per-zone cue the
brief asks for: the two no-save stints used to score 77.4 because they issued
nothing, which is exactly the push → brake behaviour this change removes. Gate
safety is unchanged. The trade, the energy sizing behind each lift and the HID
speed floor are written up in [docs/strategy.md](docs/strategy.md); the
requirement-by-requirement verification is in
[docs/judging-readiness.md](docs/judging-readiness.md).

What produced it, measured rather than assumed:

- **A lift before every braking zone, sized by energy.** `dist_to_next_brake_m`
  counts down to the next zone and 94 % of the lap sits inside some 10-85 m
  approach, so the planner latches a lift point per approach: `22 m + 0.12 m per
  km/h over reference + the share of this lap's coast budget the approach can
  still spend`. The budget is sized from energy - outstanding kWh divided by
  laps left, divided by the kWh the car burns per metre - so a 0.3 kWh deficit
  over 17 laps is ~18 m of coasting, not 18 m at all fifteen corners. Each
  approach gets one cue: it is not re-lit inside the same approach, and never
  within a second of the last one ending. The lift is withdrawn at 12 m, where
  the brake lamp takes over (`BRAKE_CUE_LEAD_M`), so the driver is never told to
  lift and brake at the same time.
- **Cued at the speed the lap is actually driven.** The organiser's nominal-push
  and noisy laps sit at 52-88 km/h in every braking approach, so a 90 km/h
  arming gate suppressed the cue completely and the driver went push → brake.
  The floor is now the rubric's 30 km/h (40 saving, 45 critical) and the cue
  clears on the same tick under braking, in a braking zone, in a sub-40 m corner
  or below the hold speed. Measured on the HID path: 27 lifts per lap, none on
  the brakes, none in a sub-40 m corner, none below 30 km/h.
- **The drive phase is published, not inferred.** Replay frames carry
  `drivePhase` (`PUSH`/`LIFT`/`BRAKE`/`CORNER`), `driverLift`,
  `liftLeadM` and `distToLiftPointM`, so the wheel prints LIFT before BRAKE and
  its lift cell counts down to the lift point instead of showing `--`.
- **A 13 % planned reserve instead of 5 %.** At 3.4 % SoC the pack's open-circuit
  voltage is still ~445 V, but the ~130 A demand at 0.50 ohm sags the terminals
  below the 392 V BMS cutoff. The binding end-of-stint constraint is voltage, not
  SoC.

`scripts/check_score.py` only reads the JSON the harness writes and turns it into
an exit status, so the same gate runs locally and in CI. The strategy executes in
well under 1 ms per call (tested in `strategy/tests/test_strategy_behaviour.py`),
against a 100 ms budget.

## Datasets

`datasets/` holds the public reference CSVs: the five stints, `track.csv`
(994 rows at 1 m with `lap_distance_m`, 15 braking zones; the brief's 993.85 m
competition lap is used for stint normalization) and the three public HID laps.
They match the organiser schema, row counts and durations; no published hash was
supplied to verify them independently, so results are labelled public-reference,
not official. The private
`BC_Hacks_hidden_judging_stress_test.csv` and `hid_judging_single_lap.csv` are
not included, so the sixth scenario and the private playback are unvalidated.
The HID timestamps are compressed into 62.5 s over three spliced lap segments;
[docs/judging-readiness.md](docs/judging-readiness.md) records what that does and
does not let us claim.

`scripts/generate_datasets.py` produces a deterministic synthetic set in
`datasets_synthetic/` with a different schema (`distance_m`, no
`lap_distance_m`); it refuses to write into `datasets/`. Do not mix them up:
`test.py` only scores the organiser track.
Provenance and the duration mismatch: [datasets/README.md](datasets/README.md).

## Quality gates

```bash
PYTHONPATH=strategy:backend .venv/bin/python -m pytest   # 59 tests
.venv/bin/python -m ruff check strategy backend scripts   # lint
cd frontend && npm run build                              # typecheck + bundle
```

GitHub Actions runs the same gates on every push (`.github/workflows/ci.yml`).
The `score` job runs `test.py` and fails when any scenario trips a hard gate (SoC
< 2 %, min voltage < 392 V, DC power > 75 kW) or when the weighted mean falls
below `MIN_MEAN_SCORE` (60.1, the current 60.62 mean minus half a point). The
same job also runs `scripts/stress_ir_sweep.py` at x1.00/x1.25 (no gate may fail
on a worse pack) and `scripts/hid_replay_check.py` (no cue under braking, none
inside a sub-40 m corner, none below the 30 km/h absolute floor, and at most one
cue per braking approach). The "is the reference data present" guard now only
fires on a checkout holding nothing but the synthetic development set.

## Presentation path

The team and the judges review one deterministic replay; there is no live mode:

```bash
# terminal A - API (warms the replay cache at startup)
PYTHONPATH=strategy:backend .venv/bin/python -m uvicorn race_engineer.main:app --port 8000

# terminal B - cockpit and engineering dashboard
cd frontend && npm run dev
```

The cockpit loads `/api/v1/sessions/{id}/replay` and plays it at 10 Hz. The Live
tab, the `/api/v1/live` WebSocket route and the streaming scripts were removed:
the submission is scored from the recorded CSVs, so a second real-time path was
an untested surface in front of the judges. The replay disk cache is keyed by a
fingerprint of the strategy descriptor, so changing the policy rebuilds rather
than serving stale numbers.

Firmware is kept out of the demo. [`firmware/esp32_lift_bar/esp32_lift_bar.ino`](firmware/esp32_lift_bar/esp32_lift_bar.ino)
is a serial-only source sketch (`PUSH` / `LIFT:n` / `CRIT` / `FAULT` / `OFF`); it
has never been compiled or flashed, and no host bridge is shipped. The earlier
docs claimed a Wi-Fi WebSocket transport that does not exist.

## Documentation

- [Architecture and extension points](docs/architecture.md)
- [Strategy engine reference](docs/strategy.md)
- [Driver HMI doctrine](docs/hmi.md)
- [API contract](docs/api.md)
- [Roadmap](docs/roadmap.md)
