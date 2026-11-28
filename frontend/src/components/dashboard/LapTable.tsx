import type { LapSummary } from "@shared/contracts";
import { Panel } from "@/components/primitives/Panel";
import { formatLap, formatNumber } from "@/lib/format";

interface LapTableProps {
  laps: LapSummary[];
  activeLap: number;
}

/** Per-lap ledger: the fastest way to spot a lap that spent too much energy. */
export function LapTable({ laps, activeLap }: LapTableProps) {
  return (
    <Panel title="Lap analysis" action={<span className="eyebrow">{laps.length} laps</span>} bodyClassName="p-0">
      <div className="max-h-[256px] overflow-y-auto">
        <table className="w-full border-collapse text-[11px]">
          <thead className="sticky top-0 bg-panel-raised text-left">
            <tr className="text-ink-faint">
              <th className="py-1.5 pl-3 font-normal">Lap</th>
              <th className="py-1.5 text-right font-normal">Time</th>
              <th className="py-1.5 text-right font-normal">Energy</th>
              <th className="py-1.5 text-right font-normal">Lift</th>
              <th className="py-1.5 text-right font-normal">Min V</th>
              <th className="py-1.5 text-right font-normal">Avg</th>
              <th className="py-1.5 pr-3 text-right font-normal">Cues</th>
            </tr>
          </thead>
          <tbody>
            {laps.map((lap) => {
              const isActive = lap.lap === activeLap;
              return (
                <tr
                  key={lap.lap}
                  className={`border-t border-line/70 ${isActive ? "bg-panel-raised text-ink" : "text-ink-muted"}`}
                >
                  <td className="py-1 pl-3">
                    <span className={isActive ? "text-data" : ""}>{String(lap.lap).padStart(2, "0")}</span>
                    {!lap.complete && <span className="ml-1 text-[9px] text-ink-faint">partial</span>}
                  </td>
                  <td className="tabular py-1 text-right">{formatLap(lap.durationS)}</td>
                  <td className="tabular py-1 text-right">{formatNumber(lap.energyKwh, 3)}</td>
                  <td className="tabular py-1 text-right">{formatNumber(lap.liftDutyPct, 1)}%</td>
                  <td className="tabular py-1 text-right">{formatNumber(lap.minVoltageV, 1)}</td>
                  <td className="tabular py-1 text-right">{formatNumber(lap.averageSpeedKmh, 0)}</td>
                  <td className="tabular py-1 pr-3 text-right">{lap.cueTransitions}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </Panel>
  );
}
