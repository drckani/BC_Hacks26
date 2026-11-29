import { motion } from "framer-motion";
import type { EnergyBudget, ReplayFrame, StrategyDescriptor } from "@shared/contracts";
import { Panel } from "@/components/primitives/Panel";
import { deriveEnergy, metricOrUnavailable } from "@/lib/energy";
import { formatNumber, formatPercent, formatSigned } from "@/lib/format";

interface EnergyLedgerProps {
  frame: ReplayFrame;
  budget: EnergyBudget;
  strategy: StrategyDescriptor;
}

/**
 * The books: what has been spent, what is left, and how far the projection is
 * from the reserve the stint is planned around. Every number is derived from
 * the frame or the session budget.
 */
export function EnergyLedger({ frame, budget, strategy }: EnergyLedgerProps) {
  const energy = deriveEnergy(frame, budget, strategy.limits.cutoffVoltageV);
  // The bar measures the budget itself: empty at the start line, full when the
  // stint has spent the energy that lands it on the target reserve.
  const clampPct = (value: number) => Math.max(0, Math.min(106, value));
  const used = clampPct((energy.usedKwh / Math.max(1e-6, energy.budgetTotalKwh)) * 100);
  const projectedUsedKwh =
    ((budget.startSocPct - frame.predictedFinishSocPct) / 100) * budget.capacityKwh;
  const projected = clampPct((projectedUsedKwh / Math.max(1e-6, energy.budgetTotalKwh)) * 100);
  const deficit = frame.energyDeficitKwh > 0.005;
  const marginTone =
    frame.predictedFinishSocPct >= budget.targetFinishSocPct
      ? "text-accent"
      : frame.predictedFinishSocPct >= budget.reserveFloorPct
        ? "text-caution"
        : "text-critical";

  return (
    <Panel
      title="Energy ledger"
      action={
        <span className={`text-[10px] uppercase tracking-[0.16em] ${deficit ? "text-caution" : "text-accent"}`}>
          {deficit ? "over plan" : "on plan"}
        </span>
      }
    >
      <div className="relative h-7 w-full overflow-hidden border border-line bg-surface">
        <motion.div
          className={`absolute inset-y-0 left-0 ${deficit ? "bg-caution/50" : "bg-accent/40"}`}
          animate={{ width: `${used}%` }}
          transition={{ type: "spring", stiffness: 120, damping: 26 }}
        />
        <motion.div
          className="absolute inset-y-0 w-[2px] bg-caution"
          animate={{ left: `${projected}%` }}
          transition={{ type: "spring", stiffness: 100, damping: 28 }}
          title="projected finish"
        />
        <motion.div
          className="absolute inset-y-0 w-[2px] bg-ink"
          animate={{ left: `${used}%` }}
          transition={{ type: "spring", stiffness: 140, damping: 24 }}
          title="spent so far"
        />
        <span className="absolute bottom-0.5 left-1.5 text-[9px] uppercase tracking-[0.1em] text-ink">
          spent {formatNumber(energy.usedKwh, 2)} kWh
        </span>
        <span className="absolute bottom-0.5 right-1.5 text-[9px] uppercase tracking-[0.1em] text-ink-faint">
          budget {formatNumber(energy.budgetTotalKwh, 2)} kWh
        </span>
      </div>

      <div className="mt-3 grid grid-cols-2 gap-x-4 gap-y-2.5 sm:grid-cols-3 xl:grid-cols-4">
        <Stat label="Projected finish (now)" value={formatPercent(frame.predictedFinishSocPct)} tone={marginTone} note={`at cursor · target ${formatPercent(budget.targetFinishSocPct)}`} />
        <Stat label="Energy used so far" value={`${formatNumber(energy.usedKwh, 2)} kWh`} note={`${formatPercent(energy.budgetUsedPct, 0)} of budget at cursor`} />
        <Stat label="Remaining budget" value={`${formatNumber(energy.remainingKwh, 2)} kWh`} tone={energy.remainingKwh < 0 ? "text-critical" : "text-ink"} note="usable energy left" />
        <Stat label="Budget deviation" value={formatSigned(frame.budgetDeviationKwh, 3, " kWh")} tone={deficit ? "text-caution" : "text-ink"} note={frame.budgetStatus.replace("_", " ").toLowerCase()} />
        <Stat label="Energy margin" value={formatSigned(energy.energyMarginKwh, 3, " kWh")} tone={energy.energyMarginKwh < 0 ? "text-caution" : "text-accent"} note="vs target reserve" />
        <Stat label="Voltage margin" value={metricOrUnavailable(energy.voltageMarginV, " V", 1)} tone={energy.voltageMarginV < 15 ? "text-critical" : energy.voltageMarginV < 30 ? "text-caution" : "text-ink"} note={`cutoff ${formatNumber(strategy.limits.cutoffVoltageV, 0)} V`} />
        <Stat label="Energy / lap" value={`${formatNumber(frame.energyPerLapKwh, 3)} kWh`} note="allowance per lap" />
        <Stat label="This lap delta" value={formatSigned(frame.lapDeltaKwh, 3, " kWh")} tone={frame.lapDeltaKwh > 0.012 ? "text-caution" : "text-accent"} note={(frame.learningStatus ?? "on plan").toLowerCase().replace("_", " ")} />
        <Stat label="Learned lift offset" value={formatSigned(frame.learnedBiasM, 0, " m")} note={`streak ${frame.learningStreak}`} />
        <Stat label="Laps remaining" value={String(frame.lapsRemaining)} note={`${formatNumber(frame.energyPerLapKwh, 3)} kWh per lap`} />
        <Stat label="Stint cue compliance" value={formatPercent(frame.compliancePct, 0)} tone={frame.compliancePct >= 80 ? "text-accent" : "text-caution"} note="cues answered to this frame" />
        <Stat label="Confidence at cursor" value={formatPercent(frame.confidencePct, 0)} tone={frame.confidencePct >= 70 ? "text-ink" : "text-caution"} note="governor maturity now" />
        <Stat label="Pack voltage" value={metricOrUnavailable(frame.voltageV, " V", 1)} note={`${formatNumber(frame.currentA, 0)} A · ${formatNumber(frame.powerKw, 1)} kW`} />
        <Stat
          label="Next lift"
          value={
            frame.liftCue
              ? `NOW · ${Math.round(frame.remainingLiftM)} m`
              : frame.saveRequired
                ? `${Math.round(frame.liftDistanceM)} m`
                : "Not required"
          }
          tone={frame.liftCue ? "text-caution" : frame.saveRequired ? "text-ink" : "text-accent"}
          note={
            frame.liftCue
              ? "before braking zone"
              : frame.saveRequired
                ? "before braking zone"
                : "projection at or above target"
          }
        />
      </div>

      <div className="mt-3 flex items-center gap-3 border-t border-line pt-2.5">
        <span className="eyebrow shrink-0">Confidence</span>
        <div className="h-1 flex-1 bg-line">
          <motion.div
            className="h-full bg-data"
            animate={{ width: `${Math.max(0, Math.min(100, frame.confidencePct))}%` }}
            transition={{ type: "spring", stiffness: 80, damping: 20 }}
          />
        </div>
        <span className="tabular text-[11px] text-ink-muted">{formatPercent(frame.confidencePct, 0)}</span>
      </div>
    </Panel>
  );
}

function Stat({
  label,
  value,
  note,
  tone = "text-ink",
}: {
  label: string;
  value: string;
  note: string;
  tone?: string;
}) {
  return (
    <div>
      <div className="eyebrow text-[9px]">{label}</div>
      <div className={`tabular mt-0.5 text-[14px] ${tone}`}>{value}</div>
      <div className="text-[9px] uppercase tracking-[0.04em] text-ink-faint">{note}</div>
    </div>
  );
}
