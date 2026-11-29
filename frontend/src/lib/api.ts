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
  getJson<ReplayBundle>(`/api/v1/sessions/${encodeURIComponent(sessionId)}/replay`, signal).then(
    (bundle) => {
      assertReplayContract(bundle);
      return bundle;
    },
  );

/**
 * Fields the current UI reads without a fallback.
 *
 * A backend left running from an older commit serves a replay that is valid
 * JSON but missing these, which used to surface as `undefined.toFixed` and a
 * blank screen. Failing here names the real problem instead.
 */
const REQUIRED_FRAME_FIELDS = [
  "lapsRemaining",
  "cornerIndex",
  "cornerDeltaKwh",
  "cornerCompliancePct",
  "cornerDistanceM",
  "confidenceReason",
  "lapDeltaKwh",
  "expectedRecoveryKwh",
  "expectedTimeLossS",
  "learnedBiasM",
  "brakeCue",
  "finishVerdict",
  "explainCause",
  "explainAction",
  "energyPerLapKwh",
  "learningStatus",
] as const;

export function assertReplayContract(bundle: ReplayBundle): void {
  const frame = bundle?.frames?.[0];
  if (!frame) {
    throw new Error("The strategy API returned a replay with no frames.");
  }
  const missing = REQUIRED_FRAME_FIELDS.filter(
    (field) => (frame as unknown as Record<string, unknown>)[field] === undefined,
  );
  const firstLap = bundle.laps?.[0] as unknown as Record<string, unknown> | undefined;
  if (firstLap && firstLap.liftTimeline === undefined) {
    missing.push("liftTimeline" as (typeof REQUIRED_FRAME_FIELDS)[number]);
  }
  if (missing.length > 0) {
    throw new Error(
      `The strategy API is serving an older replay format (missing ${missing.join(
        ", ",
      )}). Restart the backend so it matches this frontend — stop uvicorn and run \`make api\` — then retry.`,
    );
  }
}
