import type { ReplaySummary, StrategyDescriptor } from "@shared/contracts";
import { formatNumber, formatPercent, formatSigned } from "@/lib/format";

interface SessionStripProps {
  summary: ReplaySummary;
  strategy: StrategyDescriptor;
}

/** Stint-level outcome: what the strategy bought, measured against the baseline. */
export function SessionStrip({ summary, strategy }: SessionStripProps) {
  const delta = summary.durationS - summary.baselineDurationS;
  const energySaved = summary.baselineEnergyKwh - summary.energyKwh;
  const socGain = summary.finishSocPct - summary.baselineFinishSocPct;

  return (
    <div className="grid grid-cols-2 gap-px border border-line bg-line md:grid-cols-4">
      <Metric
        label="Finish SoC"
        value={formatPercent(summary.finishSocPct)}
        note={`base ${formatPercent(summary.baselineFinishSocPct)}`}
        tone={summary.finishSocPct >= strategy.limits.minFinishSocPct ? "good" : "bad"}
      />
      <Metric
        label="Energy used"
        value={`${formatNumber(summary.energyKwh, 2)} kWh`}
        note={energySaved >= 0 ? `${formatNumber(energySaved, 2)} kWh saved` : `${formatNumber(-energySaved, 2)} kWh more`}
        tone={energySaved >= 0 ? "good" : "warn"}
      />
      <Metric
        label="SoC vs baseline"
        value={formatSigned(socGain, 1, "%")}
        note={`min ${formatNumber(summary.minVoltageV, 1)} V`}
        tone={socGain >= 0 ? "good" : "warn"}
      />
      <Metric
        label="Lift duty"
        value={formatPercent(summary.liftDutyPct)}
        note={`${summary.cueCount} cue activations`}
      />
      <Metric
        label="Stint time Δ"
        value={formatSigned(delta, 1, " s")}
        note={`${formatNumber(summary.durationS, 1)} s total`}
        tone={delta <= 3 ? "good" : "warn"}
      />
      <Metric
        label="Max DC power"
        value={`${formatNumber(summary.maxPowerKw, 1)} kW`}
        note={`limit ${formatNumber(strategy.limits.maxDcPowerKw, 0)} kW`}
      />
      <Metric
        label="Strategy confidence"
        value={formatPercent(summary.confidencePct, 0)}
        note={`${summary.lapsOnPlan} green · ${summary.lapsOffPlan} red`}
        tone={summary.confidencePct >= 70 ? "good" : "warn"}
      />
      <Metric
        label="Finish verdict"
        value={summary.finishVerdict}
        note={`${formatNumber(summary.averagePaceKmh, 0)} km/h avg pace`}
        tone={summary.canFinish ? "good" : "bad"}
      />
    </div>
  );
}

function Metric({
  label,
  value,
  note,
  tone = "neutral",
}: {
  label: string;
  value: string;
  note: string;
  tone?: "neutral" | "good" | "warn" | "bad";
}) {
  const toneClass =
    tone === "good"
      ? "text-accent"
      : tone === "warn"
        ? "text-caution"
        : tone === "bad"
          ? "text-critical"
          : "text-ink";
  return (
    <div className="bg-panel px-3.5 py-2.5">
      <div className="eyebrow">{label}</div>
      <div className={`tabular mt-1 text-lg ${toneClass}`}>{value}</div>
      <div className="mt-0.5 text-[10px] uppercase tracking-[0.05em] text-ink-faint">{note}</div>
    </div>
  );
}
