import { useMemo } from "react";
import { motion } from "framer-motion";
import type { ReplayFrame, TrackMap, TrackPoint } from "@shared/contracts";
import { Panel } from "@/components/primitives/Panel";
import { formatDistance } from "@/lib/format";
import { buildLiftWindows } from "@/lib/series";

interface TrackMapPanelProps {
  track: TrackMap;
  frame: ReplayFrame;
  frames: ReplayFrame[];
}

const SIZE = 240;

interface Geometry {
  path: string;
  zones: { path: string; startM: number }[];
  project: (point: TrackPoint) => { x: number; y: number };
  pathBetween: (startM: number, endM: number) => string;
  /** Interpolated map position at a lap distance, in svg units. */
  pointAt: (distanceM: number) => { x: number; y: number };
  /** Map heading in degrees at a lap distance. */
  headingAt: (distanceM: number) => number;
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

  const length = track.lengthM;

  // A window may wrap through the start line; splitting avoids drawing a chord
  // straight across the circuit.
  const pathBetween = (startM: number, endM: number) => {
    const spans: string[] = [];
    const collect = (from: number, to: number) => {
      const points = track.points.filter(
        (point) => point.distanceM >= from - 1 && point.distanceM <= to + 1,
      );
      if (points.length > 1) spans.push(toPath(points, false));
    };
    if (endM >= startM) {
      collect(startM, endM);
    } else {
      collect(startM, length);
      collect(0, endM);
    }
    return spans.join(" ");
  };

  // The car marker is interpolated between survey points: rounding to the
  // nearest metre makes it jump, and a spring makes it lag. Straight lerp is
  // both smooth and exactly where the simulator says the car is.
  const pointAt = (distanceM: number) => {
    const points = track.points;
    if (points.length === 0) return { x: 0, y: 0 };
    const wrapped = ((distanceM % length) + length) % length;
    let lower = 0;
    let upper = points.length - 1;
    for (let index = 0; index < points.length; index += 1) {
      if (points[index].distanceM <= wrapped) lower = index;
      else {
        upper = index;
        break;
      }
    }
    const a = points[lower];
    const b = points[upper];
    let span = b.distanceM - a.distanceM;
    if (span <= 0) span += length;
    let progress = wrapped - a.distanceM;
    if (progress < 0) progress += length;
    const t = span > 0 ? Math.min(1, Math.max(0, progress / span)) : 0;
    return project({
      xM: a.xM + (b.xM - a.xM) * t,
      zM: a.zM + (b.zM - a.zM) * t,
      distanceM: wrapped,
    } as TrackPoint);
  };

  const headingAt = (distanceM: number) => {
    const here = pointAt(distanceM);
    const ahead = pointAt(distanceM + 6);
    return (Math.atan2(ahead.x - here.x, -(ahead.y - here.y)) * 180) / Math.PI;
  };

  return {
    path: toPath(track.points, true),
    zones: track.zones.map((zone) => ({
      path: toPath(
        track.points.filter(
          (point) => point.distanceM >= zone.startM - 1 && point.distanceM <= zone.endM + 1,
        ),
        false,
      ),
      startM: zone.startM,
    })),
    project,
    pathBetween,
    pointAt,
    headingAt,
  };
}

/**
 * Animated circuit map: vehicle position, completed lift windows, the current
 * one, and the window the governor is planning for the next braking zone.
 */
export function TrackMapPanel({ track, frame, frames }: TrackMapPanelProps) {
  const geometry = useMemo(() => buildGeometry(track), [track]);
  const windows = useMemo(() => buildLiftWindows(frames), [frames]);

  const car = geometry.pointAt(frame.lapDistanceM);

  const cueColor =
    frame.driverCue === "RED"
      ? "var(--color-critical)"
      : frame.driverCue === "YELLOW"
        ? "var(--color-caution)"
        : "var(--color-accent)";

  const headingDeg = geometry.headingAt(frame.lapDistanceM);
  const progressPct = track.lengthM > 0 ? (frame.lapDistanceM / track.lengthM) * 100 : 0;
  const currentCorner = track.corners.find(
    (corner) => frame.lapDistanceM >= corner.startM && frame.lapDistanceM <= corner.endM,
  );

  const completed = windows.filter((window) => window.endIndex <= frame.index);
  const current = windows.find(
    (window) => window.startIndex <= frame.index && window.endIndex >= frame.index,
  );

  const plannedStart = (frame.nextBrakeAtM - frame.liftDistanceM + track.lengthM) % track.lengthM;
  const plannedPath = geometry.pathBetween(plannedStart, frame.nextBrakeAtM);

  return (
    <Panel
      title="Track"
      action={
        <span className="tabular text-[11px] text-ink-muted">
          {formatDistance(frame.lapDistanceM)} / {formatDistance(track.lengthM)}
        </span>
      }
    >
      <div className="flex gap-4">
        <svg
          viewBox={`0 0 ${SIZE} ${SIZE}`}
          className="h-[210px] w-[210px] shrink-0"
          role="img"
          aria-label="Circuit map with braking zones, completed lift windows and vehicle position"
        >
          <path d={geometry.path} fill="none" stroke="var(--color-line)" strokeWidth={11} strokeLinejoin="round" />
          <path d={geometry.path} fill="none" stroke="var(--color-line-strong)" strokeWidth={1.5} strokeLinejoin="round" />

          {/* Corners already driven this lap. */}
          {track.corners
            .filter((corner) => corner.endM <= frame.lapDistanceM)
            .map((corner) => (
              <path
                key={`done-${corner.startM}`}
                d={geometry.pathBetween(corner.startM, corner.endM)}
                fill="none"
                stroke="var(--color-accent)"
                strokeWidth={3.5}
                strokeOpacity={0.4}
                strokeLinecap="round"
              />
            ))}

          {currentCorner && (
            <path
              d={geometry.pathBetween(currentCorner.startM, currentCorner.endM)}
              fill="none"
              stroke="var(--color-data)"
              strokeWidth={5}
              strokeLinecap="round"
            />
          )}

          {geometry.zones.map((zone, index) => (
            <path
              key={index}
              d={zone.path}
              fill="none"
              stroke="var(--color-caution)"
              strokeWidth={4}
              strokeOpacity={0.35}
              strokeLinecap="round"
            />
          ))}

          {completed.slice(-14).map((window) => (
            <path
              key={window.startIndex}
              d={geometry.pathBetween(window.startM, window.endM)}
              fill="none"
              stroke="var(--color-accent)"
              strokeWidth={5}
              strokeOpacity={0.6}
              strokeLinecap="round"
            />
          ))}

          {current && (
            <path
              d={geometry.pathBetween(current.startM, current.endM)}
              fill="none"
              stroke="var(--color-caution)"
              strokeWidth={6.5}
              strokeLinecap="round"
            />
          )}

          {plannedPath && (
            <path
              d={plannedPath}
              fill="none"
              stroke="var(--color-ink-faint)"
              strokeWidth={3}
              strokeDasharray="3 3"
              strokeLinecap="round"
            />
          )}

          <g transform={`translate(${car.x.toFixed(2)} ${car.y.toFixed(2)})`}>
            <circle r={10} fill={cueColor} opacity={0.14} />
            {/* Heading arrow: shows which way the car is pointing, not just where it is. */}
            <g transform={`rotate(${headingDeg})`}>
              <path d="M0 -9 L4.5 -1 L0 -3 L-4.5 -1 Z" fill={cueColor} />
            </g>
            <motion.circle
              r={3.5}
              fill={cueColor}
              animate={{ opacity: frame.liftCue ? [0.55, 1, 0.55] : 1 }}
              transition={{ duration: frame.pulsePeriodS || 0.7, repeat: Infinity }}
            />
          </g>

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
            <div className="flex items-center justify-between text-[10px] uppercase tracking-[0.1em] text-ink-faint">
              <span>Lap progress</span>
              <span className="tabular text-ink">{Math.round(progressPct)}%</span>
            </div>
            <div className="mt-1 h-1 w-full bg-line">
              <div className="h-full bg-data" style={{ width: `${Math.min(100, progressPct)}%` }} />
            </div>
            <div className="mt-1.5 flex items-center justify-between text-[11px] text-ink-muted">
              <span>Next braking zone</span>
              <span className="tabular text-ink">{Math.round(frame.distToNextBrakeM)} m</span>
            </div>

            <div className="eyebrow mt-3">Braking zones</div>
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
            <Row label="Sector" value={String(frame.sector)} />
            <Row
              label="Corner radius"
              value={frame.cornerRadiusM > 0 ? `${Math.round(frame.cornerRadiusM)} m` : "straight"}
            />
            <Row
              label="Planned lift"
              value={`${Math.round(frame.liftDistanceM)} m`}
              tone={frame.liftCue ? "text-caution" : "text-ink"}
            />
            <Row
              label="Lift window"
              value={frame.liftCue ? `ACTIVE · ${Math.round(frame.remainingLiftM)} m` : frame.saveRequired ? "ARMED" : "—"}
              tone={frame.liftCue || frame.saveRequired ? "text-caution" : "text-ink-faint"}
            />
          </dl>

          <div className="mt-2 flex flex-wrap gap-x-3 gap-y-1 text-[9px] uppercase tracking-[0.06em] text-ink-faint">
            <span className="flex items-center gap-1">
              <span className="h-0.5 w-3 bg-caution/50" /> braking
            </span>
            <span className="flex items-center gap-1">
              <span className="h-0.5 w-3 bg-accent/60" /> completed
            </span>
            <span className="flex items-center gap-1">
              <span className="h-0.5 w-3 border-t border-dashed border-ink-faint" /> planned
            </span>
          </div>
        </div>
      </div>
    </Panel>
  );
}

function Row({ label, value, tone = "text-ink" }: { label: string; value: string; tone?: string }) {
  return (
    <div className="flex justify-between py-0.5">
      <dt className="text-ink-faint">{label}</dt>
      <dd className={`tabular ${tone}`}>{value}</dd>
    </div>
  );
}
