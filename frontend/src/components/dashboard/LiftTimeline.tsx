import { useMemo } from "react";
import type { LapSummary, LiftEvent } from "@shared/contracts";
import { Panel } from "@/components/primitives/Panel";

interface LiftTimelineProps {
  laps: LapSummary[];
  activeLap: number;
}

const KIND_COLOR: Record<LiftEvent["kind"], string> = {
  ON_PLAN: "var(--color-accent)",
  EARLY: "var(--color-data)",
  LATE: "var(--color-caution)",
  MISSED: "var(--color-critical)",
};

const RANGE_M = 24;

/**
 * Every lift the strategy asked for, plotted by how late or early the driver
 * actually lifted. Zero is perfect execution; left of zero is late, right is
 * early. One glance across the laps is driver consistency.
 *
 * The offsets come from the backend, where each cue is compared with the
 * throttle response that followed it (see `LapAnalyzer._lift_timeline`).
 */
export function LiftTimeline({ laps, activeLap }: LiftTimelineProps) {
  const totals = useMemo(() => {
    const counts: Record<string, number> = { ON_PLAN: 0, EARLY: 0, LATE: 0, MISSED: 0 };
    for (const lap of laps) {
      for (const event of lap.liftTimeline ?? []) counts[event.kind] += 1;
    }
    return counts;
  }, [laps]);
  const total = Math.max(1, totals.ON_PLAN + totals.EARLY + totals.LATE + totals.MISSED);

  return (
    <Panel
      title="Lift execution"
      action={
        <span className="tabular text-[11px] text-ink-muted">
          {Math.round((100 * totals.ON_PLAN) / total)}% on plan
        </span>
      }
    >
      <div className="mb-2 flex items-center justify-between text-[9px] uppercase tracking-[0.08em] text-ink-faint">
        <span>late</span>
        <span className="text-ink-muted">planned lift point</span>
        <span>early</span>
      </div>

      <div className="relative max-h-[210px] space-y-1 overflow-y-auto pr-1">
        {/* Centre guide: perfect execution. */}
        <div className="pointer-events-none absolute inset-y-0 left-1/2 w-px bg-line-strong/60" aria-hidden />
        {laps.map((lap) => {
          const isActive = lap.lap === activeLap;
          return (
            <div
              key={lap.lap}
              className={`relative flex h-5 items-center gap-2 ${isActive ? "bg-panel-raised" : ""}`}
            >
              <span
                className={`tabular w-7 shrink-0 pl-1 text-[10px] ${
                  isActive ? "text-ink" : "text-ink-faint"
                }`}
              >
                L{String(lap.lap).padStart(2, "0")}
              </span>
              <div className="relative h-full flex-1">
                {lap.liftTimeline.map((event) => {
                  const offset = event.offsetM ?? -RANGE_M;
                  const clamped = Math.max(-RANGE_M, Math.min(RANGE_M, offset));
                  const left = 50 - (clamped / RANGE_M) * 50;
                  return (
                    <span
                      key={event.index}
                      title={`${event.kind}: planned ${event.plannedM} m, actual ${
                        event.actualM === null ? "no lift" : `${event.actualM} m`
                      }`}
                      className="absolute top-1/2 size-[7px] -translate-x-1/2 -translate-y-1/2 rounded-full"
                      style={{
                        left: `${left}%`,
                        backgroundColor: KIND_COLOR[event.kind],
                        opacity: isActive ? 1 : 0.72,
                      }}
                    />
                  );
                })}
              </div>
              <span className="tabular w-6 shrink-0 pr-1 text-right text-[9px] text-ink-faint">
                {lap.liftTimeline.length}
              </span>
            </div>
          );
        })}
      </div>

      <div className="mt-2 grid grid-cols-2 gap-x-4 gap-y-1.5 border-t border-line pt-2 text-[10px] text-ink-muted">
        {(
          [
            ["ON_PLAN", "on plan"],
            ["EARLY", "early"],
            ["LATE", "late"],
            ["MISSED", "missed"],
          ] as const
        ).map(([kind, label]) => (
          <span key={kind} className="flex items-center justify-between">
            <span className="flex items-center gap-1.5">
              <span className="size-1.5 rounded-full" style={{ backgroundColor: KIND_COLOR[kind] }} />
              {label}
            </span>
            <span className="tabular text-ink">{totals[kind]}</span>
          </span>
        ))}
      </div>
    </Panel>
  );
}
