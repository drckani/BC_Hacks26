import type {
  EnergyBudget,
  ReplayFrame,
  StrategyDescriptor,
} from "@shared/contracts";
import { formatSigned } from "@/lib/format";

/**
 * Derived energy figures.
 *
 * Everything here is arithmetic on fields the API already computed from the
 * dataset and the strategy model. No value is invented; when an input is not
 * finite the formatter renders "Unavailable" instead.
 */
export interface DerivedEnergy {
  usedKwh: number;
  budgetTotalKwh: number;
  remainingKwh: number;
  targetFinishKwh: number;
  energyMarginKwh: number;
  voltageMarginV: number;
  lapBudgetKwh: number;
  budgetUsedPct: number | null;
  projectedFinishKwh: number;
}

export function deriveEnergy(
  frame: ReplayFrame,
  budget: EnergyBudget,
  cutoffVoltageV: number,
): DerivedEnergy {
  const budgetTotalKwh = budget.usableKwh;
  const usedKwh = frame.cumEnergyKwh;
  const targetFinishKwh = (budget.targetFinishSocPct / 100) * budget.capacityKwh;
  const projectedFinishKwh = (frame.predictedFinishSocPct / 100) * budget.capacityKwh;
  return {
    usedKwh,
    budgetTotalKwh,
    remainingKwh: budgetTotalKwh - usedKwh,
    targetFinishKwh,
    energyMarginKwh: projectedFinishKwh - targetFinishKwh,
    voltageMarginV: frame.voltageV - cutoffVoltageV,
    lapBudgetKwh: budget.lapBudgetKwh,
    budgetUsedPct: budgetTotalKwh > 0 ? (usedKwh / budgetTotalKwh) * 100 : null,
    projectedFinishKwh,
  };
}

export type Tone = "good" | "warn" | "bad" | "neutral";

export function describeBudgetStatus(frame: ReplayFrame, strategy: StrategyDescriptor): string {
  const deadband = Math.max(0.005, strategy.governor.deadbandKwh);
  if (Math.abs(frame.budgetDeviationKwh) <= deadband) {
    if (frame.predictedFinishSocPct < strategy.targetFinishSocPct - 0.5) {
      return "projection below target";
    }
    if (frame.predictedFinishSocPct > strategy.targetFinishSocPct + 0.5) {
      return "projection above target";
    }
    return "within target band";
  }
  return frame.budgetDeviationKwh > 0 ? "over energy allowance" : "under energy allowance";
}

export interface DecisionStage {
  key: string;
  label: string;
  value: string;
  hint: string;
  tone: Tone;
}

/**
 * The reasoning chain a judge reads. Each stage is a fact from the current
 * frame, ordered the way an engineer would say it out loud.
 */
export function buildDecisionStages(
  frame: ReplayFrame,
  strategy: StrategyDescriptor,
  budget: EnergyBudget,
): DecisionStage[] {
  // Compare against the governor's own deadband, otherwise the panel shouts
  // "reduce lift" about a deviation the controller is ignoring on purpose.
  const deadband = Math.max(0.005, strategy.governor.deadbandKwh);
  const overspend = frame.energyDeficitKwh > deadband;
  const underspend = frame.energyDeficitKwh < -deadband;
  const adjustmentM = frame.liftDistanceM - strategy.baseLiftM;
  const target = budget.targetFinishSocPct;
  const projected = frame.predictedFinishSocPct;

  const triggerTone: Tone = overspend ? "warn" : underspend ? "good" : "neutral";
  const projectedTone: Tone = projected < target - 0.5 ? "bad" : projected < target ? "warn" : "good";

  // Save mode can still be latched after the deviation has been paid back. The
  // panel must describe what the car is actually doing, not only the trend.
  const latchedHold = frame.saveRequired && underspend;

  const recovery = latchedHold
    ? {
        value: `Hold ${Math.round(frame.liftDistanceM)} m`,
        hint: "save mode latched — releases at a 6 % surplus",
        tone: "neutral" as Tone,
      }
    : overspend
    ? {
        value: `Increase lift to ${Math.round(frame.liftDistanceM)} m`,
        hint:
          adjustmentM >= 1
            ? `+${Math.round(adjustmentM)} m vs base ${Math.round(strategy.baseLiftM)} m`
            : `holding base ${Math.round(strategy.baseLiftM)} m while the trend settles`,
        tone: "warn" as Tone,
      }
    : underspend
      ? {
          value: `Reduce lift to ${Math.round(frame.liftDistanceM)} m`,
          hint: `${Math.round(adjustmentM)} m vs base — energy to spend`,
          tone: "good" as Tone,
        }
      : {
          value: `Hold ${Math.round(frame.liftDistanceM)} m`,
          hint: `inside the ±${strategy.governor.deadbandKwh.toFixed(2)} kWh deadband`,
          tone: "neutral" as Tone,
        };

  const nextLift = frame.liftCue === 1
    ? {
        value: "LIFT NOW",
        hint: `${Math.round(frame.remainingLiftM)} m of coast remaining`,
        tone: "warn" as Tone,
      }
    : frame.saveRequired
      ? {
          value: `${Math.round(frame.liftDistanceM)} m before braking`,
          hint: `armed · ${Math.round(frame.distToNextBrakeM)} m to the zone`,
          tone: "neutral" as Tone,
        }
      : {
          value: "Not required",
          hint: "projection is at or above target",
          tone: "good" as Tone,
        };

  return [
    {
      key: "trigger",
      label: "Energy vs plan",
      value: formatSigned(frame.energyDeficitKwh, 3, " kWh"),
      hint: `expected ${frame.expectedEnergyKwh.toFixed(2)} kWh by this distance`,
      tone: triggerTone,
    },
    {
      key: "projection",
      label: "Projected finish (now)",
      value: `${projected.toFixed(1)}%`,
      hint: `target ${target.toFixed(1)}% · reserve floor ${budget.reserveFloorPct.toFixed(1)}%`,
      tone: projectedTone,
    },
    {
      key: "recovery",
      label: "Recovery plan",
      value: recovery.value,
      hint: recovery.hint,
      tone: recovery.tone,
    },
    {
      key: "lift",
      label: "Next lift",
      value: nextLift.value,
      hint: nextLift.hint,
      tone: nextLift.tone,
    },
  ];
}

export function metricOrUnavailable(value: number, unit = "", digits = 1): string {
  if (!Number.isFinite(value)) return "Unavailable";
  const rounded = Number(value.toFixed(digits));
  return `${(rounded === 0 ? 0 : rounded).toFixed(digits)}${unit}`;
}
