import type { SessionInfo } from "@shared/contracts";

interface AppHeaderProps {
  sessions: SessionInfo[];
  sessionId: string | null;
  onSelectSession: (id: string) => void;
  view: "split" | "cockpit" | "live";
  onChangeView: (view: "split" | "cockpit" | "live") => void;
}

export function AppHeader({ sessions, sessionId, onSelectSession, view, onChangeView }: AppHeaderProps) {
  return (
    <header className="flex h-14 shrink-0 items-center gap-2 border-b border-line bg-surface px-3 sm:gap-4 sm:px-4">
      <div className="flex shrink-0 items-baseline gap-2.5">
        <span className="whitespace-nowrap text-[13px] font-semibold tracking-[0.16em] text-ink sm:text-[15px] sm:tracking-[0.18em]">
          RACE ENGINEER
        </span>
        <span className="eyebrow hidden whitespace-nowrap xl:inline">FSAE EV · Energy Strategy</span>
      </div>

      <div className="ml-auto flex min-w-0 items-center gap-2">
        <label htmlFor="session-select" className="eyebrow hidden whitespace-nowrap md:block">
          Session
        </label>
        <select
          id="session-select"
          value={sessionId ?? ""}
          onChange={(event) => onSelectSession(event.target.value)}
          disabled={sessions.length === 0}
          className="w-[132px] truncate border border-line bg-panel px-2 py-1.5 text-xs text-ink outline-none focus:border-line-strong sm:w-auto sm:max-w-[240px] sm:px-2.5"
        >
          {sessions.map((session) => (
            <option key={session.id} value={session.id} disabled={!session.available}>
              {session.label}
              {session.available ? "" : " (unavailable)"}
            </option>
          ))}
        </select>
      </div>

      <div className="flex shrink-0 items-center border border-line bg-panel p-0.5">
        {(["split", "cockpit", "live"] as const).map((mode) => (
          <button
            key={mode}
            type="button"
            onClick={() => onChangeView(mode)}
            className={`px-2.5 py-1 text-[11px] uppercase tracking-[0.1em] transition-colors ${
              view === mode ? "bg-panel-raised text-ink" : "text-ink-faint hover:text-ink-muted"
            }`}
          >
            {mode === "split" ? "Split" : mode === "cockpit" ? "Cockpit" : "Live"}
          </button>
        ))}
      </div>
    </header>
  );
}
