import { useCallback, useEffect, useRef, useState } from "react";
import { clamp } from "@/lib/format";

const SAMPLE_RATE_HZ = 10;

export interface ReplayClock {
  index: number;
  playing: boolean;
  speed: number;
  progress: number;
  /** Fractional frame position, updated every animation frame (no re-render). */
  positionRef: React.MutableRefObject<number>;
  play: () => void;
  pause: () => void;
  toggle: () => void;
  seek: (index: number) => void;
  step: (frames: number) => void;
  reset: () => void;
  setSpeed: (speed: number) => void;
}

/**
 * Wall-clock driven playback over a fixed-rate telemetry trace.
 *
 * The React state (`index`) updates at the telemetry rate; the continuous
 * `positionRef` updates on every animation frame. The 3D cockpit reads the ref,
 * which is what lets a 10 Hz dataset drive 60 FPS motion without re-rendering
 * React sixty times a second.
 */
export function useReplayClock(frameCount: number, options?: { autoplay?: boolean }): ReplayClock {
  const autoplay = options?.autoplay ?? true;
  const [index, setIndexState] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeedState] = useState(1);
  const positionRef = useRef(0);
  const indexRef = useRef(0);

  const setIndex = useCallback((next: number) => {
    indexRef.current = next;
    positionRef.current = next;
    setIndexState(next);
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

  return {
    index,
    playing,
    speed,
    progress: frameCount > 1 ? index / (frameCount - 1) : 0,
    positionRef,
    play,
    pause,
    toggle,
    seek,
    step,
    reset,
    setSpeed,
  };
}
