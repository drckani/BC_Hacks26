# Race Engineer — FSAE EV

A digital race engineer for Formula Student Electric endurance racing: an energy
strategy engine, a driver cockpit, and a pit-wall replay system built as one
platform rather than a demo script.

This repository is the BC Hacks FSAE EV Energy Strategy submission, but the
competition module is deliberately just one consumer of the platform. The
strategy engine has no dependency on the web stack, the UI has no strategy logic
in it, and every stage of the control pipeline is a replaceable object.

```
┌──────────────────────────── engine (Python, dependency-free) ───────────────────────────┐
│ telemetry → TelemetryFilter → EnergyPredictor → EnergyBudgetManager → EnergyGovernor     │
│            → LiftPlanner → Hysteresis → DriverStateResolver → StrategyDecision { cue }   │
└───────────────┬───────────────────────────────────────────────┬─────────────────────────┘
                │                                               │
      BC Hacks step() adapter                          FastAPI replay service
                │                                               │
     official judging harness                        ┌──────────┴──────────┐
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
at the top centre of the wheel: steady green (push), slow amber breath (lift),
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

# 2. Data: datasets/ already holds the organiser files (five stints, track.csv,
#    three HID laps). They are the official CSVs, value-identical to the ones
#    published, and .gitattributes stops Git rewriting their line endings.
#    Optional, for offline UI work only:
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
replay schema 2, but … returned no schema marker`), including which origin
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
   planned to finish at 5 % SoC, 3 % above the 2 % sporting reserve.
4. **Plan** — save-mode is latched with hysteresis; a cue is issued only inside a
   braking-zone approach window (12–82 m), never under braking or in tight
   corners.
5. **Present** — the cue maps to green / amber / red with urgency expressed as
   breathing amplitude, never as flicker.

Every threshold is exposed in `StrategyConfig` and narrated in the dashboard's
decision panel. Full rationale and tuning table: [docs/strategy.md](docs/strategy.md).

## BC Hacks integration

`team_submission.py` exposes the required `step(telemetry, track)` and forwards
straight to `StrategyEngine`. There is no duplicated logic, so the judges run the
same controller the cockpit shows.

The organiser harness is committed unmodified as `test.py` at the repository root.
It is the source of truth for scoring; do not edit it. Run it against the
official data exactly as the judges do:

```bash
python test.py --strategy team_submission.py --data-dir datasets --json-out results.json
MIN_MEAN_SCORE=60.25 python scripts/check_score.py results.json  # exit 1 below the floor
```

### Measured result on the official datasets

`test.py` on the organiser files in `datasets/`, 22 laps normalised, all five
scenarios clear every hard gate:

| Scenario | Baseline | Now | Delta | End SoC | Min V | Chatter |
|---|---:|---:|---:|---:|---:|---:|
| ds1_unmanaged | 33.67 | **47.39** | +13.72 | 16.1 % | 426 V | 249 -> 301 |
| ds2_lift_coast | 78.00 | **70.62** | -7.38 | 29.8 % | 438 V | 0 -> 249 |
| ds3_hard_push | 60.79 | **70.78** | +9.99 | 33.1 % | 451 V | 108 -> 279 |
| ds4_noisy_ir | 78.00 | **70.62** | -7.38 | 29.8 % | 423 V | 0 -> 249 |
| ds5_time_optimal | 49.43 | **45.67** | -3.76 | 10.1 % | 408 V | 214 -> 335 |
| **Weighted mean** | **60.47** | **61.44** | **+0.97** | | | |

All five scenarios clear every gate, at nominal pack resistance and at x1.25
(`scripts/stress_ir_sweep.py`). The cue is now a lift point before **every**
braking zone, which is what the rubric and the product ask for and what costs the
chatter score: a cue per zone is two transitions, and the harness resets its
counter only on the 4.5 % of the lap more than 90 m from a brake, so per-zone
cueing is capped at zero on the 8-point anti-chatter term. That is roughly six
to seven points per nominal stint and it is the price of the cue the judges
actually grade. The trade, and the energy sizing behind each lift, are written
up in [docs/strategy.md](docs/strategy.md); the requirement-by-requirement
verification is in [docs/judging-readiness.md](docs/judging-readiness.md).

What produced it, measured rather than assumed:

- **A lift point before every braking zone.** `dist_to_next_brake_m` counts down
  to the next zone and 94 % of the lap sits inside some 10-85 m approach, so the
  planner latches a lift point per approach: `14 m + 0.12 m per km/h over
  reference + the share of this lap's coast budget the approach can still
  spend`. The budget is sized from energy - outstanding kWh divided by laps
  left, divided by the kWh the car burns per metre - so a 0.3 kWh deficit over
  17 laps is ~18 m of coasting, not 18 m at all fifteen corners. Each approach
  gets one cue: it is not re-lit inside the same approach, and never within a
  second of the last one ending.
- **Band placed where coasting is cheapest.** The same 80 m costs 3.7 s on the
  lightest-throttle approach and 12.8 s on the hardest, so the planner learns the
  per-25 m throttle the driver uses and only nominates start points that are
  legal to arm from.
- **Band length from the measured budget deviation**, capped at 130 m per lap.
  Uncapped, a stint that had to find 4 % of SoC over-coasted to 18 % and lost the
  lap time for nothing.
- **A 13 % planned reserve instead of 5 %.** At 3.4 % SoC the pack's open-circuit
  voltage is still ~445 V, but the ~130 A demand at 0.50 ohm sags the terminals
  below the 392 V BMS cutoff. The binding end-of-stint constraint is voltage, not
  SoC.

`scripts/check_score.py` only reads the JSON the harness writes and turns it into
an exit status, so the same gate runs locally and in CI. The strategy executes in
well under 1 ms per call (tested in `strategy/tests/test_strategy_behaviour.py`),
against a 100 ms budget.

## Datasets

`datasets/` is where the organiser files belong: the five stints, `track.csv`,
the three HID laps and `hid_judging_single_lap.csv`. Scoring needs the organiser
`track.csv` specifically — it is detected by its `lap_distance_m` column, and the
synthetic development file does not have one, so `test.py` cannot score against it.

`scripts/generate_datasets.py` produces a deterministic synthetic set with the
same column contract for local development. It writes to `datasets_synthetic/`
and refuses to write into `datasets/`, so it cannot clobber organiser data. The
official CSVs were checked with pandas to be value-identical to the commit that
introduced them.
Details and caveats: [datasets/README.md](datasets/README.md).

## Quality gates

```bash
PYTHONPATH=strategy:backend .venv/bin/python -m pytest   # 52 tests
.venv/bin/python -m ruff check strategy backend scripts   # lint
cd frontend && npm run build                              # typecheck + bundle
```

GitHub Actions runs the same gates on every push (`.github/workflows/ci.yml`).
The `score` job runs `test.py` and fails when any scenario trips a hard gate (SoC
< 2 %, min voltage < 392 V, DC power > 75 kW) or when the weighted mean falls
below `MIN_MEAN_SCORE` (60.25, the current mean minus half a point). The same job
also runs `scripts/stress_ir_sweep.py` at x1.00/x1.25 (no gate may fail on a
worse pack) and `scripts/hid_replay_check.py` (no cue under braking, none inside
a sub-40 m corner). The "is the organiser data present" guard now only fires on a
checkout holding nothing but the synthetic development set.

## Live judging path

The judges feed one row at a time, so the platform runs the same engine on a live
socket:

```bash
# terminal A - API (warms the replay cache in the background at startup)
PYTHONPATH=strategy:backend .venv/bin/python -m uvicorn race_engineer.main:app --port 8000

# terminal B - stream a recorded lap at 1x, report dropped frames and p99 RTT
.venv/bin/python scripts/stream_hid.py datasets/hid_test_1_nominal_push.csv
```

`WS /api/v1/live` takes `{"telemetry": {...}, "track": {...}}` per message (track
optional - it is derived from the repository track model), answers with the full
decision (`liftCue`, `mode`, `driverState`, `status`, `faultReason`,
`latencyMs`), resets per connection and on a lap-1 restart, and answers malformed
rows with an error without closing. A client sending `{"role": "monitor"}`
receives every decision from any feeding connection: that is how the cockpit's
**Live** tab follows a stream it is not producing.

Measured on this machine at 1x, three HID laps: 626/626 frames per file, zero
dropped, p99 0.80-0.91 ms.

Firmware lives in [`firmware/`](firmware/README.md): an ESP32/WS2812B cue bar with
`PUSH` / `LIFT:n` / `CRIT` / `FAULT` / `OFF` states, 1 Hz-only animation, a
stale-link fault pattern, and a serial bridge for paddocks without Wi-Fi. The
sketch was **not** compiled or run on hardware here.

## Documentation

- [Architecture and extension points](docs/architecture.md)
- [Strategy engine reference](docs/strategy.md)
- [Driver HMI doctrine](docs/hmi.md)
- [API contract](docs/api.md)
- [Roadmap](docs/roadmap.md)
