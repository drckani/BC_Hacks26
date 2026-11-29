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
| Finish SoC | >= 2.0 % | 9.7 % (ds5) | pass, all five |
| Terminal voltage | >= 392.0 V | 407.3 V nominal, 394.9 V at IR ×1.25 (ds5) | pass, all five at both scales |
| DC bus power | <= 75.0 kW | 60.3 kW (ds3) | pass, all five |

`python test.py --strategy team_submission.py --json-out results.json` → 5/5
PASS, weighted 65.18. `python scripts/stress_ir_sweep.py --scales 1.0 1.25` →
`gate failures by IR: {'1.0': [], '1.25': []}`. Scales above ×1.25 were not
re-run, so no claim is made for them.

## 3. Strategy behaviour the brief asks for (Brief §1, §4)

| Requirement | Status | Evidence |
| --- | --- | --- |
| Dynamic energy budgeting, not a fixed profile | met | `energy/budget.py` (distance-normalised allowance), `energy/predictor.py` (4 km energy-per-metre extrapolation), `planning/lift_planner.py` |
| One planned finish target, used consistently | met | `core/constants.py::TARGET_FINISH_SOC_PCT = 13.0` feeds the budget, predictor prior, voltage forecast, replay `session.budget`, `/api/v1/strategy` and the dashboard. The replay cache is fingerprinted by the strategy descriptor, so a policy change cannot serve the old 5 % payload |
| Notify the driver to lift, at 10 Hz | met on the replay product | the cockpit plays the same 10 Hz replay the harness scores; the HID replay script calls `step()` at 10 Hz. There is no live socket any more |
| Dashboard and judging model agree | met for all five stints | the replay plant integrates the recorded signed energy delta (including regen) and the measured-current strategy voltage, exactly as `test.py` does. Lift & Coast reproduces 3.538 kWh / 29.81 % / 438.49 V, matching the harness summary |
| Lift 15–35 m before heavy braking | met on saving stints, not on a nominal lap | lift point = 14 m + 0.12 m per km/h over reference + energy share; measured lifts on saving stints are 25–85 m. On a no-save lap the 14 m marker is at 61–77 km/h and is suppressed by the 90 km/h arming floor |
| Cue every braking zone, earlier for hairpins | **not met on the nominal-push/noisy laps** | saving stints give one cue per approach; nominal and noisy laps give none after the floor is enforced. See the mismatch section |
| No regen assumed | met | `core/constants.py`; the budget charges traction energy only |
| Complete 22 laps at maximum speed within limits | met on all five public stints | pace term: 45/45 on ds2–ds4, 30.82 (ds1), 32.37 (ds5) |
| Runs against the 588 V / 392 V / 5.04 kWh / 75 kW envelope | met | `core/constants.py`, `core/vehicle.py`, OCV table in `core/constants.py` |

## 4. HMI plan (README §3.4, Brief §4)

| Requirement | Status | Evidence |
| --- | --- | --- |
| Physical cueing interface | **not verified on hardware** | `firmware/esp32_lift_bar/esp32_lift_bar.ino` is serial-only source. No board or toolchain here: never compiled or flashed. No Wi-Fi transport and no host bridge exist |
| Real-time simulated cockpit | met for replay | `frontend/src/components/cockpit/CockpitView.tsx` renders the same replay payload as the dashboard. The Live tab, `LiveView`, `useLiveFeed` and `/api/v1/live` were removed |
| Cue clearly inside the 10–85 m approach | met | every cue *starts* inside the window; a lift that began there may continue to the braking zone as the car slows |
| Immediate clear when `brake_pct > 0` | met with a 0.5 % noise floor | `_suppression_reason` clears on the same tick; 0 cue samples on the brakes across all three HID files |
| Immediate clear inside `corner_radius_m < 40 m` | met | 0 cue samples in sub-40 m corners |
| Speed condition: no cue below 90 km/h on the nominal-push case | met, trivially | the nominal trace now has 0 cues and therefore 0 sub-90 cues; the gate fails the run if any appear. Before this change the same lap lit 9 markers at 61–77 km/h |
| No chatter under sensor noise | met | `hid_test_3_noisy_chatter.csv`: 0 cues, 0 transitions. `hid_test_2`: 24–25 cues in 36 approaches, at most one per approach |
| End-of-stint awareness (< 5 % SoC, voltage floor) | met | `status`/`fault_reason`, `ENERGY_CRITICAL`, critical voltage pressure in `energy/voltage_model.py` |

### HID replay, all three public files (`scripts/hid_replay_check.py`)

| file | cue samples | runs | transitions | approaches | on brakes | in <40 m | <90 km/h |
| --- | --- | --- | --- | --- | --- | --- | --- |
| hid_test_1_nominal_push | 0 | 0 | 0 | 36 | 0 | 0 | 0 |
| hid_test_2_low_soc_sag | 64–65 | 24–25 | 48–50 | 36 | 0 | 0 | 64–65 |
| hid_test_3_noisy_chatter | 0 | 0 | 0 | 36 | 0 | 0 | 0 |

The low-SoC lap legitimately cues below 90 km/h because its arming floor is
40 km/h (45 critical); the gate checks that it never goes below the 30 km/h
absolute floor, which it does not. Both `total_laps=1` and `total_laps=22`
pass.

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
| ds1_unmanaged | 30.82 | 18.95 | 0.87 | 50.65 |
| ds2_lift_coast | 45.00 | 25.00 | 7.42 | 77.42 |
| ds3_hard_push | 44.79 | 25.00 | 2.88 | 72.67 |
| ds4_noisy_ir | 45.00 | 25.00 | 7.43 | 77.43 |
| ds5_time_optimal | 32.37 | 12.07 | 1.26 | 45.71 |
| **weighted** | | | | **65.18** |

Saving stints still pay the anti-chatter term: the harness resets its counter
only where the next brake is more than 90 m away (4.5 % of the lap), so one cue
per approach cannot score there. The two no-save stints improved from 70.62 to
77.4 precisely because the arming floor removed their pointless markers.

### HMI part, 15 points (self-assessment, not judges')

| criterion | points | why |
| --- | --- | --- |
| Clarity & peripheral legibility | 3.5 / 5 | five distinct states, colour + text, purple lift lamp; **not** looked at on real LEDs in daylight or through a visor |
| Cue stability & ergonomics | 4.5 / 5 | zero on-brake and tight-corner cues, at most one cue per approach, no re-light within 1 s, no flicker on the noisy lap |
| Integration & real-time responsiveness | 4.0 / 5 | deterministic replay API, descriptor-fingerprinted cache, 56 tests; the serial/ESP32 leg is untested |

**Self-assessed total: 65.18 + 12.0 = 77.18 / 100.** The 85 is measured; the 12
is our reading of our own HMI and the judges may see it differently.

## 7. Per-session behaviour audit

The objective used here is the published one: clear the 2 % / 392 V / 75 kW gates
first, then maximise the weighted 85 (pace 45, energy 25, ergonomics 15), with the
controller planning to the 13 % reserve. A session is **not** called optimal merely
because it passes; the findings below state the trade.

| Session | Purpose | Cues | Energy | Finish | Min V | Max kW | Time Δ | Finding |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| ds1 unmanaged | rescue a flat-out stint | 178 | 4.178 kWh | 17.1 % | 426.9 V | 51.3 | +12.5 s | direction correct: avoids the original -1.8 % failure, but leaves 4 pp above the 13 % plan and pays 13 s for it |
| ds2 lift/coast | no saving needed | 19 | 3.538 kWh | 29.8 % | 438.5 V | 45.3 | 0.0 s | nominal high-speed markers only; no energy or time penalty. Energy score is capped, not evidence of extra saving |
| ds3 hard push | recover from an aggressive opening | 95 | 3.355 kWh | 33.4 % | 451.7 V | 60.3 | +3.1 s | conservative: early debt is real, but the cheap tail cannot be known in advance, so it over-recovers 20 pp and still pays 3 s. Not called optimal |
| ds4 noisy/high IR | filter and IR robustness | 22 | 3.539 kWh | 29.8 % | 423.2 V | 45.3 | 0.0 s | same behaviour as ds2 with 1.25x resistance; no chatter amplification |
| ds5 time-optimal | minimum-time reference | 223 | 4.552 kWh | 9.7 % | 407.6 V | 49.7 | +11.4 s | **misses the 13 % policy target by 3.3 pp** on a trace calibrated to 5 %; stays above the 2 % floor and 392 V. More saving would trade pace for a reserve the driver cannot use |

HID files are open-loop cue checks, not energy simulations:

| HID file | Cue result | Open-loop gate | Replay (closed-loop) | Finding |
| --- | --- | --- | --- | --- |
| nominal push | 0 cues | 0 on brakes, 0 in <40 m, 0 below 90 km/h, 0 outside window | 0.157 kWh, 74.8 %, 501 V | **does not meet the file's "clean cueing" purpose**: its 14 m markers sit at 61-77 km/h, below the declared 90 km/h nominal floor. The trace and the brief conflict; no cue is the honest result |
| low SoC sag | 24-25 runs / 64-65 samples | 0 on brakes, 0 in <40 m, 0 <30 km/h, 0 outside window; at most 2 transitions per approach | 0.083 kWh, 6.4 %, 410 V | critical cueing works from an 8.2 % start; the file's recorded `total_distance_m` is stale, so its energy projection is not meaningful |
| noisy chatter | 0 cues | 0 violations | 0.118 kWh, 42.6 %, 429 V | filter stable, but the file provides no positive cue evidence; its purpose is only trivially observed |

The dashboard replay and `test.py` now use the same integration conventions. Lift &
Coast matches the harness exactly (3.538 kWh / 29.81 % / 438.49 V); the other stints
agree within 0.005 kWh and 0.15 pp (track sampling differs by rounding).

## 8. Mismatches and gaps, stated rather than hidden

1. **Private judging assets absent.** No hidden stress test, no
   `hid_judging_single_lap.csv`, no 22-lap composite.
2. **HID traces are not real-time single laps.** Three lap-lengths are packed
   into 62.5 s with ~4.8 m per row against 1.1–2.2 m implied by speed. Per-second
   timing and the brief's 46 s playback are unvalidated.
3. **Nominal-push and noisy laps now produce no cue.** Their 14 m marker sits at
   61–77 km/h, below the 90 km/h arming floor. Enforcing the floor is the honest
   fix, but it means the per-zone-cue requirement is **not** met on those laps;
   only the saving lap demonstrates cue placement.
4. **`hid_test_2` has an incoherent distance channel** (20.9 km against 62.5 s),
   so its energy projection is not evidence.
5. **Firmware never compiled or flashed.** Serial-only source; no Wi-Fi path.
6. **CI unverified.** The workflow now runs the harness, the IR sweep and the
   HID gate (one cue per approach, 90 km/h nominal floor), but no run of that
   workflow has been observed from here.
7. **No licence file.** Deliberately left to the team.
