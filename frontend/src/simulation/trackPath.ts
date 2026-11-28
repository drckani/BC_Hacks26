import type { TrackPoint } from "@shared/contracts";

/**
 * Spatial track lookup for the 3D simulation.
 *
 * The circuit is a closed 1 m-resolution polyline. Sampling by lap distance and
 * interpolating between vertices gives the camera a continuous path at 60 FPS
 * even though telemetry arrives at 10 Hz.
 */
export interface TrackPose {
  x: number;
  z: number;
  /** Yaw (radians) that rotates the world so this tangent points at -Z. */
  yaw: number;
  /** Curvature at the sample point (1/m). */
  curvature: number;
}

const FALLBACK: TrackPose = { x: 0, z: 0, yaw: Math.PI, curvature: 0 };

export class TrackPath {
  private readonly points: TrackPoint[];
  private readonly length: number;
  private readonly curvatures: number[];

  constructor(points: TrackPoint[]) {
    this.points = points;
    this.length = points.length;

    // Discrete curvature from the heading change over a 6 m stencil. This is
    // the same geometric quantity the strategy planner reasons about, derived
    // here only for visuals.
    this.curvatures = points.map((_, index) => {
      if (points.length < 8) return 0;
      const back = points[(index - 3 + points.length) % points.length];
      const ahead = points[(index + 3) % points.length];
      const previous = points[(index - 1 + points.length) % points.length];
      const headingIn = Math.atan2(points[index].xM - previous.xM, points[index].zM - previous.zM);
      const headingOut = Math.atan2(ahead.xM - back.xM, ahead.zM - back.zM);
      let delta = headingOut - headingIn;
      while (delta > Math.PI) delta -= Math.PI * 2;
      while (delta < -Math.PI) delta += Math.PI * 2;
      return delta / 6;
    });
  }

  get available(): boolean {
    return this.length >= 4;
  }

  get vertices(): TrackPoint[] {
    return this.points;
  }

  poseAt(distanceM: number): TrackPose {
    if (this.length < 4) return FALLBACK;
    const wrapped = ((distanceM % this.length) + this.length) % this.length;
    const lower = Math.floor(wrapped);
    const upper = (lower + 1) % this.length;
    const t = wrapped - lower;
    const a = this.points[lower];
    const b = this.points[upper];
    const x = a.xM + (b.xM - a.xM) * t;
    const z = a.zM + (b.zM - a.zM) * t;
    const dx = b.xM - a.xM;
    const dz = b.zM - a.zM;
    const yaw = Math.PI - Math.atan2(dx, dz);
    return {
      x,
      z,
      yaw,
      curvature: this.curvatures[lower] ?? 0,
    };
  }
}
