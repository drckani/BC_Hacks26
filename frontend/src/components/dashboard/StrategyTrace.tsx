import { useMemo } from "react";
import type { ReplayFrame } from "@shared/contracts";
import { Panel } from "@/components/primitives/Panel";
import { buildLiftSegments, modeDurations } from "@/lib/series";
import { formatClock, formatPercent } from "@/lib/format";

interface StrategyTraceProps {
  frames: ReplayFrame[];
  cursorS: number;
  totalDurationS: number;
}

/**
 * The "why" view: where the strategy asked the driver to lift, and how the
 * stint was split between push / lift / critical modes.
 */
export function StrategyTrace({ frames, cursorS, totalDurationS }: StrategyTraceProps) {
  const segments = useMemo(() => buildLiftSegments(frames), [frames]);
  const modes = useMemo(() => modeDurations(frames), [frames]);
  const active = frames.find((frame) => frame.liftCue === 1 && Math.abs(frame.timeS - cursorS) < 0.11);

  const modeTotal = Math.max(1, Object.values(modes).reduce((sum, value) => sum + value, 0));

  return (
    <Panel
      title="Lift cue timeline"
      action={
        <span className="tabular text-[11px] text-ink-muted">
          {formatPercent(100 * (segments.reduce((sum, segment) => sum + segment.endS - segment.startS, 0) / Math.max(1, totalDurationS)), 1)} of stint
        </span>
      }
    >
      <div className="relative h-8 w-full overflow-hidden border border-line bg-surface">
        <div className="absolute inset-0 flex">
          {segments.map((segment) => (
            <span
              key={segment.startS}
              className="absolute top-0 h-full bg-caution/40"
              style={{
                left: `${(segment.startS / Math.max(1, totalDurationS)) * 100}%`,
                width: `${((segment.endS - segment.startS) / Math.max(1, totalDurationS)) * 100}%`,
              }}
            />
          ))}
        </div>
        <span
          className="absolute top-0 h-full w-px bg-ink"
          style={{ left: `${(cursorS / Math.max(1, totalDurationS)) * 100}%` }}
        />
      </div>

      <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-[11px] text-ink-muted">
        <span className="flex items-center gap-1.5">
          <span className="size-2 bg-caution/60" /> lift cue
        </span>
        <span className="tabular">
          {active ? `ACTIVE — ${formatClock(cursorS)}` : "no cue at cursor"}
        </span>
        <span className="ml-auto tabular text-ink-faint">{formatClock(totalDurationS)} total</span>
      </div>

      <div className="mt-4">
        <div className="eyebrow mb-1.5">Mode distribution</div>
        <div className="flex h-2 w-full overflow-hidden">
          <span className="bg-accent/70" style={{ width: `${(modes.PUSH / modeTotal) * 100}%` }} />
          <span className="bg-caution/80" style={{ width: `${(modes.LIFT_COAST / modeTotal) * 100}%` }} />
          <span className="bg-critical/80" style={{ width: `${(modes.ENERGY_CRITICAL / modeTotal) * 100}%` }} />
        </div>
        <div className="mt-2 grid grid-cols-3 gap-2 text-[10px] uppercase tracking-[0.06em] text-ink-faint">
          <span>Push · {formatPercent((modes.PUSH / modeTotal) * 100, 1)}</span>
          <span>Lift · {formatPercent((modes.LIFT_COAST / modeTotal) * 100, 1)}</span>
          <span>Critical · {formatPercent((modes.ENERGY_CRITICAL / modeTotal) * 100, 1)}</span>
        </div>
      </div>
    </Panel>
  );
}
