import type { ReplayFrame } from "@shared/contracts";

/**
 * Charts do not need 10 Hz of detail across a 22-lap stint. Downsampling keeps
 * Recharts rendering cheap while preserving the shape of every channel.
 */
export function downsample(frames: ReplayFrame[], maxPoints = 900): ReplayFrame[] {
  if (frames.length <= maxPoints) return frames;
  const stride = Math.ceil(frames.length / maxPoints);
  const sampled: ReplayFrame[] = [];
  for (let index = 0; index < frames.length; index += stride) {
    sampled.push(frames[index]);
  }
  const last = frames[frames.length - 1];
  if (sampled[sampled.length - 1] !== last) sampled.push(last);
  return sampled;
}

export interface LiftSegment {
  startS: number;
  endS: number;
}

/** Contiguous lift-cue windows, used by the cue timeline. */
export function buildLiftSegments(frames: ReplayFrame[]): LiftSegment[] {
  const segments: LiftSegment[] = [];
  let start: number | null = null;
  for (const frame of frames) {
    if (frame.liftCue === 1 && start === null) {
      start = frame.timeS;
    } else if (frame.liftCue === 0 && start !== null) {
      segments.push({ startS: start, endS: frame.timeS });
      start = null;
    }
  }
  if (start !== null) {
    segments.push({ startS: start, endS: frames[frames.length - 1]?.timeS ?? start });
  }
  return segments;
}

export interface LiftWindow {
  startM: number;
  endM: number;
  startIndex: number;
  endIndex: number;
}

/** Contiguous lift-cue runs expressed in lap distance, for the track map. */
export function buildLiftWindows(frames: ReplayFrame[]): LiftWindow[] {
  const windows: LiftWindow[] = [];
  let startIndex: number | null = null;
  for (let index = 0; index < frames.length; index += 1) {
    const active = frames[index].liftCue === 1;
    if (active && startIndex === null) startIndex = index;
    if (!active && startIndex !== null) {
      windows.push(makeWindow(frames, startIndex, index - 1));
      startIndex = null;
    }
  }
  if (startIndex !== null) windows.push(makeWindow(frames, startIndex, frames.length - 1));
  return windows;
}

function makeWindow(frames: ReplayFrame[], startIndex: number, endIndex: number): LiftWindow {
  const startM = frames[startIndex].lapDistanceM;
  const endM = frames[endIndex].lapDistanceM;
  return {
    startM,
    // A window that crosses the start line is clamped rather than drawn backwards.
    endM: endM >= startM ? endM : startM + 1,
    startIndex,
    endIndex,
  };
}

/** Time spent in each strategy mode, for the mode distribution bar. */
export function modeDurations(frames: ReplayFrame[]): Record<string, number> {
  const totals: Record<string, number> = { PUSH: 0, LIFT_COAST: 0, ENERGY_CRITICAL: 0 };
  for (let index = 1; index < frames.length; index += 1) {
    totals[frames[index].mode] += frames[index].timeS - frames[index - 1].timeS;
  }
  return totals;
}
