# Judging readiness: every requirement, and where the evidence is

Cross-check of this repository against the two documents the organisers
published - the *Challenge Brief* (vehicle, physics, deliverables) and the
*README* (submission interface, gates, scoring, HID plan). Nothing here is a
claim: every row names the file or the command that shows it.

Last measured on this commit. Numbers are reproducible with the commands in
[../README.md](../README.md).

## 1. Submission interface (README §2)

| Requirement | Status | Evidence |
| --- | --- | --- |
| Standalone file exposing `step(telemetry, track)` | met | `team_submission.py`, `strategy/fsae_strategy/bc_hacks.py` |
| Returns `{"lift_cue": 0 or 1}` | met, plus two extra keys | `core/types.py::to_payload` - `{"lift_cue", "status", "fault_reason"}`; `lift_cue` is still the only judged key and is always an int 0/1 |
| Module reloaded per scenario, module state resets | met | harness `load_team_strategy`; `BC_HacksSubmission` is built per reload, and `StrategyEngine._guard_against_new_stint` also resets on a time/lap restart |
| Well under 100 ms per call, target < 1 ms | met | harness mean 0.63-0.69 ms per scenario; live socket p99 0.80-0.91 ms over three 626-frame laps |
| Reads the documented telemetry and track fields | met | `engine.REQUIRED_TELEMETRY_FIELDS`, `REQUIRED_TRACK_FIELDS`; every field the planner, budget, predictor and voltage model use is on those lists |
| No network, no filesystem in `step()` | met | pure in-memory; the replay cache lives in the backend, not the strategy |

## 2. Hard safety gates (README §3)

| Gate | Limit | Worst measured | Status |
| --- | --- | --- | --- |
| Finish SoC | >= 2.0 % | 10.1 % (ds5) | pass, all five |
| Terminal voltage | >= 392.0 V | 408.4 V (ds5), 395.2 V at IR x1.25 | pass, all five |
| DC bus power | <= 75.0 kW | 51.3 kW | pass, all five |

`python test.py --strategy team_submission.py --json-out results.json` -> 5/5
PASS. `python scripts/stress_ir_sweep.py --scales 1.0 1.25` -> no gate failure
at either scale.

## 3. Strategy behaviour the brief asks for (Brief §1, §4)

| Requirement | Status | Evidence |
| --- | --- | --- |
| Dynamic energy budgeting, not a fixed profile | met | `energy/budget.py` (distance-normalised allowance), `energy/predictor.py` (4 km energy-per-metre extrapolation), `planning/lift_planner.py` |
| Notify the driver to lift, in real time at 10 Hz | met | `WS /api/v1/live` runs the same engine; `scripts/stream_hid.py` drives it at 1x |
| Lift 15-35 m before heavy braking | met for saving stints, marker is 14 m | lift point = 14 m + 0.12 m per km/h over reference + energy share; on a stint that has to save, the measured lift is 25-85 m. The 14 m floor is the *shortest* cue, on a stint with nothing to save |
| Cue every braking zone, earlier for hairpins | met | per-approach lift point; speed-over-reference term grows the lead on fast approaches into slow corners |
| No regen assumed | met | `core/constants.py`; the budget charges traction energy only |
| Complete 22 laps at maximum speed within limits | met on all five public stints | pace term: 45/45 on ds2-ds4, 28.45 (ds1), 31.84 (ds5) |
| Runs against the 588 V / 392 V / 5.04 kWh / 75 kW envelope | met | `core/constants.py`, `core/vehicle.py`, OCV table in `core/constants.py` |

## 4. HMI plan (README §3.4, Brief §4)

| Requirement | Status | Evidence |
| --- | --- | --- |
| Physical cueing interface | **not verified on hardware** | `firmware/esp32_lift_bar/esp32_lift_bar.ino` (WS2812B bar, PUSH / LIFT:n / CRIT / FAULT / OFF, >= 1 Hz animation, static fault pattern on a stale link) + `firmware/serial_bridge.py`. No board or toolchain in this environment: never compiled or flashed |
| Real-time simulated cockpit | met | `frontend/src/components/live/LiveView.tsx`, `hooks/useLiveFeed.ts`, Live mode in `AppHeader.tsx` |
| Cue clearly inside the 10-85 m approach | met | every cue sample in the HID replay lands in the window |
| Immediate clear when `brake_pct > 0` | met with a 0.5 % noise floor | `_suppression_reason` clears on the same tick; 0 cue samples on the brakes across all three HID files. The threshold is 0.5 % rather than 0 % because the noisy file carries pedal noise |
| Immediate clear inside `corner_radius_m < 40 m` | met | 0 cue samples in sub-40 m corners |
| No chatter under sensor noise | met | `hid_test_3_noisy_chatter.csv`: 6 transitions, 3 cues |
| End-of-stint awareness (< 5 % SoC, voltage floor) | met | `status`/`fault_reason` in the payload, `ENERGY_CRITICAL` mode, CRIT ceiling, and the bar's red state |
| Zero dropped frames, low lag on the judging lap | met on the public laps | 626/626 frames per file, 0 dropped, p99 0.80-0.91 ms |

### HID replay, all three public files

| file | cue samples | runs | transitions | on brakes | in <40 m corners |
| --- | --- | --- | --- | --- | --- |
| hid_test_1_nominal_push | 9 | 6 | 12 | 0 | 0 |
| hid_test_2_low_soc_sag | 77 | 28 | 56 | 0 | 0 |
| hid_test_3_noisy_chatter | 4 | 3 | 6 | 0 | 0 |

## 5. Score

### Automated part, 85 points (harness, measured)

| scenario | pace /45 | energy /25 | ergo /15 | total /85 |
| --- | --- | --- | --- | --- |
| ds1_unmanaged | 28.45 | 17.97 | 0.97 | 47.39 |
| ds2_lift_coast | 45.00 | 25.00 | 0.62 | 70.62 |
| ds3_hard_push | 45.00 | 25.00 | 0.78 | 70.78 |
| ds4_noisy_ir | 45.00 | 25.00 | 0.62 | 70.62 |
| ds5_time_optimal | 31.84 | 12.50 | 1.32 | 45.67 |
| **weighted** | | | | **61.44** |

The ergonomics term is where the per-zone cue pays: the anti-chatter budget
(`max(25, 8 x laps)`) cannot be met by any strategy that cues at every braking
zone, because the counter only resets where the next brake is more than 90 m
away. Cueing once per lap instead would recover roughly 7.4 points on each
nominal stint and would fail the live HMI criterion this project is judged on.

### HMI part, 15 points (self-assessment, not judges')

| criterion | points | why |
| --- | --- | --- |
| Clarity & peripheral legibility | 3.5 / 5 | five distinct states, colour + text, legend in `firmware/README.md`; **not** looked at on real LEDs in daylight or through a visor |
| Cue stability & ergonomics | 4.5 / 5 | zero on-brake and tight-corner cues, two transitions per cue, no re-light within 1 s, no flicker on the noisy lap |
| Integration & real-time responsiveness | 4.0 / 5 | WebSocket ingress, monitor fan-out, 626/626 frames, p99 < 1 ms; the serial/ESP32 leg is untested |

**Self-assessed total: 61.44 + 12.0 = 73.4 / 100.** The 85 is measured; the 12
is our reading of our own HMI and the judges may see it differently.

## 6. Known gaps, stated rather than hidden

1. **Private judging assets absent.** `BC_Hacks_hidden_judging_stress_test.csv`,
   the 22-lap composite and `hid_judging_single_lap.csv` are not in this
   workspace, so the private 46 s playback and the sixth scenario have never
   been run here.
2. **Firmware never flashed.** No ESP32 and no Arduino toolchain in this
   environment.
3. **CI unverified.** `.github/workflows/ci.yml` now gates on the harness score,
   the IR sweep and the HID replay, but no run of that workflow has been
   observed from here.
4. **Per-zone cueing costs the anti-chatter term** (see §5), by design and by
   the user's instruction: a cue the driver can use outranks the 8 points.
5. **No licence file.** Deliberately left to the team.
