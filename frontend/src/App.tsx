import { useEffect, useState } from "react";
import { AppHeader } from "@/components/layout/AppHeader";
import { StatusScreen } from "@/components/layout/StatusScreen";
import { CockpitView } from "@/components/cockpit/CockpitView";
import { EngineeringDashboard } from "@/components/dashboard/EngineeringDashboard";
import { useRaceWorkspace } from "@/hooks/useRaceWorkspace";
import { useReplayClock } from "@/hooks/useReplayClock";

type ViewMode = "split" | "cockpit";

export default function App() {
  const workspace = useRaceWorkspace();
  const [view, setView] = useState<ViewMode>("split");

  const frameCount = workspace.bundle?.frames.length ?? 0;
  const clock = useReplayClock(frameCount);
  const frame = workspace.bundle?.frames[clock.index];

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

      {!workspace.bundle || !frame ? (
        <StatusScreen status={workspace.status} error={workspace.error} onRetry={workspace.reload} />
      ) : view === "cockpit" ? (
        <main className="min-h-0 flex-1 overflow-y-auto p-3">
          <div className="mx-auto h-full max-w-[880px]">
            <CockpitView
              frame={frame}
              strategy={workspace.bundle.strategy}
              totalLaps={workspace.bundle.session.lapCount}
              startLap={workspace.bundle.session.startLap}
              kind={workspace.bundle.session.kind}
            />
          </div>
        </main>
      ) : (
        <main className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto p-3 lg:grid lg:grid-cols-[minmax(340px,0.42fr)_1fr] lg:gap-3 lg:overflow-hidden">
          <div className="min-h-[600px] lg:min-h-0 lg:h-full">
            <CockpitView
              frame={frame}
              strategy={workspace.bundle.strategy}
              totalLaps={workspace.bundle.session.lapCount}
              startLap={workspace.bundle.session.startLap}
              kind={workspace.bundle.session.kind}
            />
          </div>
          <EngineeringDashboard bundle={workspace.bundle} clock={clock} frame={frame} />
        </main>
      )}
    </div>
  );
}
