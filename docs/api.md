# API

Base prefix: `/api/v1`. Read-only, JSON, gzip-enabled. Interactive schema at
`/docs` when the backend is running.

## `GET /health`

```json
{ "status": "ok", "strategyVersion": "1.3.0", "datasetsAvailable": true, "sessionsAvailable": 8 }
```

## `GET /sessions`

Lists the catalogue. Sessions are files on disk, not hard-coded runs; a missing
dataset is reported with `"available": false` and does not break the UI.

```json
[
  {
    "id": "unmanaged-flatout",
    "label": "Unmanaged Flat-Out",
    "description": "Full-attack baseline that exhausts the pack before the flag.",
    "kind": "stint",
    "available": true,
    "lapCount": 22,
    "sampleCount": 13750,
    "durationS": 1440.5,
    "startSocPct": 93.5
  }
]
```

## `GET /strategy`

Returns the engine's full tuning surface, used by the dashboard to explain each
decision.

## `GET /sessions/{id}/replay`

Returns one complete, pre-computed replay. Both interfaces consume this single
payload, so they are always synchronised.

```jsonc
{
  "session":   { "id": "...", "kind": "stint", "lapCount": 22, "startLap": 1,
                 "sampleRateHz": 10, "durationS": 1440.5, ... },
  "frames":    [ /* one object per 100 ms sample, see below */ ],
  "laps":      [ { "lap": 1, "durationS": 51.2, "energyKwh": 0.19, "liftDutyPct": 6.4,
                   "minVoltageV": 448.1, "minSocPct": 89.4, "averageSpeedKmh": 70.2,
                   "cueTransitions": 2, "complete": true,
                   "compliancePct": 100.0, "cuesIssued": 1, "cuesEvaluated": 1,
                   "cuesAnswered": 1 } ],
  "summary":   { "finishSocPct": 6.23, "baselineFinishSocPct": 0.11,
                 "energyKwh": 4.4, "baselineEnergyKwh": 4.71,
                 "minVoltageV": 395.0, "maxPowerKw": 61.4,
                 "liftDutyPct": 6.8, "cueCount": 240,
                 "lapStatusCounts": { "GREEN": 14, "YELLOW": 6, "RED": 2, "PARTIAL": 0 },
                 "compliancePct": 92.1, "cuesAnswered": 221, "cuesEvaluated": 240,
                 "cuesIssued": 240, ... },
  "track":     { "lengthM": 994, "points": [...], "zones": [...], "corners": [...] },
  "strategy":  { "version": "1.3.0", "targetFinishSocPct": 13.0, "approachWindowM": [10, 85],
                 "liftBandM": [10, 85], "baseLiftM": 22, "minCueSpeedKmh": 30,
                 "governor": { ... }, ... }
}
```

### Frame

| Field | Type | Meaning |
| --- | --- | --- |
| `timeS` | number | simulated stint time |
| `lap`, `lapDistanceM`, `totalDistanceM` | number | position |
| `speedKmh`, `throttlePct`, `brakePct` | number | driver/vehicle state |
| `socPct`, `voltageV`, `currentA` | number | state of charge and pack telemetry |
| `powerKw` | number | replay power input used by the judging simulation |
| `powerViKw` | number | electrical power calculated from displayed voltage × current |
| `cumEnergyKwh` | number | consumed energy |
| `predictedFinishSocPct` | number | strategy projection |
| `mode` | `PUSH \| LIFT_COAST \| ENERGY_CRITICAL` | strategy mode |
| `driverCue` | `GREEN \| YELLOW \| RED` | driver intent state |
| `cueLabel`, `cueSeverity`, `pulsePeriodS` | string/number | HMI presentation contract |
| `liftCue` | `0 \| 1` | what the BC Hacks adapter would return |
| `reason` | string | human-readable rule that fired |
| `budgetDeviationKwh`, `budgetStatus`, `saveRequired` | number/enum/bool | budgeting state |
| `inLiftWindow`, `distToNextBrakeM`, `cornerRadiusM`, `brakingZone`, `sector` | | spatial context |
| `baselineSocPct`, `baselineEnergyKwh`, `baselineSpeedKmh`, `baselineVoltageV` | number | unmanaged comparison run |
| `gLat`, `gLong` | number | lateral / longitudinal acceleration in g, derived from curvature and the plant step |
| `liftDistanceM`, `remainingLiftM` | number | distance to the next braking zone and the coast still requested at this instant |
| `liftLeadM`, `distToLiftPointM` | number | latched lift point for this approach (metres before the zone) and the distance left to it (negative once passed) |
| `drivePhase` | `PUSH \| LIFT \| BRAKE \| CORNER` | the sequence the driver is shown; `BRAKE` is never published without `LIFT` ahead of it |
| `driverLift` | `0 \| 1` | the purple lamp: 1 only between the lift point and the brake handover |
| `liftPointOffsetM`, `liftPointLaps`, `liftPointSettled` | number/bool | reserved per-zone learning fields; currently 0 / 0 / false because the planner learns one stint-wide bias (`learnedBiasM`) |
| `energyDeficitKwh`, `expectedEnergyKwh` | number | deviation from plan and the allowance at this distance |
| `confidencePct` | number | governor confidence **at this frame** |
| `compliancePct` | number or null | share of resolved cue outcomes answered **by this frame**; null until an outcome resolves |
| `cueIssued` | boolean | true on the frame a new cue begins |
| `cuesIssued`, `cuesEvaluated`, `cuesAnswered` | number | cumulative issued, resolved, and answered cue counts at this frame |
| `cueObeyed` | `0 \| 1 \| null` | final result attached to its onset frame for lap attribution; it is retrospective |
| `nextBrakeAtM` | number | absolute lap distance of the next braking zone |

`session.budget` carries the figures that do not change during the stint:

```json
{ "capacityKwh": 5.04, "usableKwh": 4.06, "targetFinishKwh": 0.655,
  "lapBudgetKwh": 0.185, "targetFinishSocPct": 13.0, "reserveFloorPct": 2.0,
  "startSocPct": 93.55, "trackLengthM": 994.0 }
```

`strategy.governor` exposes the adaptive loop's tuning (`deadbandKwh`,
`slewMPerS`, `gainMPerKwh`, `maturityS`) so the dashboard can explain it.

Times are simulated, not CSV timestamps: coasting costs time, so the replay's lap
times reflect the strategy's pace.

### Errors

| Status | Cause |
| --- | --- |
| 404 | unknown session id or dataset file missing |
| 422 | dataset exists but is unusable (missing required columns) |

## Caching

Replays are deterministic and cached in process memory per session. The disk
cache key includes a fingerprint of the strategy descriptor, so a policy or
tuning change rebuilds instead of serving a replay built by the old strategy.
The client also caches by session id, so switching sessions during briefing is
instant.
