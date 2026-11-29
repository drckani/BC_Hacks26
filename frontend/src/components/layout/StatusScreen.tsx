interface StatusScreenProps {
  status: "loading" | "ready" | "error";
  error: string | null;
  onRetry: () => void;
}

export function StatusScreen({ status, error, onRetry }: StatusScreenProps) {
  if (status === "loading") {
    return (
      <div className="flex flex-1 flex-col items-center justify-center gap-3">
        <div className="size-6 animate-spin rounded-full border-2 border-line-strong border-t-data" />
        <p className="eyebrow">Building replay from telemetry</p>
      </div>
    );
  }

  return (
    <div className="flex flex-1 flex-col items-center justify-center gap-4 px-6 text-center">
      <div className="border border-critical/40 bg-critical/5 px-6 py-5">
        <p className="eyebrow text-critical">Replay unavailable</p>
        <p className="mt-2 max-w-md text-sm text-ink-muted">
          {error ?? "The strategy API did not return a replay."}
        </p>
        <p className="mt-3 font-mono text-[11px] text-ink-faint">
          Start the backend with `make restart`, then retry.
        </p>
      </div>
      <button
        type="button"
        onClick={onRetry}
        className="border border-line-strong px-4 py-2 text-xs uppercase tracking-[0.12em] text-ink hover:border-ink-muted"
      >
        Retry
      </button>
    </div>
  );
}
