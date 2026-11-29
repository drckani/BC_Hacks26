import { useMemo } from "react";
import type { ReplayBundle, ReplayFrame } from "@shared/contracts";
import type { ReplayClock } from "@/hooks/useReplayClock";
import { downsample } from "@/lib/series";
import { ReplayControls } from "@/components/dashboard/ReplayControls";
import { SessionStrip } from "@/components/dashboard/SessionStrip";
import { TelemetryCharts } from "@/components/dashboard/TelemetryCharts";
import { StrategyTrace } from "@/components/dashboard/StrategyTrace";
import { DecisionEnginePanel } from "@/components/dashboard/DecisionEnginePanel";
import { EnergyLedger } from "@/components/dashboard/EnergyLedger";
import { TrackMapPanel } from "@/components/dashboard/TrackMapPanel";
import { LapTable } from "@/components/dashboard/LapTable";
import { LiftTimeline } from "@/components/dashboard/LiftTimeline";

interface EngineeringDashboardProps {
  bundle: ReplayBundle;
  clock: ReplayClock;
  frame: ReplayFrame;
}

/**
 * Pit-wall surface. Reading order mirrors the story: what happened at stint
 * level, why the last cue fired, what the energy books look like, then the
 * channels and the lap ledger.
 */
export function EngineeringDashboard({ bundle, clock, frame }: EngineeringDashboardProps) {
  const chartData = useMemo(() => downsample(bundle.frames, 900), [bundle.frames]);

  return (
    // Each section is a fixed-height block inside a scrolling column. Without
    // shrink-0 the flex algorithm crushes the transport bar to a sliver as soon
    // as the charts overflow the viewport.
    <div className="flex min-h-0 flex-col gap-3 [&>*]:shrink-0 lg:overflow-y-auto lg:pb-1 lg:pr-1">
      <div className="flex items-baseline gap-3">
        <span className="eyebrow">Engineering dashboard</span>
        <span className="truncate text-[11px] text-ink-faint" title={bundle.session.description}>
          {bundle.session.description}
        </span>
      </div>

      <ReplayControls
        clock={clock}
        frameCount={bundle.frames.length}
        totalDurationS={bundle.summary.durationS}
        frameTimeS={frame.timeS}
      />

      <SessionStrip summary={bundle.summary} strategy={bundle.strategy} />

      <DecisionEnginePanel frame={frame} strategy={bundle.strategy} budget={bundle.session.budget} />

      <EnergyLedger frame={frame} budget={bundle.session.budget} strategy={bundle.strategy} />

      <TelemetryCharts
        data={chartData}
        cursorS={frame.timeS}
        cutoffVoltageV={bundle.strategy.limits.cutoffVoltageV}
        reserveSocPct={bundle.strategy.reserveFloorPct}
      />

      <div className="grid grid-cols-1 gap-3 xl:grid-cols-[1.05fr_1fr]">
        <StrategyTrace frames={bundle.frames} cursorS={frame.timeS} totalDurationS={bundle.summary.durationS} />
        <TrackMapPanel track={bundle.track} frame={frame} frames={bundle.frames} />
      </div>

      <div className="grid grid-cols-1 gap-3 xl:grid-cols-[0.85fr_1.15fr]">
        <LiftTimeline laps={bundle.laps} activeLap={frame.lap} />
        <LapTable laps={bundle.laps} activeLap={frame.lap} />
      </div>
    </div>
  );
}
