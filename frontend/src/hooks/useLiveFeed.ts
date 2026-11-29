import { useCallback, useEffect, useRef, useState } from "react";

/**
 * Live feed client.
 *
 * The judges' stream is fed by `scripts/stream_hid.py` (or the firmware bridge)
 * into `/api/v1/live`. This hook joins the same endpoint as a *monitor*: it
 * receives every decision that stream produces, so the cockpit shows exactly
 * what the strategy told the driver — no second implementation, no polling.
 */

export type LiveStatus = "connecting" | "live" | "closed" | "error";

export interface LiveDecision {
  liftCue: number;
  mode: string;
  reason: string;
  status: string;
  faultReason: string;
  latencyMs: number;
  lap: number;
  driverState?: { cue: string; label: string; instruction: string; severity: number };
  projectedFinishSocPct?: number;
  filteredVoltageV?: number;
}

function socketUrl(): string {
  const base = import.meta.env.VITE_API_BASE as string | undefined;
  if (base) return base.replace(/^http/, "ws").replace(/\/$/, "") + "/api/v1/live";
  const protocol = window.location.protocol === "https:" ? "wss" : "ws";
  return `${protocol}://${window.location.host}/api/v1/live`;
}

export function useLiveFeed(enabled: boolean) {
  const [status, setStatus] = useState<LiveStatus>("closed");
  const [decision, setDecision] = useState<LiveDecision | null>(null);
  const [frames, setFrames] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const socketRef = useRef<WebSocket | null>(null);
  const retryRef = useRef<number | null>(null);

  const close = useCallback(() => {
    if (retryRef.current !== null) {
      window.clearTimeout(retryRef.current);
      retryRef.current = null;
    }
    socketRef.current?.close();
    socketRef.current = null;
    setStatus("closed");
  }, []);

  useEffect(() => {
    if (!enabled) {
      close();
      return;
    }
    let cancelled = false;

    const connect = () => {
      if (cancelled) return;
      setStatus("connecting");
      const socket = new WebSocket(socketUrl());
      socketRef.current = socket;

      socket.onopen = () => {
        setStatus("live");
        setError(null);
        socket.send(JSON.stringify({ role: "monitor" }));
      };
      socket.onmessage = (event) => {
        try {
          const message = JSON.parse(event.data as string) as {
            type?: string;
            detail?: string;
          } & LiveDecision;
          if (message.type === "ready" || message.type === "monitor") return;
          if (message.type === "error") {
            setError(message.detail ?? "live endpoint error");
            return;
          }
          if (message.type === "decision") {
            setDecision(message);
            setFrames((count) => count + 1);
          }
        } catch {
          setError("unreadable frame from the live endpoint");
        }
      };
      socket.onerror = () => {
        setStatus("error");
        setError("cannot reach /api/v1/live — is the API running?");
      };
      socket.onclose = () => {
        if (cancelled) return;
        setStatus("closed");
        // A dropped socket mid-lap must not look like "no cue": reconnect.
        retryRef.current = window.setTimeout(connect, 1500);
      };
    };

    connect();
    return () => {
      cancelled = true;
      close();
    };
  }, [enabled, close]);

  return { status, decision, frames, error };
}
