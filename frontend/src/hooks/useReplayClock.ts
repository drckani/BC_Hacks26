import { useCallback, useEffect, useState } from "react";
import { clamp } from "@/lib/format";

const SAMPLE_RATE_HZ = 10;

export interface ReplayClock {
  index: number;
  playing: boolean;
  speed: number;
  progress: number;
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
 * Mirrors the canonical semantics of `fsae_strategy.replay.ReplayController`:
 * speed is clamped, stepping pauses, and reaching the end stops playback. The
 * browser implementation exists so scrubbing is instant and offline.
 */
export function useReplayClock(frameCount: number, options?: { autoplay?: boolean }): ReplayClock {
  const autoplay = options?.autoplay ?? true;
  const [index, setIndex] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeedState] = useState(1);

  useEffect(() => {
    setIndex(0);
    setPlaying(frameCount > 0 && autoplay);
  }, [frameCount, autoplay]);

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
      if (wholeFrames > 0) {
        carry -= wholeFrames;
        setIndex((previous) => Math.min(frameCount - 1, previous + wholeFrames));
      }
      frameId = requestAnimationFrame(tick);
    };
    frameId = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frameId);
  }, [playing, speed, frameCount]);

  useEffect(() => {
    if (playing && index >= frameCount - 1) setPlaying(false);
  }, [playing, index, frameCount]);

  const play = useCallback(() => {
    setIndex((previous) => (frameCount > 0 && previous >= frameCount - 1 ? 0 : previous));
    setPlaying(true);
  }, [frameCount]);

  const pause = useCallback(() => setPlaying(false), []);

  const toggle = useCallback(() => {
    setPlaying((previous) => {
      if (!previous) {
        setIndex((current) => (frameCount > 0 && current >= frameCount - 1 ? 0 : current));
      }
      return !previous;
    });
  }, [frameCount]);

  const seek = useCallback(
    (next: number) => setIndex(clamp(Math.round(next), 0, Math.max(0, frameCount - 1))),
    [frameCount],
  );

  const step = useCallback(
    (frames: number) => {
      setPlaying(false);
      setIndex((previous) => clamp(previous + frames, 0, Math.max(0, frameCount - 1)));
    },
    [frameCount],
  );

  const reset = useCallback(() => {
    setPlaying(false);
    setIndex(0);
  }, []);

  const setSpeed = useCallback((next: number) => setSpeedState(clamp(next, 0.25, 8)), []);

  return {
    index,
    playing,
    speed,
    progress: frameCount > 1 ? index / (frameCount - 1) : 0,
    play,
    pause,
    toggle,
    seek,
    step,
    reset,
    setSpeed,
  };
}
