import type { ReplayBundle, ReplayFrame } from "@shared/contracts";
import type { ReplayClock } from "@/hooks/useReplayClock";
import { CockpitScene } from "@/components/cockpit/scene/CockpitScene";

interface CockpitViewProps {
  bundle: ReplayBundle;
  clock: ReplayClock;
  frame: ReplayFrame;
}

/**
 * Driver cockpit.
 *
 * The driver sees the car, the road and one wheel-mounted display. There is no
 * floating monitor and no energy read-out here: a driver cannot use SoC, voltage
 * or a projected finish mid-corner, and every one of those numbers is already on
 * the engineer's screen across the split. What is left is a speed, a lap, a
 * gear, the two distances the driver acts on, the strategy mode and a warning
 * light when the pack needs protecting.
 */
export function CockpitView({ bundle, clock, frame }: CockpitViewProps) {
  const { lapCount: totalLaps, startLap, kind } = bundle.session;
  const lapLabel =
    kind === "single-lap"
      ? `${frame.lap}`
      : `${String(frame.lap).padStart(2, "0")}/${String(startLap + totalLaps - 1).padStart(2, "0")}`;

  return (
    <section className="relative flex h-full min-h-0 flex-col overflow-hidden border border-line bg-void">
      <div className="relative min-h-0 flex-1">
        <CockpitScene
          frames={bundle.frames}
          positionRef={clock.positionRef}
          track={bundle.track}
          frame={frame}
          lapLabel={lapLabel}
        />

        {/* Scrims only, so the chrome stays legible over a bright sky. */}
        <div className="pointer-events-none absolute inset-x-0 top-0 h-16 bg-gradient-to-b from-black/55 to-transparent" />
        <div className="pointer-events-none absolute inset-x-0 bottom-0 h-12 bg-gradient-to-t from-black/45 to-transparent" />

        <header className="absolute inset-x-0 top-0 z-10 flex items-center justify-between gap-3 px-3.5 py-2.5">
          <span className="eyebrow text-white/80">Driver cockpit</span>
          <span className="flex items-center gap-1.5 text-[10px] uppercase tracking-[0.18em] text-white/55">
            <span className="size-1.5 rounded-full bg-accent/80" />
            live
          </span>
        </header>

        {/* The wheel lamp is visual; this is the same signal for assistive tech. */}
        <p className="sr-only" role="status" aria-live="polite">
          {frame.drivePhase === "LIFT"
            ? "LIFT: come off the throttle before the braking zone."
            : frame.drivePhase === "BRAKE"
              ? "Brake phase: no cue."
              : frame.drivePhase === "CORNER"
                ? "Corner: hold the line."
                : "PUSH."}
        </p>

        <footer className="pointer-events-none absolute inset-x-0 bottom-0 flex items-end justify-between gap-3 px-3.5 py-2.5">
          <span className="text-[10px] uppercase tracking-[0.18em] text-white/50">
            Driver view
          </span>
          <span className="text-[10px] uppercase tracking-[0.18em] text-white/50">
            {frame.drivePhase}
          </span>
        </footer>
      </div>
    </section>
  );
}
