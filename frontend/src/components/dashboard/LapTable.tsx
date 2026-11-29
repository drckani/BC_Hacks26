import type { LapStatus, LapSummary } from "@shared/contracts";
import { Panel } from "@/components/primitives/Panel";
import { formatLap, formatNumber, formatPercent, formatSigned } from "@/lib/format";

interface LapTableProps {
  laps: LapSummary[];
  activeLap: number;
}

const STATUS_TONE: Record<LapStatus, string> = {
  GREEN: "text-accent",
  YELLOW: "text-caution",
  RED: "text-critical",
  PARTIAL: "text-ink-faint",
};

const STATUS_ROW: Record<LapStatus, string> = {
  GREEN: "border-l-accent/70",
  YELLOW: "border-l-caution/70",
  RED: "border-l-critical/70",
  PARTIAL: "border-l-line",
};

/**
 * Per-lap ledger.
 *
 * Colour is the verdict, not decoration: green finished at or under the energy
 * target, amber is a small overspend, red needs correction or a driver who is
 * ignoring the cues. Every column is computed from that lap's frames.
 */
export function LapTable({ laps, activeLap }: LapTableProps) {
  const counts = {
    GREEN: laps.filter((lap) => lap.status === "GREEN").length,
    YELLOW: laps.filter((lap) => lap.status === "YELLOW").length,
    RED: laps.filter((lap) => lap.status === "RED").length,
    PARTIAL: laps.filter((lap) => lap.status === "PARTIAL").length,
  };

  return (
    <Panel
      title="Lap analysis"
      action={
        <span className="flex items-center gap-2.5 text-[10px] uppercase tracking-[0.12em]">
          <span className="text-accent">{counts.GREEN} green</span>
          <span className="text-caution">{counts.YELLOW} yellow</span>
          <span className="text-critical">{counts.RED} red</span>
          <span className="text-ink-faint">{counts.PARTIAL} partial</span>
          <span className="text-ink-faint">· {laps.length} laps</span>
        </span>
      }
      bodyClassName="p-0"
    >
      <div className="max-h-[320px] overflow-auto">
        <table className="w-full min-w-[720px] border-collapse text-[11px]">
          <thead className="sticky top-0 z-10 bg-panel-raised text-left">
            <tr className="text-ink-faint">
              <th className="py-1.5 pl-3 font-normal">Lap</th>
              <th className="py-1.5 text-right font-normal">Time</th>
              <th className="py-1.5 text-right font-normal">Energy</th>
              <th className="py-1.5 text-right font-normal">Δ target</th>
              <th className="py-1.5 text-right font-normal">SoC used</th>
              <th className="py-1.5 text-right font-normal">Avg replay kW</th>
              <th className="py-1.5 text-right font-normal">Peak replay kW</th>
              <th className="py-1.5 text-right font-normal">Lifts</th>
              <th className="py-1.5 text-right font-normal">Brakes</th>
              <th className="py-1.5 text-right font-normal">Strat</th>
              <th className="py-1.5 text-right font-normal">Min V</th>
              <th className="py-1.5 pr-3 text-right font-normal">Compl.</th>
            </tr>
          </thead>
          <tbody>
            {laps.map((lap) => {
              const isActive = lap.lap === activeLap;
              return (
                <tr
                  key={lap.lap}
                  className={`border-t border-l-2 border-line/70 ${STATUS_ROW[lap.status]} ${
                    isActive ? "bg-panel-raised text-ink" : "text-ink-muted"
                  }`}
                >
                  <td className="py-1 pl-2">
                    <span className={isActive ? "text-data" : ""}>
                      {String(lap.lap).padStart(2, "0")}
                    </span>
                    {!lap.complete && <span className="ml-1 text-[9px] text-ink-faint">partial</span>}
                  </td>
                  <td className="tabular py-1 text-right">{formatLap(lap.durationS)}</td>
                  <td className="tabular py-1 text-right">{formatNumber(lap.energyKwh, 3)}</td>
                  <td className={`tabular py-1 text-right ${STATUS_TONE[lap.status]}`}>
                    {formatSigned(lap.deltaTargetKwh, 3)}
                  </td>
                  <td className="tabular py-1 text-right">{formatNumber(lap.socUsedPct, 1)}%</td>
                  <td className="tabular py-1 text-right">{formatNumber(lap.averagePowerKw, 0)}</td>
                  <td className="tabular py-1 text-right">{formatNumber(lap.peakPowerKw, 0)}</td>
                  <td className="tabular py-1 text-right">{lap.liftEvents}</td>
                  <td className="tabular py-1 text-right">{lap.brakeEvents}</td>
                  <td className="tabular py-1 text-right">{lap.strategyChanges}</td>
                  <td className="tabular py-1 text-right">{formatNumber(lap.minVoltageV, 1)}</td>
                  <td
                    className={`tabular py-1 pr-3 text-right ${
                      lap.cuesEvaluated === 0
                        ? "text-ink-faint"
                        : (lap.compliancePct ?? 0) >= 80
                          ? "text-ink"
                          : "text-caution"
                    }`}
                    title={lap.cuesIssued ? `${lap.cuesAnswered}/${lap.cuesEvaluated} evaluated · ${lap.cuesIssued} cues issued on this lap` : "No cues issued on this lap"}
                  >
                    {lap.cuesEvaluated ? formatPercent(lap.compliancePct ?? 0, 0) : "—"}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </Panel>
  );
}
