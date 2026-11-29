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
  const counts = summary.lapStatusCounts;
  const statusSummary = `${counts.GREEN} green · ${counts.YELLOW} yellow · ${counts.RED} red · ${counts.PARTIAL} partial`;

  return (
    <div className="space-y-1">
      <div className="eyebrow px-0.5">Stint result — at the flag</div>
      <div className="grid grid-cols-2 gap-px border border-line bg-line md:grid-cols-4">
      <Metric
        label="Finish SoC (final)"
        value={formatPercent(summary.finishSocPct)}
        note={`base ${formatPercent(summary.baselineFinishSocPct)}`}
        tone={summary.finishSocPct >= strategy.targetFinishSocPct ? "good" : summary.finishSocPct >= strategy.limits.minFinishSocPct ? "warn" : "bad"}
      />
      <Metric
        label="Energy used (stint)"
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
        note={`${summary.cueCount} cue runs`}
      />
      <Metric
        label="Stint time Δ"
        value={formatSigned(delta, 1, " s")}
        note={`${formatNumber(summary.durationS, 1)} s total`}
        tone={delta <= 3 ? "good" : "warn"}
      />
      <Metric
        label="Peak replay power"
        value={`${formatNumber(summary.maxPowerKw, 1)} kW`}
        note={`replay simulation · limit ${formatNumber(strategy.limits.maxDcPowerKw, 0)} kW`}
      />
      <Metric
        label="Final strategy confidence"
        value={formatPercent(summary.confidencePct, 0)}
        note={statusSummary}
        tone={summary.confidencePct >= 70 ? "good" : "warn"}
      />
      <Metric
        label="Stint cue compliance"
        value={summary.cuesEvaluated > 0 ? formatPercent(summary.compliancePct ?? 0, 0) : "N/A"}
        note={summary.cuesIssued === 0 ? "no cues issued" : `${summary.cuesAnswered}/${summary.cuesEvaluated} evaluated · ${summary.cuesIssued} issued`}
        tone={summary.cuesEvaluated > 0 ? (summary.compliancePct ?? 0) >= 80 ? "good" : "warn" : "neutral"}
      />
      <Metric
        label="Finish verdict"
        value={summary.finishVerdict}
        note={`${formatNumber(summary.averagePaceKmh, 0)} km/h avg pace`}
        tone={summary.canFinish ? "good" : "bad"}
      />
      </div>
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
