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

# 2. Optional: synthetic data for local development, in datasets_synthetic/
.venv/bin/python scripts/generate_datasets.py
# The cockpit and API read datasets/, which is reserved for the organiser CSVs.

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
MIN_MEAN_SCORE=60.47 python scripts/check_score.py results.json   # exit 1 below the floor
```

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
and refuses to write into `datasets/`, so it cannot clobber organiser data.
Details and caveats: [datasets/README.md](datasets/README.md).

## Quality gates

```bash
PYTHONPATH=strategy:backend .venv/bin/python -m pytest   # 40 tests
.venv/bin/python -m ruff check strategy backend scripts   # lint
cd frontend && npm run build                              # typecheck + bundle
```

GitHub Actions runs the same gates on every push (`.github/workflows/ci.yml`).
The `score` job runs `test.py` and fails when any scenario trips a hard gate (SoC
< 2 %, min voltage < 392 V, DC power > 75 kW) or when the weighted mean falls
below `MIN_MEAN_SCORE` (currently 60.47). The job is skipped with a CI warning
when `datasets/` still holds the synthetic development files, because the harness
cannot load them.

## Documentation

- [Architecture and extension points](docs/architecture.md)
- [Strategy engine reference](docs/strategy.md)
- [Driver HMI doctrine](docs/hmi.md)
- [API contract](docs/api.md)
- [Roadmap](docs/roadmap.md)
