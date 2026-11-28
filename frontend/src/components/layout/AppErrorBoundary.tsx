import { Component, type ErrorInfo, type ReactNode } from "react";

interface Props {
  children: ReactNode;
}

interface State {
  error: Error | null;
}

/**
 * A render fault must never leave the cockpit blank: during a race weekend a
 * silent black screen is indistinguishable from a lost display. This boundary
 * keeps a readable failure on screen and logs the component stack.
 */
export class AppErrorBoundary extends Component<Props, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    console.error("Race Engineer render failure", error, info.componentStack);
  }

  render(): ReactNode {
    const { error } = this.state;
    if (!error) return this.props.children;

    return (
      <div className="flex h-dvh flex-col items-center justify-center gap-4 bg-void px-6 text-center">
        <div className="border border-critical/40 bg-critical/5 px-6 py-5">
          <p className="eyebrow text-critical">Display fault</p>
          <p className="mt-2 max-w-md text-sm text-ink-muted">
            The interface could not render. Telemetry and the strategy engine are unaffected.
          </p>
          <p className="mt-3 font-mono text-[11px] text-ink-faint">{error.message}</p>
        </div>
        <button
          type="button"
          onClick={() => window.location.reload()}
          className="border border-line-strong px-4 py-2 text-xs uppercase tracking-[0.12em] text-ink hover:border-ink-muted"
        >
          Reload
        </button>
      </div>
    );
  }
}
