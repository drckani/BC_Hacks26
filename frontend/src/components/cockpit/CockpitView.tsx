import { AnimatePresence, motion } from "framer-motion";
import type { ReplayBundle, ReplayFrame } from "@shared/contracts";
import type { ReplayClock } from "@/hooks/useReplayClock";
import { CockpitScene } from "@/components/cockpit/scene/CockpitScene";

interface CockpitViewProps {
  bundle: ReplayBundle;
  clock: ReplayClock;
  frame: ReplayFrame;
}

const CORNER_WINDOW_M = 140;

/**
 * Driver cockpit.
 *
 * The driver sees a car, a wheel with its own small display, and one cue lamp.
 * There is deliberately no floating monitor: it would sit in the sight line,
 * which is why the display moved onto the wheel face. Everything the strategy
 * knows stays on the engineering side of the split.
 */
export function CockpitView({ bundle, clock, frame }: CockpitViewProps) {
  const { lapCount: totalLaps, startLap, kind } = bundle.session;
  const lapLabel =
    kind === "single-lap"
      ? `L${frame.lap} EXCERPT`
      : `L${String(frame.lap).padStart(2, "0")}/${String(startLap + totalLaps - 1).padStart(2, "0")}`;

  // Strategy delta after each corner, computed server-side from the energy
  // spent across that corner versus the allowance for it.
  const corner =
    Number.isFinite(frame.cornerDeltaKwh) &&
    Number.isFinite(frame.cornerCompliancePct) &&
    frame.cornerIndex >= 0 &&
    frame.cornerDistanceM <= CORNER_WINDOW_M
      ? frame
      : null;
  const cornerSaved = corner ? corner.cornerDeltaKwh < -0.002 : false;
  const cornerLost = corner ? corner.cornerDeltaKwh > 0.002 : false;

  return (
    <section className="relative flex h-full min-h-0 flex-col overflow-hidden border border-line bg-panel">
      <header className="absolute inset-x-0 top-0 z-10 flex items-center justify-between gap-3 px-3.5 py-2.5">
        <span className="eyebrow text-ink-muted">Driver cockpit</span>
        <span className="flex items-center gap-1.5 text-[10px] uppercase tracking-[0.18em] text-ink-faint">
          <span className="size-1.5 rounded-full bg-accent/80" />
          live
        </span>
      </header>

      {/* The wheel lamp is visual; this is the same signal for assistive tech. */}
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
          lapLabel={lapLabel}
        />

        {/* Cinematic vignette: keeps attention inside the cockpit aperture. */}
        <div
          className="pointer-events-none absolute inset-0"
          style={{
            background:
              "radial-gradient(ellipse at 50% 46%, transparent 42%, rgba(3,6,7,0.55) 88%, rgba(3,6,7,0.86) 100%)",
          }}
        />

        {/* Post-corner strategy delta. Small, transient, and only when there is
            a completed corner to judge. */}
        <AnimatePresence>
          {corner && (
            <motion.div
              key={`corner-${corner.lap}-${corner.cornerIndex}`}
              initial={{ opacity: 0, y: 6 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: 6 }}
              transition={{ duration: 0.25 }}
              className="pointer-events-none absolute bottom-11 left-3.5 z-10 border border-line/80 bg-panel/85 px-2.5 py-1.5 backdrop-blur-sm"
            >
              <div className="flex items-center gap-2 text-[11px]">
                <span
                  className={
                    cornerSaved ? "text-accent" : cornerLost ? "text-caution" : "text-ink"
                  }
                >
                  {cornerSaved ? "✅" : cornerLost ? "⚠️" : "🎯"}
                </span>
                <span className="tabular text-ink">
                  {cornerSaved
                    ? `You saved ${Math.abs(corner.cornerDeltaKwh).toFixed(3)} kWh`
                    : cornerLost
                      ? `You lost ${corner.cornerDeltaKwh.toFixed(3)} kWh vs plan`
                      : `Perfect execution (+${Math.round(corner.cornerCompliancePct)}% compliance)`}
                </span>
                <span className="text-[9px] uppercase tracking-[0.14em] text-ink-faint">
                  T{corner.cornerIndex + 1}
                </span>
              </div>
            </motion.div>
          )}
        </AnimatePresence>

        <footer className="pointer-events-none absolute inset-x-0 bottom-0 flex items-end justify-between gap-3 px-3.5 py-2.5">
          <div className="flex items-center gap-2">
            <span className="size-1.5 rounded-full bg-accent/80" />
            <span className="text-[10px] uppercase tracking-[0.18em] text-ink-faint">
              Driver view · 10 Hz telemetry
            </span>
          </div>
          <div className="text-[10px] uppercase tracking-[0.18em] text-ink-faint">
            {frame.finishVerdict === "CRITICAL" ? "protect pack" : "strategy on wheel"}
          </div>
        </footer>
      </div>
    </section>
  );
}
