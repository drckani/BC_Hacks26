/**
 * Wire contracts shared by the platform API and its clients.
 *
 * These mirror the JSON produced by `GET /api/v1/sessions/{id}/replay`. Keeping
 * them in one file makes it impossible for the cockpit and the engineering
 * dashboard to disagree about what a frame contains.
 */

export type DriverCue = "GREEN" | "YELLOW" | "RED";

export type StrategyMode = "PUSH" | "LIFT_COAST" | "ENERGY_CRITICAL";

export type BudgetStatus = "UNDER_BUDGET" | "ON_TARGET" | "OVER_BUDGET";

export interface SessionInfo {
  id: string;
  label: string;
  description: string;
  kind: "stint" | "single-lap" | string;
  available: boolean;
  lapCount?: number | null;
  sampleCount?: number | null;
  durationS?: number | null;
  startSocPct?: number | null;
  error?: string | null;
}

export interface StrategyLimits {
  minFinishSocPct: number;
  cutoffVoltageV: number;
  maxDcPowerKw: number;
}

export interface StrategyDescriptor {
  version: string;
  controlPeriodS: number;
  targetFinishSocPct: number;
  reserveFloorPct: number;
  approachWindowM: [number, number];
  criticalApproachWindowM: [number, number];
  minCueSpeedKmh: number;
  minCornerRadiusM: number;
  saveEnterPressurePct: number;
  saveExitPressurePct: number;
  criticalSocPct: number;
  criticalVoltageV: number;
  filterAlpha: number;
  limits: StrategyLimits;
  /** Judged lift band [min, max] in metres before the braking zone. */
  liftBandM: [number, number];
  baseLiftM: number;
  governor: GovernorDescriptor;
  availableSessions: { id: string; label: string }[];
}

export interface GovernorDescriptor {
  deadbandKwh: number;
  smoothingAlpha: number;
  gainMPerKwh: number;
  maxAdjustM: number;
  slewMPerS: number;
  maturityS: number;
}

export interface ReplayFrame {
  index: number;
  timeS: number;
  lap: number;
  lapDistanceM: number;
  totalDistanceM: number;
  speedKmh: number;
  throttlePct: number;
  brakePct: number;
  socPct: number;
  voltageV: number;
  currentA: number;
  powerKw: number;
  cumEnergyKwh: number;
  predictedFinishSocPct: number;
  mode: StrategyMode;
  driverCue: DriverCue;
  cueLabel: string;
  cueSeverity: number;
  pulsePeriodS: number;
  liftCue: 0 | 1;
  reason: string;
  budgetDeviationKwh: number;
  budgetStatus: BudgetStatus;
  saveRequired: boolean;
  inLiftWindow: boolean;
  distToNextBrakeM: number;
  cornerRadiusM: number;
  brakingZone: number;
  sector: number;
  baselineSocPct: number;
  baselineEnergyKwh: number;
  baselineSpeedKmh: number;
  baselineVoltageV: number;
  /** Lateral acceleration derived from speed and track curvature (g). */
  gLat: number;
  /** Longitudinal acceleration derived from the plant step (g). */
  gLong: number;
  /** Distance before the next braking zone at which a lift is recommended. */
  liftDistanceM: number;
  /** Coasting still requested right now (metres). */
  remainingLiftM: number;
  /** Governor deviation: positive means more energy spent than planned. */
  energyDeficitKwh: number;
  /** Cumulative energy allowance at this distance. */
  expectedEnergyKwh: number;
  /** Confidence of the adaptive governor in its own projection (%). */
  confidencePct: number;
  /** Share of issued cues the recorded driver actually answered (%). */
  compliancePct: number;
  /** Absolute lap distance of the upcoming braking zone (metres). */
  nextBrakeAtM: number;
}

export interface EnergyBudget {
  capacityKwh: number;
  usableKwh: number;
  targetFinishKwh: number;
  lapBudgetKwh: number;
  targetFinishSocPct: number;
  reserveFloorPct: number;
  startSocPct: number;
  trackLengthM: number;
}

export interface LapSummary {
  lap: number;
  durationS: number;
  energyKwh: number;
  liftDutyPct: number;
  minVoltageV: number;
  minSocPct: number;
  averageSpeedKmh: number;
  cueTransitions: number;
  complete: boolean;
}

export interface TrackPoint {
  distanceM: number;
  xM: number;
  zM: number;
}

export interface TrackZone {
  index: number;
  startM: number;
  endM: number;
  minRadiusM: number;
  approachLengthM: number;
}

export interface TrackCorner {
  startM: number;
  endM: number;
  minRadiusM: number;
}

export interface TrackMap {
  lengthM: number;
  points: TrackPoint[];
  zones: TrackZone[];
  corners: TrackCorner[];
}

export interface ReplaySummary {
  lapCount: number;
  durationS: number;
  baselineDurationS: number;
  energyKwh: number;
  baselineEnergyKwh: number;
  finishSocPct: number;
  baselineFinishSocPct: number;
  minVoltageV: number;
  maxPowerKw: number;
  liftDutyPct: number;
  cueCount: number;
  predictedFinishSocPct: number;
  startSocPct: number;
  sampleRateHz: number;
}

export interface ReplaySession {
  id: string;
  label: string;
  description: string;
  kind: string;
  datasetFile: string;
  lapCount: number;
  startLap: number;
  sampleCount: number;
  sampleRateHz: number;
  durationS: number;
  baselineDurationS: number;
  budget: EnergyBudget;
}

export interface ReplayBundle {
  session: ReplaySession;
  frames: ReplayFrame[];
  laps: LapSummary[];
  summary: ReplaySummary;
  track: TrackMap;
  strategy: StrategyDescriptor;
}

export interface HealthResponse {
  status: string;
  strategyVersion: string;
  datasetsAvailable: boolean;
  sessionsAvailable: number;
}
