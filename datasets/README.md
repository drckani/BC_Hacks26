# Datasets

## Provenance

The CSVs checked in here are the **BC Hacks public reference set**, in the
challenge schema, not output from the generator. `track.csv` uses
`lap_distance_m` over 994 m (994 rows at 1 m spacing), with 15 separate braking
zones, `ref_brake_pct`, and the extra position/elevation/heading channels the car
model uses. The brief's 993.85 m competition lap is the normalization constant in
the harness, not the length of this CSV. The five stints have 13 750 rows each (22 laps at 10 Hz, 1 374.9 s),
and each HID trace has 626 rows. `.gitattributes` stops Git rewriting their line
endings.

We verified the schema, row counts, track length, zone count and durations
locally. No published checksum or hash accompanied the files, so we cannot
independently authenticate them against an organiser source. Results are
labelled **public-reference**, not official, throughout the docs.

`scripts/generate_datasets.py` is a **development** generator, not the source of
these files. It solves a schematic circuit and writes to `datasets_synthetic/`
with a different schema (`distance_m`, `approach_length_m`, 12 800 rows per
stint, 40-42 s HID laps). It refuses to write into `datasets/`.

How to tell which set you have:

| | reference (`datasets/`) | synthetic (`datasets_synthetic/`) |
| --- | --- | --- |
| track header | `lap_distance_m`, 13 columns | `distance_m`, 11 columns |
| track length | 994 m, 994 rows | 994 m, 994 rows |
| braking zones | 15 | 6 |
| stint rows | 13 750 | 12 943 |
| HID rows | 626 | ~402-419 |

A `distance_m` header, `approach_length_m` column or a short HID file means you
are looking at generated data, and `test.py` will refuse to score it.

## Trace durations, and where they disagree with the brief

- **Stints:** 13 750 samples, 0.0-1 374.9 s, 22 laps. This matches the brief.
- **HID traces:** 626 samples, timestamps 0.0-62.5 s at 0.1 s. They are **not**
  62.5 s of real driving. `lap_distance_m` wraps at rows 209 and 417, so each
  file carries three lap-lengths of distance inside 62.5 s, and the recorded
  speed (40-80 km/h) implies 1.1-2.2 m per row while the position channel
  advances ~4.8 m. The files are three spliced lap segments with compressed
  timestamps. Cue placement and suppression checks are still meaningful; the
  per-second timing (dwell, gap, "46 s playback") is not. The brief's private
  `hid_judging_single_lap.csv` is not in this repository.
- **`hid_test_2_low_soc_sag.csv` distance channel:** `total_distance_m`
  continues from the original stint (20 870.84 m) while `time_s` restarts at 0
  and `lap` stays 1. The strategy's distance-based energy projection therefore
  sees an incoherent distance on this trace. Cue suppression and speed checks
  are unaffected; its energy projections are not meaningful.

## What the harness needs

`test.py` (committed unmodified at the repository root) needs the five
`BC_Hacks_*.csv` stints and `track.csv`. The private
`BC_Hacks_hidden_judging_stress_test.csv` is **not** in this repository, so the
public harness runs five scenarios and the sixth private scenario is
unvalidated. It reconciles each stint to 22 laps, runs the unmodified baseline
and our strategy through the same proxy plant, and scores pace 45 / energy 25 /
ergonomics 15 = 85, with hard gates at 2 % SoC, 392 V and 75 kW.

## Files

| File | Stint | Notes |
| --- | --- | --- |
| `track.csv` | — | 994 m circuit, 1 m rows, 15 braking zones |
| `BC_Hacks_unmanaged_energy.csv` | 22 laps | full-attack baseline that exhausts the pack |
| `BC_Hacks_Lift_and_cost.csv` | 22 laps | balanced static lift-and-coast reference |
| `BC_Hacks_hard_push_and_recover_drive.csv` | 22 laps | early aggression, late re-budgeting |
| `BC_Hacks_noisy_data.csv` | 22 laps | higher internal resistance + bus sensor noise |
| `BC_Hacks_time_optimized.csv` | 22 laps | minimum-time reference, small reserve |
| `hid_test_1_nominal_push.csv` | 1 lap ×3 segments | 77.9 % → 73.8 % SoC nominal push |
| `hid_test_2_low_soc_sag.csv` | 1 lap ×3 segments | 8.1 % → 4.6 % critical reserve |
| `hid_test_3_noisy_chatter.csv` | 1 lap ×3 segments | noisy bus sensors, 44.9 % SoC |

## Regenerating the synthetic set

```bash
.venv/bin/python scripts/generate_datasets.py        # writes datasets_synthetic/
```

The generator is deterministic (fixed seed, bisection on pace), so the same
command reproduces the same files. It is for offline UI work only; it cannot
produce the challenge track or stints.

## Known gaps

- The HID timestamps are compressed (above), so per-second cue timing has not
  been validated against a true real-time judging playback.
- The private hidden scenario and `hid_judging_single_lap.csv` are unavailable.
- The synthetic circuit is schematic and its lap times are faster than a real FS
  stint; use it for interface work, not performance claims.
- No regenerative braking, thermal model or tyre degradation in either set.
