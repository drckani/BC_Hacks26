import type { ReplayClockControls } from "@/hooks/useReplayClock";
import { formatClock } from "@/lib/format";
import { PauseIcon, PlayIcon, ResetIcon, StepBackIcon, StepForwardIcon } from "@/components/primitives/Icons";
import { Panel } from "@/components/primitives/Panel";

interface ReplayControlsProps {
  controls: ReplayClockControls;
  index: number;
  frameCount: number;
  totalDurationS: number;
  frameTimeS: number;
}

const SPEEDS = [0.25, 0.5, 1, 2, 4];

export function ReplayControls({
  controls,
  index,
  frameCount,
  totalDurationS,
  frameTimeS,
}: ReplayControlsProps) {
  return (
    <Panel dense>
      <div className="flex flex-wrap items-center gap-2 px-3 py-2.5">
        <ControlButton label={controls.playing ? "Pause" : "Play"} onClick={controls.toggle}>
          {controls.playing ? <PauseIcon /> : <PlayIcon />}
        </ControlButton>
        <ControlButton label="Step back" onClick={() => controls.step(-1)}>
          <StepBackIcon />
        </ControlButton>
        <ControlButton label="Step forward" onClick={() => controls.step(1)}>
          <StepForwardIcon />
        </ControlButton>
        <ControlButton label="Reset" onClick={controls.reset}>
          <ResetIcon />
        </ControlButton>

        <div className="mx-1 h-6 w-px bg-line" />

        <div className="min-w-[160px] flex-1">
          <input
            type="range"
            min={0}
            max={Math.max(0, frameCount - 1)}
            value={index}
            onChange={(event) => controls.seek(Number(event.target.value))}
            aria-label="Timeline"
            className="w-full"
          />
        </div>

        <span className="tabular text-xs text-ink-muted">
          {formatClock(frameTimeS)}
          <span className="text-ink-faint"> / {formatClock(totalDurationS)}</span>
        </span>

        <label className="ml-1 flex items-center gap-1.5">
          <span className="eyebrow">Speed</span>
          <select
            value={controls.speed}
            onChange={(event) => controls.setSpeed(Number(event.target.value))}
            className="border border-line bg-panel px-1.5 py-1 text-[11px] text-ink outline-none"
            aria-label="Playback speed"
          >
            {SPEEDS.map((speed) => (
              <option key={speed} value={speed}>
                {speed}×
              </option>
            ))}
          </select>
        </label>
      </div>
    </Panel>
  );
}

function ControlButton({
  label,
  onClick,
  children,
}: {
  label: string;
  onClick: () => void;
  children: React.ReactNode;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      title={label}
      aria-label={label}
      className="flex size-8 items-center justify-center border border-line bg-panel-raised text-ink-muted transition-colors hover:border-line-strong hover:text-ink"
    >
      {children}
    </button>
  );
}
