/**
 * Adaptive render-resolution policy, kept as a pure function so it can be
 * reasoned about and tested without a browser or a GPU.
 *
 * The band matters: a 60 Hz display hands back a frame every 16.7 ms, so a
 * "climb when faster than 13.5 ms" rule can never fire there and quality only
 * ever falls. Climbing below 17.8 ms and dropping above 21.5 ms puts vsync at
 * 60 Hz inside the climb side of the band, with 4.8 ms of headroom before a
 * frame is judged slow.
 */

export interface ResolutionState {
  /** Current pixel ratio. */
  ratio: number;
  /** Windows still to skip before the next change. */
  hold: number;
  /** Last ratio that was too slow, and when its memory expires. */
  bad: number;
  badUntil: number;
}

export interface ResolutionConfig {
  ceiling: number;
  floor: number;
  climbMs: number;
  dropMs: number;
  climbFactor: number;
  dropFactor: number;
  holdAfterRise: number;
  holdAfterDrop: number;
  badMemoryMs: number;
}

export const RESOLUTION_CONFIG: ResolutionConfig = {
  ceiling: 1.5,
  floor: 0.45,
  climbMs: 17.8,
  dropMs: 21.5,
  climbFactor: 1.06,
  dropFactor: 0.85,
  holdAfterRise: 2,
  holdAfterDrop: 3,
  badMemoryMs: 20_000,
};

export function initialRatio(ceiling: number): number {
  return Math.max(RESOLUTION_CONFIG.floor, Math.min(ceiling, 1.2));
}

/** One decision, given the average frame time of the last sample window. */
export function stepResolution(
  state: ResolutionState,
  averageMs: number,
  nowMs: number,
  config: ResolutionConfig = RESOLUTION_CONFIG,
): ResolutionState {
  if (state.hold > 0) {
    return { ...state, hold: state.hold - 1 };
  }
  if (averageMs > config.dropMs) {
    if (state.ratio <= config.floor + 0.01) {
      // Already at the floor: record the rejection anyway. Without this the
      // climb keeps retrying off a stale memory and the image flickers.
      return { ...state, bad: config.floor, badUntil: nowMs + config.badMemoryMs };
    }
    return {
      ratio: Math.max(config.floor, state.ratio * config.dropFactor),
      hold: config.holdAfterDrop,
      bad: state.ratio,
      badUntil: nowMs + config.badMemoryMs,
    };
  }
  if (averageMs < config.climbMs) {
    const cap = nowMs < state.badUntil ? state.bad * 0.99 : config.ceiling;
    let next = Math.min(cap, Math.min(config.ceiling, state.ratio * config.climbFactor));
    // Land on the target rather than approaching it asymptotically: a 1.06
    // factor alone never quite reaches the ceiling, so "full resolution" would
    // in practice be 99.9% of it.
    if (cap - next < 0.01) next = cap;
    if (next > state.ratio + 0.005) {
      return { ...state, ratio: next, hold: config.holdAfterRise };
    }
  }
  return state;
}
