# API

Base prefix: `/api/v1`. Read-only, JSON, gzip-enabled. Interactive schema at
`/docs` when the backend is running.

## `GET /health`

```json
{ "status": "ok", "strategyVersion": "1.0.0", "datasetsAvailable": true, "sessionsAvailable": 8 }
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
    "sampleCount": 11242,
    "durationS": 1141.8,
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
                 "sampleRateHz": 10, "durationS": 1141.8, ... },
  "frames":    [ /* one object per 100 ms sample, see below */ ],
  "laps":      [ { "lap": 1, "durationS": 51.2, "energyKwh": 0.19, "liftDutyPct": 6.4,
                   "minVoltageV": 448.1, "minSocPct": 89.4, "averageSpeedKmh": 70.2,
                   "cueTransitions": 2, "complete": true } ],
  "summary":   { "finishSocPct": 6.23, "baselineFinishSocPct": 0.11,
                 "energyKwh": 4.4, "baselineEnergyKwh": 4.71,
                 "minVoltageV": 395.0, "maxPowerKw": 61.4,
                 "liftDutyPct": 7.3, "cueCount": 56, ... },
  "track":     { "lengthM": 994, "points": [...], "zones": [...], "corners": [...] },
  "strategy":  { "version": "1.0.0", "targetFinishSocPct": 5.0, "approachWindowM": [12, 82],
                 "liftBandM": [12, 90], "baseLiftM": 50, "governor": { ... }, ... }
}
```

### Frame

| Field | Type | Meaning |
| --- | --- | --- |
| `timeS` | number | simulated stint time |
| `lap`, `lapDistanceM`, `totalDistanceM` | number | position |
| `speedKmh`, `throttlePct`, `brakePct` | number | driver/vehicle state |
| `socPct`, `voltageV`, `currentA`, `powerKw` | number | electrical state |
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
| `liftDistanceM`, `remainingLiftM` | number | governor recommendation and coast left at this instant |
| `energyDeficitKwh`, `expectedEnergyKwh` | number | deviation from plan and the allowance at this distance |
| `confidencePct`, `compliancePct` | number | governor confidence and share of cues the driver answered |
| `nextBrakeAtM` | number | absolute lap distance of the next braking zone |

`session.budget` carries the figures that do not change during the stint:

```json
{ "capacityKwh": 5.04, "usableKwh": 4.61, "targetFinishKwh": 0.252,
  "lapBudgetKwh": 0.21, "targetFinishSocPct": 5.0, "reserveFloorPct": 2.0,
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

Replays are deterministic and cached in process memory per session. The client
also caches by session id, so switching sessions during briefing is instant.
