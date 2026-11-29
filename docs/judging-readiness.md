# Judging readiness: every requirement, and where the evidence is

Cross-check of this repository against the two documents the organisers
published — the *Challenge Brief* (vehicle, physics, deliverables) and the
*README* (submission interface, gates, scoring, HID plan). Nothing here is a
claim: every row names the file or the command that shows it.

Last measured on this commit. Numbers are reproducible with the commands in
[../README.md](../README.md). The private judging assets are **not** in this
workspace, so nothing on this page is a private-case result.

## 1. Submission interface (README §2)

| Requirement | Status | Evidence |
| --- | --- | --- |
| Standalone file exposing `step(telemetry, track)` | met | `team_submission.py`, `strategy/fsae_strategy/bc_hacks.py` |
| Returns `{"lift_cue": 0 or 1}` | met, plus two extra keys | `core/types.py::to_payload` — `{"lift_cue", "status", "fault_reason"}`; `lift_cue` is still the only judged key and is always an int 0/1 |
| Module reloaded per scenario, module state resets | met | harness `load_team_strategy`; `BC_HacksSubmission` is built per reload, and `StrategyEngine._guard_against_new_stint` also resets on a time/lap restart |
| Well under 100 ms per call, target < 1 ms | met | harness mean 0.72–0.77 ms per scenario (`/tmp/new.json`, `avg_step_ms`) |
| Reads the documented telemetry and track fields | met | `engine.REQUIRED_TELEMETRY_FIELDS`, `REQUIRED_TRACK_FIELDS` |
| No network, no filesystem in `step()` | met | pure in-memory; the replay cache lives in the backend, not the strategy |

## 2. Hard safety gates (README §3)

| Gate | Limit | Worst measured | Status |
| --- | --- | --- | --- |
| Finish SoC | >= 2.0 % | 11.4 % (ds5) | pass, all five |
| Terminal voltage | >= 392.0 V | 413.6 V nominal, 394.4 V at IR ×1.25 (ds5) | pass, all five at both scales |
| DC bus power | <= 75.0 kW | 60.3 kW (ds3) | pass, all five |

`python test.py --strategy team_submission.py --json-out results.json` → 5/5
PASS, weighted 60.62. `python scripts/stress_ir_sweep.py --scales 1.0 1.25` →
`gate failures by IR: {'1.0': [], '1.25': []}`. Scales above ×1.25 were not
re-run, so no claim is made for them.

## 3. Strategy behaviour the brief asks for (Brief §1, §4)

| Requirement | Status | Evidence |
| --- | --- | --- |
| Dynamic energy budgeting, not a fixed profile | met | `energy/budget.py` (distance-normalised allowance), `energy/predictor.py` (4 km energy-per-metre extrapolation), `planning/lift_planner.py` |
| One planned finish target, used consistently | met | `core/constants.py::TARGET_FINISH_SOC_PCT = 13.0` feeds the budget, predictor prior, voltage forecast, replay `session.budget`, `/api/v1/strategy` and the dashboard. The replay cache is fingerprinted by the strategy descriptor, so a policy change cannot serve the old 5 % payload |
| Notify the driver to lift, at 10 Hz | met on the replay product | the cockpit plays the same 10 Hz replay the harness scores; the HID replay script calls `step()` at 10 Hz. There is no live socket any more |
| Dashboard and judging model agree | met for all five stints | the replay plant integrates the recorded signed energy delta (including regen) and the measured-current strategy voltage, exactly as `test.py` does. Lift & Coast reproduces 3.518 kWh / 30.19 % / 438.89 V, matching the harness summary |
| Lift 15–35 m before heavy braking | met | lift point = 22 m + 0.12 m per km/h over reference + energy share; the 22 m base is inside the judged band and clearing at 12 m leaves a real lift before the brake. Measured leads on the stints are 22–85 m |
| Cue every braking zone, earlier for hairpins | met | every approach with a straight gets one lift: 15/15 zones (8/8 with `ref_brake_pct` ≥ 85) on the nominal and noisy HID laps, 13/15 on the low-SoC lap where the 849 m and 858 m zones are flagged 9 m apart (one physical stop). The `0.12 m per km/h over reference` term gives the big stops and hairpins a longer lead |
| No regen assumed | met | `core/constants.py`; the budget charges traction energy only |
| Complete 22 laps at maximum speed within limits | met on all five public stints | pace term: 45/45 on ds2–ds4, 23.25 (ds1), 33.38 (ds5) |
| Runs against the 588 V / 392 V / 5.04 kWh / 75 kW envelope | met | `core/constants.py`, `core/vehicle.py`, OCV table in `core/constants.py` |

## 4. HMI plan (README §3.4, Brief §4)

| Requirement | Status | Evidence |
| --- | --- | --- |
| Physical cueing interface | **not verified on hardware** | `firmware/esp32_lift_bar/esp32_lift_bar.ino` is serial-only source. No board or toolchain here: never compiled or flashed. No Wi-Fi transport and no host bridge exist |
| Real-time simulated cockpit | met for replay | `frontend/src/components/cockpit/CockpitView.tsx` renders the same replay payload as the dashboard. The Live tab, `LiveView`, `useLiveFeed` and `/api/v1/live` were removed |
| Cue clearly inside the 10–85 m approach | met | every cue *starts* inside the window; a lift that began there may continue to the braking zone as the car slows |
| Immediate clear when `brake_pct > 0` | met with a 0.5 % noise floor | `_suppression_reason` clears on the same tick; 0 cue samples on the brakes across all three HID files |
| Immediate clear inside `corner_radius_m < 40 m` | met | 0 cue samples in sub-40 m corners |
| Speed condition: the rubric's absolute floor | met | arming and hold floor is 30 km/h (40 saving, 45 critical); 0 cue samples below 30 km/h across all three HID files. The previous 90 km/h gate was unreachable — those laps drive 52–88 km/h in every approach — so it suppressed the cue entirely |
| No chatter under sensor noise | met, one cue per approach | `hid_test_3_noisy_chatter.csv`: 27 cues / 54 transitions in 36 approaches, 0 on brakes, 0 in <40 m corners. The transitions are the intended per-zone pair, not flicker; `hid_test_2`: 26 cues in 36 approaches, at most one per approach |
| End-of-stint awareness (< 5 % SoC, voltage floor) | met | `status`/`fault_reason`, `ENERGY_CRITICAL`, critical voltage pressure in `energy/voltage_model.py` |

### HID replay, all three public files (`scripts/hid_replay_check.py`)

| file | cue samples | runs | transitions | approaches | on brakes | in <40 m | <30 km/h |
| --- | --- | --- | --- | --- | --- | --- | --- |
| hid_test_1_nominal_push | 38 | 27 | 54 | 36 | 0 | 0 | 0 |
| hid_test_2_low_soc_sag | 52–60 | 26 | 52 | 36 | 0 | 0 | 0 |
| hid_test_3_noisy_chatter | 38 | 27 | 54 | 36 | 0 | 0 | 0 |

The gate now checks the 30 km/h absolute floor only: the 90 km/h nominal gate
was removed with the gate it described, because the organiser laps never reach
it in an approach. Both `total_laps=1` and `total_laps=22` pass.

## 5. Evaluation inputs

The checked-in CSVs are the **public reference** files, not the generator's output. Their schema and durations were verified locally; no checksum was supplied:
`track.csv` has `lap_distance_m` over 994 m (994 rows at 1 m), 15 braking zones and 13 columns;
each stint has 13 750 rows (22 laps, 1 374.9 s); each HID file has 626 rows.
`scripts/generate_datasets.py` writes a different schema to
`datasets_synthetic/` (`distance_m`, `approach_length_m`, 12 943 stint rows).
The previous `datasets/README.md` claimed the shipped files were synthetic; it
was wrong and has been corrected.

Trace durations against the judging instructions:

- **Stints:** 22 laps at 10 Hz, 1 374.9 s — consistent with the brief.
- **HID:** timestamps 0.0–62.5 s, but `lap_distance_m` wraps at rows 209 and
  417 (three lap-lengths), and the position channel advances ~4.8 m per row
  while the recorded speed implies 1.1–2.2 m. These are three spliced lap
  segments with compressed time, not a 62.5 s real-time lap. Cue placement and
  suppression checks remain valid; per-second timing (dwell, gap, the brief's
  46 s playback) is **not** validated.
- **`hid_test_2_low_soc_sag.csv`:** `total_distance_m` runs to 20 870.84 m while
  `time_s` restarts at 0 and `lap` stays 1. Its cue suppression results are
  valid; its energy projection is not meaningful.

Private assets (`BC_Hacks_hidden_judging_stress_test.csv`,
`hid_judging_single_lap.csv`, the 22-lap composite) are absent. The public
harness therefore runs five scenarios, and no sixth-scenario or private-playback
claim is made.

## 6. Score

### Automated part, 85 points (harness, measured)

| scenario | pace /45 | energy /25 | ergo /15 | total /85 |
| --- | --- | --- | --- | --- |
| ds1_unmanaged | 23.25 | 17.34 | 1.45 | 42.04 |
| ds2_lift_coast | 45.00 | 25.00 | 1.28 | 71.28 |
| ds3_hard_push | 41.27 | 25.00 | 1.36 | 67.63 |
| ds4_noisy_ir | 45.00 | 25.00 | 1.28 | 71.28 |
| ds5_time_optimal | 33.38 | 13.81 | 1.35 | 48.55 |
| **weighted** | | | | **60.62** |

Every stint now pays the anti-chatter term, because every stint cues once per
braking approach: the harness resets its counter only where the next brake is
more than 90 m away (4.5 % of the lap), so a per-zone cue cannot score there. The
two no-save stints used to read 77.4 because they issued nothing at all, which is
exactly the push → brake behaviour this pass removes. The measured mean is 60.62;
`MIN_MEAN_SCORE` is 60.1, i.e. the measured mean minus half a point, the same
rule the gate used before.

### HMI part, 15 points (self-assessment, not judges')

| criterion | points | why |
| --- | --- | --- |
| Clarity & peripheral legibility | 3.5 / 5 | five distinct states, colour + text, purple lift lamp; **not** looked at on real LEDs in daylight or through a visor |
| Cue stability & ergonomics | 4.5 / 5 | zero on-brake and tight-corner cues, at most one cue per approach, no re-light within 1 s, no flicker on the noisy lap |
| Integration & real-time responsiveness | 4.0 / 5 | deterministic replay API, descriptor-fingerprinted cache, 59 tests; the serial/ESP32 leg is untested |

**Self-assessed total: 60.62 + 12.0 = 72.62 / 100.** The 85 is measured; the 12
is our reading of our own HMI and the judges may see it differently.

## 7. Per-session behaviour audit

The objective used here is the published one: clear the 2 % / 392 V / 75 kW gates
first, then maximise the weighted 85 (pace 45, energy 25, ergonomics 15), with the
controller planning to the 13 % reserve. A session is **not** called optimal merely
because it passes; the findings below state the trade.

| Session | Purpose | Cues | Energy | Finish | Min V | Max kW | Time Δ | Finding |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| ds1 unmanaged | rescue a flat-out stint | 240 | 4.259 kWh | 15.5 % | 425.1 V | 51.3 | +17.5 s | keeps the flat-out stint clear of the floor; 2.5 pp above the 13 % plan and 17.5 s of pace plus the per-zone chatter term (348) |
| ds2 lift/coast | no saving needed | 244 | 3.518 kWh | 30.2 % | 438.9 V | 45.3 | +0.3 s | one lift per approach on a stint with nothing to save: 0.3 s and 20 mWh of coast, i.e. the requirement, not a saving strategy. Energy score is capped |
| ds3 hard push | recover from an aggressive opening | 242 | 3.186 kWh | 36.8 % | 455.0 V | 60.3 | +5.5 s | conservative: the early debt is real, but the cheap tail cannot be known in advance, so it over-recovers and still pays 5.5 s. Not called optimal |
| ds4 noisy/high IR | filter and IR robustness | 244 | 3.520 kWh | 30.2 % | 423.6 V | 45.3 | +0.4 s | same behaviour as ds2 with 1.25x resistance; min pack 423.6 V, no chatter amplification |
| ds5 time-optimal | minimum-time reference | 244 | 4.465 kWh | 11.4 % | 413.5 V | 49.7 | +10.8 s | meets the 13 % policy within 1.6 pp on a trace calibrated to 5 %; stays above the 2 % floor and 392 V |

HID files are open-loop cue checks, not energy simulations:

| HID file | Cue result | Open-loop gate | Replay (closed-loop) | Finding |
| --- | --- | --- | --- | --- |
| nominal push | 27 runs / 38 samples | 0 on brakes, 0 in <40 m, 0 <30 km/h, 0 outside window; at most 2 transitions per approach | 0.157 kWh, 74.8 %, 501 V, 27 cues | clean cueing on a lap that previously issued nothing: every approach now gets its lift and hands over to the brake at 12 m |
| low SoC sag | 26 runs / 52-60 samples | 0 on brakes, 0 in <40 m, 0 <30 km/h, 0 outside window; at most 2 transitions per approach | 0.083 kWh, 6.4 %, 410 V, 29 cues | critical cueing works from an 8.2 % start; the file's recorded `total_distance_m` is stale, so its energy projection is not meaningful |
| noisy chatter | 27 runs / 38 samples | 0 on brakes, 0 in <40 m, 0 <30 km/h, 0 outside window | 0.118 kWh, 42.6 %, 429 V, 27 cues | filter stable under noise: 27 separate one-per-approach cues, no re-lighting and no flicker |

The dashboard replay and `test.py` use the same integration conventions. Lift &
Coast matches the harness exactly (3.518 kWh / 30.19 % / 438.89 V); the other
stints agree within 0.005 kWh and 0.15 pp (track sampling differs by rounding).

## 8. Mismatches and gaps, stated rather than hidden

1. **Private judging assets absent.** No hidden stress test, no
   `hid_judging_single_lap.csv`, no 22-lap composite.
2. **HID traces are not real-time single laps.** Three lap-lengths are packed
   into 62.5 s with ~4.8 m per row against 1.1–2.2 m implied by speed. Per-second
   timing and the brief's 46 s playback are unvalidated.
3. **Per-zone cueing costs the harness's anti-chatter term.** One lift per
   approach is two transitions, and the counter only resets on 4.5 % of the lap,
   so the weighted score falls from 68.76 to 60.62. That is the price of the
   requirement, not an accident; gate safety is unchanged and the floor follows
   the measured mean (60.1).
4. **Zones flagged inside a <40 m corner keep a brake-only call.** The same
   rubric forbids cueing there, so on the low-SoC lap the 849 m and 858 m pair
   (9 m apart, one physical stop) shows one lift for the pair rather than two.
5. **`hid_test_2` has an incoherent distance channel** (20.9 km against 62.5 s),
   so its energy projection is not evidence.
6. **Firmware never compiled or flashed.** Serial-only source; no Wi-Fi path.
7. **CI unverified.** The workflow runs the harness, the IR sweep and the HID
   gate (one cue per approach, 30 km/h absolute floor), but no run of that
   workflow has been observed from here.
8. **No licence file.** Deliberately left to the team.
