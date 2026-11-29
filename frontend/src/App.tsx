import { Suspense, lazy, useEffect, useState } from "react";
import { AppHeader } from "@/components/layout/AppHeader";
import { StatusScreen } from "@/components/layout/StatusScreen";
// The cockpit pulls in three.js; loading it lazily keeps the first paint and
// the engineering dashboard out of that cost entirely.
const CockpitView = lazy(() =>
  import("@/components/cockpit/CockpitView").then((module) => ({ default: module.CockpitView })),
);
import { LiveView } from "@/components/live/LiveView";
import { EngineeringDashboard } from "@/components/dashboard/EngineeringDashboard";
import { useRaceWorkspace } from "@/hooks/useRaceWorkspace";
import { useReplayClock } from "@/hooks/useReplayClock";

type ViewMode = "split" | "cockpit" | "live";

export default function App() {
  const workspace = useRaceWorkspace();
  const [view, setView] = useState<ViewMode>("split");

  const frameCount = workspace.bundle?.frames.length ?? 0;
  const clock = useReplayClock(frameCount);
  const frame = workspace.bundle?.frames[clock.index];
  const dashboardFrame =
    workspace.bundle?.frames[
      Math.min(frameCount - 1, Math.max(0, clock.dashboardIndex))
    ] ?? frame;

  const { toggle, step } = clock;
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      if (target && ["INPUT", "SELECT", "TEXTAREA"].includes(target.tagName)) return;
      if (event.code === "Space") {
        event.preventDefault();
        toggle();
      } else if (event.key === "ArrowRight") {
        event.preventDefault();
        step(1);
      } else if (event.key === "ArrowLeft") {
        event.preventDefault();
        step(-1);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [toggle, step]);

  return (
    <div className="flex h-dvh flex-col bg-void">
      <AppHeader
        sessions={workspace.sessions}
        sessionId={workspace.sessionId}
        onSelectSession={workspace.selectSession}
        view={view}
        onChangeView={setView}
      />

      {view === "live" ? (
        <LiveView />
      ) : !workspace.bundle || !frame || !dashboardFrame ? (
        <StatusScreen status={workspace.status} error={workspace.error} onRetry={workspace.reload} />
      ) : view === "cockpit" ? (
        <main className="min-h-0 flex-1 overflow-y-auto p-3">
          <div className="mx-auto h-full max-w-[880px]">
            <Suspense fallback={<div className="p-4 text-sm text-ink-muted">Loading cockpit…</div>}>
              <CockpitView bundle={workspace.bundle} clock={clock} frame={frame} />
            </Suspense>
          </div>
        </main>
      ) : (
        <main className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto p-3 lg:grid lg:grid-cols-[minmax(340px,0.42fr)_1fr] lg:gap-3 lg:overflow-hidden">
          <div className="min-h-[600px] lg:min-h-0 lg:h-full">
            <Suspense fallback={<div className="p-4 text-sm text-ink-muted">Loading cockpit…</div>}>
              <CockpitView bundle={workspace.bundle} clock={clock} frame={frame} />
            </Suspense>
          </div>
          <EngineeringDashboard
            bundle={workspace.bundle}
            controls={clock.controls}
            frame={dashboardFrame}
            dashboardIndex={clock.dashboardIndex}
            frameCount={frameCount}
          />
        </main>
      )}
    </div>
  );
}
