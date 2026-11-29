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
      const normalised = normaliseSchema2(bundle);
      assertReplayContract(normalised);
      return normalised;
    },
  );

/**
 * Schema 2 adapter.
 *
 * The deployed strategy server is the version on `main`: it publishes the
 * scored coast band (`liftCue`, `liftDistanceM`, `remainingLiftM`, `brakeCue`)
 * but not the per-corner lift fields this cockpit was built against. Rather
 * than refuse the server, the three display fields the cockpit needs are
 * derived from the band cue that schema 2 does publish, in the same order the
 * driver follows: brake if the lamp is red, lift if the coast band is active,
 * push otherwise.
 */
function normaliseSchema2(bundle: ReplayBundle): ReplayBundle {
  if (bundle.replaySchema !== 2 || !bundle.frames?.length) return bundle;
  const frames = bundle.frames.map((frame) => {
    const row = frame as unknown as Record<string, unknown>;
    if (row.drivePhase !== undefined) return frame;
    const phase = frame.brakeCue ? "BRAKE" : frame.liftCue ? "LIFT" : "PUSH";
    return {
      ...frame,
      drivePhase: phase,
      driverLift: frame.liftCue ? 1 : 0,
      distToLiftPointM: frame.liftCue ? 0 : Math.max(0, frame.remainingLiftM ?? 0),
      liftLeadM: frame.liftDistanceM ?? 0,
      liftPointOffsetM: 0,
      liftPointLaps: 0,
      liftPointSettled: false,
    } as (typeof bundle.frames)[number];
  });
  return { ...bundle, frames };
}

/**
 * Fields the current UI reads without a fallback.
 *
 * A backend left running from an older commit serves a replay that is valid
 * JSON but missing these, which used to surface as `undefined.toFixed` and a
 * blank screen. Failing here names the real problem instead.
 */
const REPLAY_SCHEMA = 4;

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
  "cueObeyed",
  "cueIssued",
  "powerViKw",
  "cuesIssued",
  "cuesEvaluated",
  "cuesAnswered",
] as const;

function apiOrigin(): string {
  if (API_BASE) return `the API at ${API_BASE}`;
  const origin = typeof window === "undefined" ? "the API" : window.location.origin;
  return `${origin}/api (via the dev proxy)`;
}

export function assertReplayContract(bundle: ReplayBundle): void {
  const frame = bundle?.frames?.[0];
  if (!frame) {
    throw new Error("The strategy API returned a replay with no frames.");
  }

  // Checked first: a missing marker means the responding process predates this
  // handshake, so every newer field will be missing too and one clear sentence
  // beats a list of field names.
  if (bundle.replaySchema !== REPLAY_SCHEMA) {
    const served = bundle.replaySchema ?? "no schema marker";
    throw new Error(
      `This cockpit speaks replay schema ${REPLAY_SCHEMA}, but ${apiOrigin()} returned schema ${served}. ` +
        "An older backend is still answering: run `make restart` to stop whatever holds port 8000 " +
        "and start the current API, then Retry. If VITE_API_BASE is set, check it points at that server.",
    );
  }
  const missing = REQUIRED_FRAME_FIELDS.filter(
    (field) => (frame as unknown as Record<string, unknown>)[field] === undefined,
  );
  const firstLap = bundle.laps?.[0] as unknown as Record<string, unknown> | undefined;
  if (firstLap && firstLap.liftTimeline === undefined) {
    missing.push("liftTimeline" as (typeof REQUIRED_FRAME_FIELDS)[number]);
  }
  if (missing.length > 0) {
    const named = missing.slice(0, 4).join(", ");
    const rest = missing.length > 4 ? ` and ${missing.length - 4} more` : "";
    throw new Error(
      `${apiOrigin()} returned replay schema ${REPLAY_SCHEMA} without ${named}${rest}. ` +
        "The backend and the cockpit are from different commits — run `make restart`, then Retry.",
    );
  }
}
