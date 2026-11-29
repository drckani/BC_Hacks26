import { useCallback, useEffect, useRef, useState } from "react";
import type { ReplayBundle, SessionInfo } from "@shared/contracts";
import { fetchReplay, fetchSessions } from "@/lib/api";

export type WorkspaceStatus = "loading" | "ready" | "error";

// The platform default: a balanced lift-and-coast stint. The flat-out baseline
// sits in ENERGY_CRITICAL for all 22 laps, so opening on it left the driver cue
// reading "LIFT NOW - CRITICAL" from the first corner to the flag.
const PREFERRED_SESSION = "lift-coast-benchmark";

export interface RaceWorkspace {
  sessions: SessionInfo[];
  sessionId: string | null;
  session: SessionInfo | null;
  bundle: ReplayBundle | null;
  status: WorkspaceStatus;
  error: string | null;
  selectSession: (id: string) => void;
  reload: () => void;
}

/**
 * Owns session discovery and replay retrieval.
 *
 * Replays are immutable for a given dataset, so they are cached client-side;
 * switching between sessions while briefing a driver never re-simulates.
 */
export function useRaceWorkspace(): RaceWorkspace {
  const [sessions, setSessions] = useState<SessionInfo[]>([]);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [bundle, setBundle] = useState<ReplayBundle | null>(null);
  const [status, setStatus] = useState<WorkspaceStatus>("loading");
  const [error, setError] = useState<string | null>(null);
  const [reloadToken, setReloadToken] = useState(0);
  const cache = useRef(new Map<string, ReplayBundle>());

  const reload = useCallback(() => {
    cache.current.clear();
    setBundle(null);
    setReloadToken((token) => token + 1);
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    setStatus("loading");
    setError(null);
    fetchSessions(controller.signal)
      .then((list) => {
        setSessions(list);
        const available = list.filter((session) => session.available);
        if (available.length === 0) {
          setStatus("error");
          setError(
            "No telemetry datasets are available. Generate the reference set with `make data`, then retry.",
          );
          return;
        }
        setSessionId((current) => {
          if (current && available.some((session) => session.id === current)) return current;
          const preferred = available.find((session) => session.id === PREFERRED_SESSION);
          return (preferred ?? available[0]).id;
        });
      })
      .catch((cause: unknown) => {
        if (controller.signal.aborted) return;
        setStatus("error");
        setError(cause instanceof Error ? cause.message : "Unable to reach the strategy API.");
      });
    return () => controller.abort();
  }, [reloadToken]);

  useEffect(() => {
    if (!sessionId) return;
    const cached = cache.current.get(sessionId);
    if (cached) {
      setBundle(cached);
      setStatus("ready");
      setError(null);
      return;
    }
    const controller = new AbortController();
    setBundle(null);
    setStatus("loading");
    setError(null);
    fetchReplay(sessionId, controller.signal)
      .then((replay) => {
        cache.current.set(sessionId, replay);
        setBundle(replay);
        setStatus("ready");
      })
      .catch((cause: unknown) => {
        if (controller.signal.aborted) return;
        setStatus("error");
        setError(cause instanceof Error ? cause.message : "Replay could not be built.");
      });
    return () => controller.abort();
  }, [sessionId]);

  return {
    sessions,
    sessionId,
    session: sessions.find((session) => session.id === sessionId) ?? null,
    bundle,
    status,
    error,
    selectSession: setSessionId,
    reload,
  };
}
