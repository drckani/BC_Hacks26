import type { ReplayFrame, StrategyDescriptor } from "@shared/contracts";
import { DriverCue } from "@/components/cockpit/DriverCue";
import { formatDistance, formatPercent } from "@/lib/format";

interface CockpitViewProps {
  frame: ReplayFrame;
  strategy: StrategyDescriptor;
  totalLaps: number;
  startLap: number;
  kind: string;
}

const MODE_LABEL: Record<ReplayFrame["mode"], string> = {
  PUSH: "Push",
  LIFT_COAST: "Lift & coast",
  ENERGY_CRITICAL: "Energy critical",
};

const MODE_COLOR: Record<ReplayFrame["mode"], string> = {
  PUSH: "var(--color-accent)",
  LIFT_COAST: "var(--color-caution)",
  ENERGY_CRITICAL: "var(--color-critical)",
};

/**
 * Driver HMI. Values are secondary and permanently visible; the cue is the only
 * element that changes state. No flashing, no relayout, no hidden telemetry.
 */
export function CockpitView({ frame, strategy, totalLaps, startLap, kind }: CockpitViewProps) {
  const lastLap = startLap + totalLaps - 1;
  // A single-lap HID excerpt is still "lap 21" to the driver, but it is not
  // the 21st of 21; label it as an excerpt instead of inventing a stint length.
  const lapLabel =
    kind === "single-lap"
      ? `LAP ${String(frame.lap).padStart(2, "0")} · EXCERPT`
      : `LAP ${String(frame.lap).padStart(2, "0")} / ${String(lastLap).padStart(2, "0")}`;
  const socTone =
    frame.socPct <= strategy.criticalSocPct
      ? "text-critical"
      : frame.socPct <= strategy.criticalSocPct + 6
        ? "text-caution"
        : "text-ink";

  const predictedTone =
    frame.predictedFinishSocPct <= strategy.reserveFloorPct
      ? "text-critical"
      : frame.predictedFinishSocPct <= strategy.targetFinishSocPct
        ? "text-caution"
        : "text-ink";

  return (
    <div className="flex h-full min-h-0 flex-col gap-3">
      <div className="flex items-center justify-between px-0.5">
        <span className="eyebrow">Driver cockpit</span>
        <div className="flex items-center gap-4">
          <div className="flex items-center gap-1.5">
            <span
              className="size-1.5 rounded-full"
              style={{ backgroundColor: MODE_COLOR[frame.mode] }}
              aria-hidden
            />
            <span className="text-[11px] uppercase tracking-[0.08em] text-ink-muted">
              {MODE_LABEL[frame.mode]}
            </span>
          </div>
          <span className="tabular text-xs text-ink">{lapLabel}</span>
        </div>
      </div>

      <DriverCue
        cue={frame.driverCue}
        label={frame.cueLabel}
        instruction={instructionFor(frame)}
        severity={frame.cueSeverity}
        pulsePeriodS={frame.pulsePeriodS}
      />

      <div className="grid grid-cols-2 gap-3">
        <section className="col-span-2 flex items-end justify-between border border-line bg-panel px-4 py-3">
          <span className="eyebrow">Speed</span>
          <div className="flex items-baseline gap-1.5">
            <span className="tabular text-[52px] font-semibold leading-none tracking-tight text-ink">
              {Math.round(frame.speedKmh)}
            </span>
            <span className="text-sm text-ink-muted">km/h</span>
          </div>
        </section>

        <CockpitStat label="State of charge" value={formatPercent(frame.socPct)} tone={socTone}>
          <Meter value={frame.socPct} max={100} color="var(--color-data)" />
        </CockpitStat>

        <CockpitStat
          label="Predicted finish SoC"
          value={formatPercent(frame.predictedFinishSocPct)}
          tone={predictedTone}
          note={`target ${formatPercent(strategy.targetFinishSocPct)}`}
        >
          <Meter
            value={frame.predictedFinishSocPct}
            max={100}
            color={frame.predictedFinishSocPct <= strategy.targetFinishSocPct ? "var(--color-caution)" : "var(--color-accent)"}
            marker={strategy.targetFinishSocPct}
          />
        </CockpitStat>

        <CockpitStat
          label="Distance to braking"
          value={frame.brakingZone ? "In zone" : formatDistance(frame.distToNextBrakeM)}
          tone={frame.inLiftWindow ? "text-caution" : "text-ink"}
          note={frame.inLiftWindow ? "lift window" : `sector ${frame.sector}`}
        />

        <CockpitStat
          label="Strategy"
          value={MODE_LABEL[frame.mode]}
          tone="text-ink"
          note={frame.saveRequired ? "saving armed" : "reference pace"}
        >
          <div className="flex gap-1">
            {(["GREEN", "YELLOW", "RED"] as const).map((cue) => (
              <span
                key={cue}
                className="h-1 flex-1 rounded-full"
                style={{
                  backgroundColor:
                    cue === "GREEN"
                      ? "var(--color-accent)"
                      : cue === "YELLOW"
                        ? "var(--color-caution)"
                        : "var(--color-critical)",
                  opacity: frame.driverCue === cue ? 1 : 0.16,
                }}
              />
            ))}
          </div>
        </CockpitStat>
      </div>
    </div>
  );
}

function instructionFor(frame: ReplayFrame): string {
  if (frame.driverCue === "RED") return "Lift now — protect the pack to the flag";
  if (frame.driverCue === "YELLOW") return "Lift to the braking zone, then brake as normal";
  return "Hold the reference lap, energy is on plan";
}

function CockpitStat({
  label,
  value,
  note,
  tone,
  children,
}: {
  label: string;
  value: string;
  note?: string;
  tone: string;
  children?: React.ReactNode;
}) {
  return (
    <section className="flex flex-col justify-between gap-2.5 border border-line bg-panel px-4 py-3">
      <div className="flex items-start justify-between gap-2">
        <span className="eyebrow leading-tight">{label}</span>
        {note && <span className="text-right text-[10px] uppercase tracking-[0.06em] text-ink-faint">{note}</span>}
      </div>
      <div className={`tabular text-[26px] font-medium leading-none ${tone}`}>{value}</div>
      {children}
    </section>
  );
}

function Meter({
  value,
  max,
  color,
  marker,
}: {
  value: number;
  max: number;
  color: string;
  marker?: number;
}) {
  const width = Math.max(0, Math.min(100, (value / max) * 100));
  return (
    <div className="relative h-1 w-full overflow-hidden rounded-full bg-line">
      <div className="h-full rounded-full transition-[width] duration-200" style={{ width: `${width}%`, backgroundColor: color }} />
      {marker !== undefined && (
        <span
          className="absolute top-0 h-full w-px bg-ink-faint"
          style={{ left: `${Math.min(100, (marker / max) * 100)}%` }}
        />
      )}
    </div>
  );
}
