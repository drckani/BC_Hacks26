import { motion, useReducedMotion } from "framer-motion";
import type { DriverCue as CueState } from "@shared/contracts";

interface DriverCueProps {
  cue: CueState;
  label: string;
  instruction: string;
  severity: number;
  pulsePeriodS: number;
}

/**
 * The primary driver interface.
 *
 * Design contract:
 *  - fixed position and fixed size for the whole stint (never relocates);
 *  - green is solid: "push, everything is on strategy";
 *  - yellow/red breathe smoothly (< 0.5 Hz): peripheral attention without
 *    strobing, and the rest of the display is never flashed;
 *  - urgency is expressed through amplitude, not blink rate.
 */
const PALETTE: Record<CueState, { accent: string; wash: string; headline: string }> = {
  GREEN: { accent: "var(--color-accent)", wash: "rgba(53,224,127,0.10)", headline: "PUSH" },
  YELLOW: { accent: "var(--color-caution)", wash: "rgba(255,176,31,0.14)", headline: "LIFT" },
  RED: { accent: "var(--color-critical)", wash: "rgba(255,77,79,0.16)", headline: "SAVE" },
};

export function DriverCue({ cue, label, instruction, severity, pulsePeriodS }: DriverCueProps) {
  const palette = PALETTE[cue];
  const reduceMotion = useReducedMotion();
  const breathing = !reduceMotion && cue !== "GREEN";
  const period = pulsePeriodS > 0.4 ? pulsePeriodS : 2.4;
  const peak = 0.55 + severity * 0.4;
  // Only show the full state when it adds meaning beyond the action word.
  const showStateLabel = label.trim().toUpperCase() !== palette.headline;

  return (
    <div
      role="status"
      aria-live="polite"
      aria-label={`Driver cue ${cue}: ${label}`}
      className="relative flex min-h-[210px] flex-1 flex-col justify-center overflow-hidden border bg-panel px-6"
      style={{ borderColor: `color-mix(in srgb, ${palette.accent} 38%, var(--color-line))` }}
    >
      <motion.div
        aria-hidden
        className="pointer-events-none absolute inset-0"
        style={{ background: `radial-gradient(120% 90% at 50% 100%, ${palette.wash}, transparent 70%)` }}
        animate={breathing ? { opacity: [0.35, 1, 0.35] } : { opacity: 0.55 }}
        transition={
          breathing
            ? { duration: period, repeat: Infinity, ease: "easeInOut", times: [0, 0.5, 1] }
            : { duration: 0.3 }
        }
      />
      <motion.div
        aria-hidden
        className="absolute inset-x-0 top-0 h-[3px]"
        style={{ backgroundColor: palette.accent }}
        animate={breathing ? { opacity: [0.35, peak, 0.35] } : { opacity: 0.85 }}
        transition={{ duration: period, repeat: Infinity, ease: "easeInOut" }}
      />

      <div className="relative flex items-center gap-2.5">
        <motion.span
          className="size-2.5 rounded-full"
          style={{ backgroundColor: palette.accent }}
          animate={breathing ? { opacity: [0.5, 1, 0.5], scale: [1, 1.18, 1] } : { opacity: 1 }}
          transition={{ duration: period, repeat: Infinity, ease: "easeInOut" }}
        />
        <span className="text-[11px] font-medium uppercase tracking-[0.32em] text-ink-muted">Driver cue</span>
        {showStateLabel && (
          <span className="ml-auto text-[10px] uppercase tracking-[0.18em] text-ink-faint">{label}</span>
        )}
      </div>

      <div
        className="relative mt-3 text-[64px] font-semibold leading-none tracking-[-0.02em]"
        style={{ color: palette.accent }}
      >
        {palette.headline}
      </div>

      <p className="relative mt-3 max-w-[28rem] text-sm leading-snug text-ink-muted">{instruction}</p>

      <div className="relative mt-5 flex items-center gap-1.5" aria-hidden>
        {Array.from({ length: 10 }).map((_, index) => (
          <span
            key={index}
            className="h-1 flex-1 rounded-full"
            style={{
              backgroundColor: palette.accent,
              opacity: cue === "GREEN" ? 0.55 : 0.22 + (severity * index) / 10,
            }}
          />
        ))}
      </div>
    </div>
  );
}
