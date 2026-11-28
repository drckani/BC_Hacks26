import { useMemo } from "react";
import type { ReplayFrame, TrackMap, TrackPoint } from "@shared/contracts";
import { Panel } from "@/components/primitives/Panel";
import { formatDistance } from "@/lib/format";

interface TrackMapPanelProps {
  track: TrackMap;
  frame: ReplayFrame;
}

const SIZE = 240;

interface Geometry {
  path: string;
  zonePaths: string[];
  project: (point: TrackPoint) => { x: number; y: number };
}

function buildGeometry(track: TrackMap): Geometry {
  const xs = track.points.map((point) => point.xM);
  const zs = track.points.map((point) => point.zM);
  const minX = Math.min(...xs);
  const maxX = Math.max(...xs);
  const minZ = Math.min(...zs);
  const maxZ = Math.max(...zs);
  const spanX = Math.max(1, maxX - minX);
  const spanZ = Math.max(1, maxZ - minZ);
  const pad = 16;
  const scale = Math.min((SIZE - 2 * pad) / spanX, (SIZE - 2 * pad) / spanZ);
  const offsetX = pad + (SIZE - 2 * pad - spanX * scale) / 2;
  const offsetY = pad + (SIZE - 2 * pad - spanZ * scale) / 2;

  const project = (point: TrackPoint) => ({
    x: offsetX + (point.xM - minX) * scale,
    y: offsetY + (point.zM - minZ) * scale,
  });

  const toPath = (points: TrackPoint[], close: boolean) =>
    points
      .map((point, index) => {
        const projected = project(point);
        return `${index === 0 ? "M" : "L"}${projected.x.toFixed(1)} ${projected.y.toFixed(1)}`;
      })
      .join(" ") + (close ? " Z" : "");

  const zonePaths = track.zones
    .map((zone) =>
      toPath(
        track.points.filter((point) => point.distanceM >= zone.startM - 1 && point.distanceM <= zone.endM + 1),
        false,
      ),
    )
    .filter((path) => path.length > 0);

  return { path: toPath(track.points, true), zonePaths, project };
}

export function TrackMapPanel({ track, frame }: TrackMapPanelProps) {
  const geometry = useMemo(() => buildGeometry(track), [track]);
  const carPoint = track.points[Math.min(track.points.length - 1, Math.round(frame.lapDistanceM))];
  const car = carPoint ? geometry.project(carPoint) : { x: 0, y: 0 };
  const cueColor =
    frame.driverCue === "RED"
      ? "var(--color-critical)"
      : frame.driverCue === "YELLOW"
        ? "var(--color-caution)"
        : "var(--color-accent)";

  return (
    <Panel
      title="Track"
      action={<span className="tabular text-[11px] text-ink-muted">{formatDistance(frame.lapDistanceM)}</span>}
    >
      <div className="flex gap-4">
        <svg
          viewBox={`0 0 ${SIZE} ${SIZE}`}
          className="h-[210px] w-[210px] shrink-0"
          role="img"
          aria-label="Circuit map with braking zones and vehicle position"
        >
          <path d={geometry.path} fill="none" stroke="var(--color-line)" strokeWidth={11} strokeLinejoin="round" />
          <path d={geometry.path} fill="none" stroke="var(--color-line-strong)" strokeWidth={1.5} strokeLinejoin="round" />
          {geometry.zonePaths.map((path, index) => (
            <path
              key={index}
              d={path}
              fill="none"
              stroke="var(--color-caution)"
              strokeWidth={4}
              strokeOpacity={0.55}
              strokeLinecap="round"
            />
          ))}
          <circle cx={car.x} cy={car.y} r={9} fill={cueColor} opacity={0.14} />
          <circle cx={car.x} cy={car.y} r={3.6} fill={cueColor} />
          {track.points[0] && (
            <circle
              cx={geometry.project(track.points[0]).x}
              cy={geometry.project(track.points[0]).y}
              r={2}
              fill="var(--color-ink-faint)"
            />
          )}
        </svg>

        <div className="flex min-w-0 flex-1 flex-col justify-between">
          <div>
            <div className="eyebrow">Braking zones</div>
            <div className="mt-1.5 space-y-1">
              {track.zones.map((zone) => {
                const distance = frame.lapDistanceM;
                const ahead =
                  zone.startM >= distance ? zone.startM - distance : zone.startM + track.lengthM - distance;
                return (
                  <div key={zone.index} className="flex items-center justify-between text-[11px]">
                    <span className="text-ink-muted">Z{zone.index + 1}</span>
                    <span className="tabular text-ink-faint">{Math.round(ahead)} m ahead</span>
                  </div>
                );
              })}
            </div>
          </div>
          <dl className="mt-3 border-t border-line pt-2 text-[11px]">
            <div className="flex justify-between py-0.5">
              <dt className="text-ink-faint">Sector</dt>
              <dd className="tabular text-ink">{frame.sector}</dd>
            </div>
            <div className="flex justify-between py-0.5">
              <dt className="text-ink-faint">Corner radius</dt>
              <dd className="tabular text-ink">
                {frame.cornerRadiusM > 0 ? `${Math.round(frame.cornerRadiusM)} m` : "straight"}
              </dd>
            </div>
            <div className="flex justify-between py-0.5">
              <dt className="text-ink-faint">Lift window</dt>
              <dd className={frame.inLiftWindow ? "text-caution" : "text-ink-faint"}>
                {frame.inLiftWindow ? "ACTIVE" : "—"}
              </dd>
            </div>
          </dl>
        </div>
      </div>
    </Panel>
  );
}
