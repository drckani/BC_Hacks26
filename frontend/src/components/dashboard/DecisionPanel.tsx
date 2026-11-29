import type { ReplayFrame, StrategyDescriptor } from "@shared/contracts";
import { Panel } from "@/components/primitives/Panel";
import { describeBudgetStatus } from "@/lib/energy";
import { formatNumber, formatPercent, formatSigned } from "@/lib/format";

interface DecisionPanelProps {
  frame: ReplayFrame;
  strategy: StrategyDescriptor;
}

/**
 * Explains the current cue in strategy terms, so a judge (or an engineer at
 * 3 a.m.) can see which rule fired and how much margin is left.
 */
export function DecisionPanel({ frame, strategy }: DecisionPanelProps) {
  const modeTone =
    frame.mode === "ENERGY_CRITICAL"
      ? "text-critical"
      : frame.mode === "LIFT_COAST"
        ? "text-caution"
        : "text-accent";

  return (
    <Panel
      title="Strategy decision"
      action={<span className={`text-[10px] uppercase tracking-[0.1em] ${modeTone}`}>{frame.mode.replace("_", " ")}</span>}
    >
      <p className="min-h-[34px] font-mono text-[11px] leading-relaxed text-ink">{frame.reason}</p>

      <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-2.5">
        <Row
          label="Projected finish"
          value={formatPercent(frame.predictedFinishSocPct)}
          note={`target ${formatPercent(strategy.targetFinishSocPct)}`}
          tone={frame.predictedFinishSocPct <= strategy.targetFinishSocPct ? "warn" : "good"}
        />
        <Row
          label="Budget deviation"
          value={formatSigned(frame.budgetDeviationKwh, 4, " kWh")}
          note={describeBudgetStatus(frame, strategy)}
          tone={frame.budgetStatus === "OVER_BUDGET" ? "warn" : "neutral"}
        />
        <Row
          label="Save mode"
          value={frame.saveRequired ? "ARMED" : "OFF"}
          note={`enter at ${formatPercent(strategy.saveEnterPressurePct)} pressure`}
          tone={frame.saveRequired ? "warn" : "neutral"}
        />
        <Row
          label="Approach"
          value={`${Math.round(frame.distToNextBrakeM)} m`}
          note={`window ${strategy.approachWindowM[0]}–${strategy.approachWindowM[1]} m`}
          tone={frame.inLiftWindow ? "warn" : "neutral"}
        />
      </dl>

      <div className="mt-3 grid grid-cols-4 gap-px border-t border-line pt-3">
        <Live label="Speed" value={formatNumber(frame.speedKmh, 0)} unit="km/h" />
        <Live label="Voltage" value={formatNumber(frame.voltageV, 1)} unit="V" />
        <Live label="Current" value={formatNumber(frame.currentA, 1)} unit="A" />
        <Live label="V × I power" value={formatNumber(frame.powerViKw, 1)} unit="kW" />
      </div>

      <div className="mt-3 space-y-1.5">
        <PedalBar label="Throttle" value={frame.throttlePct} color="var(--color-accent)" />
        <PedalBar label="Brake" value={frame.brakePct} color="var(--color-critical)" />
      </div>
    </Panel>
  );
}

function Row({
  label,
  value,
  note,
  tone = "neutral",
}: {
  label: string;
  value: string;
  note: string;
  tone?: "neutral" | "good" | "warn";
}) {
  const toneClass = tone === "good" ? "text-accent" : tone === "warn" ? "text-caution" : "text-ink";
  return (
    <div>
      <dt className="eyebrow">{label}</dt>
      <dd className={`tabular mt-0.5 text-[15px] ${toneClass}`}>{value}</dd>
      <dd className="text-[10px] uppercase tracking-[0.04em] text-ink-faint">{note}</dd>
    </div>
  );
}

function Live({ label, value, unit }: { label: string; value: string; unit: string }) {
  return (
    <div className="px-2 first:pl-0">
      <div className="eyebrow text-[9px]">{label}</div>
      <div className="tabular mt-0.5 text-[13px] text-ink">
        {value}
        <span className="ml-0.5 text-[9px] text-ink-faint">{unit}</span>
      </div>
    </div>
  );
}

function PedalBar({ label, value, color }: { label: string; value: number; color: string }) {
  return (
    <div className="flex items-center gap-2">
      <span className="w-14 text-[10px] uppercase tracking-[0.06em] text-ink-faint">{label}</span>
      <div className="h-1.5 flex-1 bg-line">
        <div className="h-full" style={{ width: `${Math.max(0, Math.min(100, value))}%`, backgroundColor: color }} />
      </div>
      <span className="tabular w-9 text-right text-[10px] text-ink-muted">{Math.round(value)}%</span>
    </div>
  );
}
