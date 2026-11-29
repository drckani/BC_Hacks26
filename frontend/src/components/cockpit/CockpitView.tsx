import type { ReplayBundle, ReplayFrame } from "@shared/contracts";
import type { ReplayClock } from "@/hooks/useReplayClock";
import { CockpitScene } from "@/components/cockpit/scene/CockpitScene";

interface CockpitViewProps {
  bundle: ReplayBundle;
  clock: ReplayClock;
  frame: ReplayFrame;
}

const CUE_COLOR: Record<ReplayFrame["driverCue"], string> = {
  GREEN: "var(--color-accent)",
  YELLOW: "var(--color-caution)",
  RED: "var(--color-critical)",
};

/**
 * Driver cockpit.
 *
 * The driver sees a car, a wheel, a small dash and one cue light. Everything
 * the strategy knows stays on the engineering side of the split; the cockpit
 * only ever communicates intent.
 */
export function CockpitView({ bundle, clock, frame }: CockpitViewProps) {
  const { lapCount: totalLaps, startLap, kind } = bundle.session;
  const lapLabel =
    kind === "single-lap"
      ? `LAP ${String(frame.lap).padStart(2, "0")} · EXCERPT`
      : `LAP ${String(frame.lap).padStart(2, "0")} / ${String(startLap + totalLaps - 1).padStart(2, "0")}`;
  const dashLapLabel =
    kind === "single-lap" ? `L${frame.lap} EXCERPT` : `L${frame.lap}/${startLap + totalLaps - 1}`;

  return (
    <section className="relative flex h-full min-h-0 flex-col overflow-hidden border border-line bg-panel">
      <header className="absolute inset-x-0 top-0 z-10 flex items-center justify-between gap-3 px-3.5 py-2.5">
        <span className="eyebrow text-ink-muted">Driver cockpit</span>
        <div className="flex items-center gap-3">
          <span
            className="text-[10px] font-semibold uppercase tracking-[0.24em]"
            style={{ color: CUE_COLOR[frame.driverCue] }}
          >
            {frame.cueLabel}
          </span>
          <span className="tabular text-[11px] text-ink">{lapLabel}</span>
        </div>
      </header>

      {/* The wheel LEDs are visual; this is the same signal for assistive tech. */}
      <p className="sr-only" role="status" aria-live="polite">
        Driver cue {frame.driverCue.toLowerCase()}: {frame.cueLabel.toLowerCase()}. {frame.reason}
      </p>

      <div
        className="relative min-h-0 flex-1"
        style={{
          background:
            "linear-gradient(180deg, #0a1216 0%, #0d171b 42%, #13201d 68%, #0d1714 100%)",
        }}
      >
        <CockpitScene
          frames={bundle.frames}
          positionRef={clock.positionRef}
          track={bundle.track}
          frame={frame}
          lapLabel={dashLapLabel}
        />

        {/* Cinematic vignette: keeps attention inside the cockpit aperture. */}
        <div
          className="pointer-events-none absolute inset-0"
          style={{
            background:
              "radial-gradient(ellipse at 50% 46%, transparent 42%, rgba(3,6,7,0.55) 88%, rgba(3,6,7,0.86) 100%)",
          }}
        />

        <footer className="pointer-events-none absolute inset-x-0 bottom-0 flex items-end justify-between gap-3 px-3.5 py-2.5">
          <div className="flex items-center gap-2">
            <span className="size-1.5 rounded-full bg-accent/80" />
            <span className="text-[10px] uppercase tracking-[0.18em] text-ink-faint">
              Driver view · 10 Hz telemetry
            </span>
          </div>
          <div className="text-right">
            <div className="text-[10px] uppercase tracking-[0.18em] text-ink-faint">Cue</div>
            <div className="tabular text-[11px] text-ink-muted">
              {frame.driverCue === "GREEN"
                ? "steady"
                : `${frame.pulsePeriodS.toFixed(1)} s breath`}
            </div>
          </div>
        </footer>
      </div>
    </section>
  );
}
