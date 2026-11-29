import { useLiveFeed } from "@/hooks/useLiveFeed";

/**
 * Live judging view.
 *
 * One large cue, the driver instruction, and the honest health line. It renders
 * exactly what `/api/v1/live` returned: no inference, no smoothing. If the
 * strategy says "fault", this screen says fault.
 */

const CUE_STYLES: Record<string, string> = {
  GREEN: "border-emerald-500/50 bg-emerald-500/10 text-emerald-300",
  YELLOW: "border-amber-500/50 bg-amber-500/10 text-amber-200",
  RED: "border-rose-500/50 bg-rose-500/10 text-rose-200",
};

function headline(liftCue: number, status: string, cue?: string): string {
  if (status === "fault") return "FAULT";
  if (liftCue === 1) return "LIFT";
  if (cue === "RED") return "BRAKE";
  return "PUSH";
}

export function LiveView() {
  const { status, decision, frames, error } = useLiveFeed(true);
  const health = decision?.status ?? "waiting";
  const cue = decision?.driverState?.cue ?? "GREEN";
  const headlineText = decision ? headline(decision.liftCue, decision.status, cue) : "WAITING";

  return (
    <main className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto p-3">
      <section className="border border-line bg-surface p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="eyebrow">Live feed · /api/v1/live</span>
          <span className="text-[11px] uppercase tracking-[0.1em] text-ink-muted">
            {status} · {frames} frames
            {decision ? ` · ${decision.latencyMs.toFixed(2)} ms` : ""}
          </span>
        </div>
        {error ? <p className="mt-2 text-sm text-rose-300">{error}</p> : null}
        {!decision ? (
          <p className="mt-4 text-sm text-ink-muted">
            Waiting for a stream. Start one with{" "}
            <code className="text-ink">python scripts/stream_hid.py datasets/hid_test_1_nominal_push.csv</code>.
          </p>
        ) : null}
      </section>

      {decision ? (
        <>
          <section className={`border p-6 ${CUE_STYLES[cue] ?? CUE_STYLES.GREEN}`}>
            <div className="text-[11px] uppercase tracking-[0.18em] opacity-70">
              {decision.mode}
            </div>
            <div className="mt-2 text-5xl font-semibold tracking-[0.08em]">{headlineText}</div>
            <div className="mt-3 text-sm opacity-90">{decision.driverState?.instruction}</div>
            <div className="mt-1 text-xs opacity-70">{decision.reason}</div>
          </section>

          <section className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            {[
              { label: "Health", value: health },
              { label: "Lap", value: String(decision.lap) },
              {
                label: "Projected finish",
                value: `${(decision.projectedFinishSocPct ?? 0).toFixed(1)} %`,
              },
              { label: "Pack", value: `${(decision.filteredVoltageV ?? 0).toFixed(1)} V` },
            ].map((item) => (
              <div key={item.label} className="border border-line bg-panel px-3 py-2">
                <div className="eyebrow">{item.label}</div>
                <div className="mt-1 text-lg text-ink">{item.value}</div>
              </div>
            ))}
          </section>

          {decision.status !== "ok" ? (
            <section className="border border-rose-500/40 bg-rose-500/5 p-3 text-sm text-rose-200">
              <div className="eyebrow text-rose-300">{decision.status}</div>
              <div className="mt-1">{decision.faultReason || "no detail supplied"}</div>
            </section>
          ) : null}
        </>
      ) : null}
    </main>
  );
}
