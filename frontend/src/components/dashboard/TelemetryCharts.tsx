import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { ReplayFrame } from "@shared/contracts";
import { Panel } from "@/components/primitives/Panel";
import { formatClock, formatNumber } from "@/lib/format";

interface TelemetryChartsProps {
  data: ReplayFrame[];
  cursorS: number;
  cutoffVoltageV: number;
  reserveSocPct: number;
}

type SeriesKey = keyof Pick<
  ReplayFrame,
  | "socPct"
  | "baselineSocPct"
  | "voltageV"
  | "baselineVoltageV"
  | "currentA"
  | "powerKw"
  | "powerViKw"
  | "cumEnergyKwh"
>;

interface Channel {
  title: string;
  unit: string;
  series: { key: SeriesKey; label: string; color: string; dashed?: boolean }[];
  domain: [number | "auto", number | "auto"];
  reference?: { value: number; label: string; color: string };
  current: string;
}

export function TelemetryCharts({ data, cursorS, cutoffVoltageV, reserveSocPct }: TelemetryChartsProps) {
  // Header values describe the cursor, not the flag. The chart already draws a
  // cursor line; showing the final frame's value here made a running channel
  // look like a completed result.
  const latest = data.reduce(
    (best, row) =>
      Math.abs(row.timeS - cursorS) < Math.abs(best.timeS - cursorS) ? row : best,
    data[0],
  );
  const channels: Channel[] = [
    {
      title: "State of charge",
      unit: "%",
      series: [
        { key: "socPct", label: "Strategy", color: "var(--color-data)" },
        { key: "baselineSocPct", label: "Baseline", color: "var(--color-ink-faint)", dashed: true },
      ],
      domain: [0, 100],
      reference: { value: reserveSocPct, label: "reserve", color: "var(--color-caution)" },
      current: `${formatNumber(latest.socPct, 1)}%`,
    },
    {
      title: "Pack terminal voltage",
      unit: "V",
      series: [
        { key: "voltageV", label: "Strategy", color: "var(--color-caution)" },
        { key: "baselineVoltageV", label: "Baseline", color: "var(--color-ink-faint)", dashed: true },
      ],
      domain: [380, 600],
      reference: { value: cutoffVoltageV, label: "cutoff", color: "var(--color-critical)" },
      current: `${formatNumber(latest.voltageV, 1)} V`,
    },
    {
      title: "DC bus current",
      unit: "A",
      series: [{ key: "currentA", label: "Current", color: "var(--color-violet)" }],
      domain: ["auto", "auto"],
      current: `${formatNumber(latest.currentA, 1)} A`,
    },
    {
      title: "DC bus power (V × I)",
      unit: "kW",
      series: [
        { key: "powerViKw", label: "V × I", color: "var(--color-accent)" },
        { key: "powerKw", label: "Replay input", color: "var(--color-ink-faint)", dashed: true },
      ],
      domain: ["auto", "auto"],
      reference: { value: 75, label: "limit", color: "var(--color-critical)" },
      current: `${formatNumber(latest.powerViKw, 1)} kW`,
    },
  ];

  return (
    <div className="grid grid-cols-1 gap-3 xl:grid-cols-2">
      {channels.map((channel) => (
        <Panel
          key={channel.title}
          title={channel.title}
          action={
            <span className="tabular text-xs text-ink-muted">
              {channel.current}
              <span className="text-ink-faint"> at cursor</span>
            </span>
          }
          bodyClassName="px-1 pb-1 pt-2"
        >
          <div className="h-[150px] w-full">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={data} margin={{ top: 6, right: 8, bottom: 0, left: 0 }}>
                <CartesianGrid stroke="var(--color-line)" strokeDasharray="2 4" vertical={false} />
                <XAxis
                  dataKey="timeS"
                  type="number"
                  domain={[0, "dataMax"]}
                  tick={{ fill: "var(--color-ink-faint)", fontSize: 10 }}
                  tickLine={false}
                  axisLine={false}
                  minTickGap={48}
                  tickFormatter={(value: number) => formatClock(value).slice(0, 5)}
                />
                <YAxis
                  domain={channel.domain}
                  width={40}
                  tick={{ fill: "var(--color-ink-faint)", fontSize: 10 }}
                  tickLine={false}
                  axisLine={false}
                />
                <Tooltip
                  isAnimationActive={false}
                  cursor={{ stroke: "var(--color-line-strong)", strokeDasharray: "3 3" }}
                  contentStyle={{
                    background: "var(--color-panel-raised)",
                    border: "1px solid var(--color-line-strong)",
                    borderRadius: 0,
                    fontSize: 11,
                    color: "var(--color-ink)",
                  }}
                  labelFormatter={(value) => `${formatNumber(Number(value), 1)} s`}
                  formatter={(value, name) => [`${formatNumber(Number(value), 1)} ${channel.unit}`, String(name)]}
                />
                {channel.reference && (
                  <ReferenceLine
                    y={channel.reference.value}
                    stroke={channel.reference.color}
                    strokeDasharray="4 4"
                    strokeOpacity={0.7}
                  />
                )}
                <ReferenceLine x={cursorS} stroke="var(--color-ink-muted)" strokeWidth={1} />
                {channel.series.map((entry) => (
                  <Line
                    key={entry.key}
                    type="monotone"
                    dataKey={entry.key}
                    name={entry.label}
                    stroke={entry.color}
                    strokeWidth={entry.dashed ? 1.1 : 1.6}
                    strokeDasharray={entry.dashed ? "4 4" : undefined}
                    dot={false}
                    isAnimationActive={false}
                  />
                ))}
              </LineChart>
            </ResponsiveContainer>
          </div>
        </Panel>
      ))}
    </div>
  );
}
