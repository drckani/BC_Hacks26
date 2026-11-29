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
  /** Pulse periods for the purple (lift) and red (brake) cues, in seconds. */
  cuePulsePeriodsS: [number, number];
  learning: LearningDescriptor;
  availableSessions: { id: string; label: string }[];
}

export interface LearningDescriptor {
  toleranceKwh: number;
  baseStepM: number;
  escalation: number;
  maxBiasM: number;
  confidenceLaps: number;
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
  /** Replay DC power input used by the judging simulation; not V × I power. */
  powerKw: number;
  /** Electrical power calculated from the voltage and current shown in this frame. */
  powerViKw: number;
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
  /** Share of resolved cue outcomes answered by this frame; null before any outcome resolves. */
  compliancePct: number | null;
  /** Cue outcomes whose response window has closed by this frame. */
  cuesEvaluated: number;
  cuesIssued: number;
  cuesAnswered: number;
  cueIssued: boolean;
  /** Result of the cue that started on this frame; null when no cue starts. */
  cueObeyed: 0 | 1 | null;
  /** Absolute lap distance of the upcoming braking zone (metres). */
  nextBrakeAtM: number;
  /** 1 when the driver must be on the brakes now (red lamp). */
  brakeCue: 0 | 1;
  /** Metres before the braking zone at which the lift point sits. */
  liftLeadM: number;
  /** Metres from here to that lift point; negative once it is behind. */
  distToLiftPointM: number;
  /** Offset this braking zone has learned from its own lap history. */
  liftPointOffsetM: number;
  /** Laps of evidence behind the learned offset. */
  liftPointLaps: number;
  /** True once the offset is frozen because the corner is on plan. */
  liftPointSettled: boolean;
  /** Push -> lift -> brake -> corner -> push, in that order. */
  drivePhase: "PUSH" | "LIFT" | "BRAKE" | "CORNER";
  /** The single purple lamp: 1 only after the lift point and before braking. */
  driverLift: 0 | 1;
  /** Learned lap-to-lap lift offset (positive = earlier). */
  learnedBiasM: number;
  lapPlannedKwh: number;
  lapActualKwh: number;
  /** Current-lap energy deviation from plan (kWh, positive = over). */
  lapDeltaKwh: number;
  /** Consecutive overspent laps. */
  learningStreak: number;
  learningStatus: "ON_PLAN" | "OVERSPENT" | "UNDERSPENT";
  learningAdjustmentM: number;
  learningConfidencePct: number;
  /** Why the strategy is in its current state. */
  explainCause: string;
  explainAction: string;
  /** Energy the recommended correction is expected to save (kWh). */
  expectedRecoveryKwh: number;
  /** Lap time the correction is expected to cost (s). */
  expectedTimeLossS: number;
  confidenceReason: string;
  energyPerLapKwh: number;
  remainingBudgetKwh: number;
  canFinish: boolean;
  finishVerdict: "PUSH" | "SAVE" | "HOLD" | "CRITICAL";
  averagePaceKmh: number;
  /** Index of the last completed corner for the strategy-delta toast. */
  cornerIndex: number;
  cornerDeltaKwh: number;
  cornerCompliancePct: number;
  /** Metres travelled since that corner ended. */
  cornerDistanceM: number;
  /** Laps still to run, including the current one. */
  lapsRemaining: number;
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

export type LapStatus = "GREEN" | "YELLOW" | "RED" | "PARTIAL";

export interface LiftEvent {
  index: number;
  timeS: number;
  lapDistanceM: number;
  plannedM: number;
  actualM: number | null;
  offsetM: number | null;
  responseS: number | null;
  kind: "ON_PLAN" | "EARLY" | "LATE" | "MISSED";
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
  socUsedPct: number;
  averagePowerKw: number;
  peakPowerKw: number;
  liftEvents: number;
  brakeEvents: number;
  strategyChanges: number;
  compliancePct: number | null;
  cuesIssued: number;
  cuesEvaluated: number;
  cuesAnswered: number;
  deltaTargetKwh: number;
  status: LapStatus;
  liftTimeline: LiftEvent[];
}

export interface TrackPoint {
  distanceM: number;
  xM: number;
  zM: number;
  /** Elevation of the asphalt at this sample, metres. */
  yM?: number;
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
  confidencePct: number;
  learningBiasM: number;
  finishVerdict: "PUSH" | "SAVE" | "HOLD" | "CRITICAL";
  canFinish: boolean;
  averagePaceKmh: number;
  /** Every lap is in exactly one bucket; the four counts sum to lapCount. */
  lapStatusCounts: Record<LapStatus, number>;
  /** Stint compliance (answered / evaluated outcomes); null when none were evaluated. */
  compliancePct: number | null;
  cuesEvaluated: number;
  cuesAnswered: number;
  cuesIssued: number;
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
  /** Wire-format version of the replay payload; the cockpit refuses older ones. */
  replaySchema: number;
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
