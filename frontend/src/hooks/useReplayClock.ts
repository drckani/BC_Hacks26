import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { clamp } from "@/lib/format";

const SAMPLE_RATE_HZ = 10;
/** The pit-wall dashboard only needs a quarter of the telemetry rate. */
const DASHBOARD_STRIDE = 6;

/** Transport controls, stable across telemetry ticks. */
export interface ReplayClockControls {
  playing: boolean;
  speed: number;
  play: () => void;
  pause: () => void;
  toggle: () => void;
  seek: (index: number) => void;
  step: (frames: number) => void;
  reset: () => void;
  setSpeed: (speed: number) => void;
}

export interface ReplayClock extends ReplayClockControls {
  /** Same values as the hook's own fields, with a stable identity. */
  controls: ReplayClockControls;
  index: number;
  /** Coarse index for the dashboard: updated at a third of the frame rate. */
  dashboardIndex: number;
  progress: number;
  /** Fractional frame position, updated every animation frame (no re-render). */
  positionRef: React.MutableRefObject<number>;
}

/**
 * Wall-clock driven playback over a fixed-rate telemetry trace.
 *
 * Three rates share one clock:
 *
 *  - the 3D cockpit reads `positionRef`, which moves every animation frame, so
 *    motion is 60 FPS even though the data is 10 Hz;
 *  - the cockpit's numbers read `index`, at the telemetry rate;
 *  - the engineering dashboard reads `dashboardIndex`, at a sixth of that.
 *
 * The dashboard is what made playback stutter: four recharts panels plus a map
 * and a lap ledger reconcile on every React update, and doing that ten times a
 * second starves the render loop that draws the car. Nothing on a pit wall needs
 * sub-second updates, so it is the side that gets thinned, not the cockpit.
 */
export function useReplayClock(
  frameCount: number,
  options?: { autoplay?: boolean },
): ReplayClock {
  const autoplay = options?.autoplay ?? true;
  const [index, setIndexState] = useState(0);
  const [dashboardIndex, setDashboardState] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeedState] = useState(1);
  const positionRef = useRef(0);
  const indexRef = useRef(0);

  const setIndex = useCallback((next: number) => {
    indexRef.current = next;
    positionRef.current = next;
    setIndexState(next);
    setDashboardState(next);
  }, []);

  useEffect(() => {
    setIndex(0);
    setPlaying(frameCount > 0 && autoplay);
  }, [frameCount, autoplay, setIndex]);

  useEffect(() => {
    if (!playing || frameCount === 0) return;
    let frameId = 0;
    let last = performance.now();
    let carry = 0;

    const tick = (now: number) => {
      const deltaSeconds = Math.min(0.25, (now - last) / 1000);
      last = now;
      carry += deltaSeconds * SAMPLE_RATE_HZ * speed;
      const wholeFrames = Math.floor(carry);
      const base = indexRef.current;
      if (wholeFrames > 0) {
        carry -= wholeFrames;
        indexRef.current = Math.min(frameCount - 1, base + wholeFrames);
        setIndexState(indexRef.current);
        if (indexRef.current % DASHBOARD_STRIDE === 0 || indexRef.current >= frameCount - 1) {
          setDashboardState(indexRef.current);
        }
      }
      positionRef.current = Math.min(frameCount - 1, indexRef.current + carry);
      frameId = requestAnimationFrame(tick);
    };
    frameId = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frameId);
  }, [playing, speed, frameCount]);

  useEffect(() => {
    if (playing && index >= frameCount - 1) setPlaying(false);
  }, [playing, index, frameCount]);

  const play = useCallback(() => {
    if (frameCount > 0 && indexRef.current >= frameCount - 1) setIndex(0);
    setPlaying(true);
  }, [frameCount, setIndex]);

  const pause = useCallback(() => setPlaying(false), []);

  const toggle = useCallback(() => {
    setPlaying((previous) => {
      if (!previous && frameCount > 0 && indexRef.current >= frameCount - 1) setIndex(0);
      return !previous;
    });
  }, [frameCount, setIndex]);

  const seek = useCallback(
    (next: number) => setIndex(clamp(Math.round(next), 0, Math.max(0, frameCount - 1))),
    [frameCount, setIndex],
  );

  const step = useCallback(
    (frames: number) => {
      setPlaying(false);
      setIndex(clamp(indexRef.current + frames, 0, Math.max(0, frameCount - 1)));
    },
    [frameCount, setIndex],
  );

  const reset = useCallback(() => {
    setPlaying(false);
    setIndex(0);
  }, [setIndex]);

  const setSpeed = useCallback((next: number) => setSpeedState(clamp(next, 0.25, 8)), []);

  const controls = useMemo<ReplayClockControls>(
    () => ({ playing, speed, play, pause, toggle, seek, step, reset, setSpeed }),
    [playing, speed, play, pause, toggle, seek, step, reset, setSpeed],
  );

  return {
    ...controls,
    controls,
    index,
    dashboardIndex,
    progress: frameCount > 1 ? index / (frameCount - 1) : 0,
    positionRef,
  };
}
