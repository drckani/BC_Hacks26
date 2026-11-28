import type { HealthResponse, ReplayBundle, SessionInfo, StrategyDescriptor } from "@shared/contracts";

const API_BASE = import.meta.env.VITE_API_BASE ?? "";

async function getJson<T>(path: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    signal,
    headers: { Accept: "application/json" },
  });
  if (!response.ok) {
    let detail = `${response.status} ${response.statusText}`;
    try {
      const body = (await response.json()) as { detail?: string };
      if (body.detail) detail = body.detail;
    } catch {
      // Non-JSON error body: keep the status line.
    }
    throw new Error(detail);
  }
  return (await response.json()) as T;
}

export const fetchHealth = (signal?: AbortSignal) => getJson<HealthResponse>("/api/v1/health", signal);

export const fetchSessions = (signal?: AbortSignal) =>
  getJson<SessionInfo[]>("/api/v1/sessions", signal);

export const fetchStrategy = (signal?: AbortSignal) =>
  getJson<StrategyDescriptor>("/api/v1/strategy", signal);

export const fetchReplay = (sessionId: string, signal?: AbortSignal) =>
  getJson<ReplayBundle>(`/api/v1/sessions/${encodeURIComponent(sessionId)}/replay`, signal);
