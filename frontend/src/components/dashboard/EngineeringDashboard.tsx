import { memo, useMemo } from "react";
import type { ReplayBundle, ReplayFrame } from "@shared/contracts";
import type { ReplayClockControls } from "@/hooks/useReplayClock";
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
  controls: ReplayClockControls;
  frame: ReplayFrame;
  dashboardIndex: number;
  frameCount: number;
}

/**
 * Pit-wall surface. Reading order mirrors the story: what happened at stint
 * level, why the last cue fired, what the energy books look like, then the
 * channels and the lap ledger.
 *
 * Memoised on purpose: the cockpit needs a re-render per telemetry packet, this
 * side does not. Its props only change on the coarse dashboard tick, so the
 * charts and the map stay out of the render loop that draws the car.
 */
export const EngineeringDashboard = memo(function EngineeringDashboard({
  bundle,
  controls,
  frame,
  dashboardIndex,
  frameCount,
}: EngineeringDashboardProps) {
  const chartData = useMemo(() => downsample(bundle.frames, 900), [bundle.frames]);

  return (
    <div className="flex min-h-0 flex-col gap-3 [&>*]:shrink-0 lg:overflow-y-auto lg:pb-1 lg:pr-1">
      <div className="flex items-baseline gap-3">
        <span className="eyebrow">Engineering dashboard</span>
        <span className="truncate text-[11px] text-ink-faint" title={bundle.session.description}>
          {bundle.session.description}
        </span>
      </div>

      <ReplayControls
        controls={controls}
        index={dashboardIndex}
        frameCount={frameCount}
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
});
