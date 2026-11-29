import type { TrackPoint } from "@shared/contracts";

/**
 * Spatial track lookup for the 3D simulation.
 *
 * The circuit is a closed 1 m-resolution polyline. Sampling by lap distance and
 * interpolating between vertices gives the camera a continuous path at 60 FPS
 * even though telemetry arrives at 10 Hz.
 *
 * Heading and curvature are both built from one smoothed per-metre turn rate.
 * Smoothing the *turn rate* rather than the heading angle is what makes a closed
 * circuit work: a heading angle is only defined modulo a full turn, so averaging
 * it around the seam either smears a 2*pi cliff into a phantom hairpin or, if
 * that is corrected by ramping the whole lap, twists the world by a full turn
 * between the start line and the far side of the circuit.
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
const TAU = Math.PI * 2;

/** Shortest signed difference between two angles, in (-pi, pi]. */
function wrapAngle(angle: number): number {
  let value = angle;
  while (value > Math.PI) value -= TAU;
  while (value < -Math.PI) value += TAU;
  return value;
}

/** Circular smoothing, used to take the survey noise out of the turn rate. */
function smoothLoop(values: number[], kernel: number[], passes: number): number[] {
  const n = values.length;
  const half = Math.floor(kernel.length / 2);
  const total = kernel.reduce((sum, weight) => sum + weight, 0);
  let current = values.slice();
  for (let pass = 0; pass < passes; pass += 1) {
    const next = new Array<number>(n);
    for (let index = 0; index < n; index += 1) {
      let sum = 0;
      for (let k = -half; k <= half; k += 1) {
        sum += current[(index + k + n) % n] * kernel[k + half];
      }
      next[index] = sum / total;
    }
    current = next;
  }
  return current;
}

export class TrackPath {
  private readonly points: TrackPoint[];
  private readonly length: number;
  /** Signed curvature (1/m), from the smoothed turn rate. */
  private readonly curvatures: number[];
  /** Continuous tangent angle atan2(dx, dz) at each vertex. */
  private readonly headings: number[];

  constructor(points: TrackPoint[]) {
    this.points = points;
    this.length = points.length;
    const n = points.length;
    if (n < 4) {
      this.curvatures = [];
      this.headings = [];
      return;
    }

    // Tangent from a 4 m stencil. Each value is only defined modulo 2*pi; the
    // increments below are not, which is the whole point.
    const raw = points.map((_, index) => {
      const behind = points[(index - 2 + n) % n];
      const ahead = points[(index + 2) % n];
      return Math.atan2(ahead.xM - behind.xM, ahead.zM - behind.zM);
    });

    // Turn per metre, wrapped so the start/finish crossing is an ordinary small
    // step rather than a full turn. The values sum to +-2*pi around the lap.
    const steps = new Array<number>(n);
    steps[0] = wrapAngle(raw[0] - raw[n - 1]);
    for (let index = 1; index < n; index += 1) {
      steps[index] = wrapAngle(raw[index] - raw[index - 1]);
    }

    // The per-metre survey tangent is noisy enough that using it raw rotates the
    // world around the camera every metre, which is what made the car look like
    // it was sliding sideways through a corner.
    const turnRate = smoothLoop(steps, [1, 4, 6, 4, 1], 1);

    // Integrate back into a heading. It legitimately ends a full turn away from
    // where it started, which no consumer minds: it is only ever used through
    // sin/cos, and the damped world yaw unwraps the difference.
    const headings = new Array<number>(n);
    headings[0] = raw[0];
    for (let index = 1; index < n; index += 1) {
      headings[index] = headings[index - 1] + turnRate[index];
    }
    this.headings = headings;

    // Curvature is the mean turn rate over the 6 m the difference stencil spans,
    // centred on the sample so the wheel leads a corner by the same amount the
    // road does.
    const curvature = new Array<number>(n);
    for (let index = 0; index < n; index += 1) {
      let sum = 0;
      for (let k = -2; k < 4; k += 1) sum += turnRate[(index + k + n) % n];
      curvature[index] = sum / 6;
    }
    this.curvatures = smoothLoop(curvature, [1, 4, 6, 4, 1], 1);
  }

  get available(): boolean {
    return this.length >= 4;
  }

  get vertices(): TrackPoint[] {
    return this.points;
  }

  /** Smoothed yaw at a lap distance, in the same convention as `poseAt`. */
  yawAt(distanceM: number): number {
    if (this.length < 4) return FALLBACK.yaw;
    const { lower, upper, t } = this.indexAt(distanceM);
    const heading = this.headings[lower] + (this.headings[upper] - this.headings[lower]) * t;
    return Math.PI - heading;
  }

  /** Smoothed signed curvature at a lap distance (1/m). */
  curvatureAt(distanceM: number): number {
    if (this.length < 4) return 0;
    const { lower, upper, t } = this.indexAt(distanceM);
    const a = this.curvatures[lower] ?? 0;
    const b = this.curvatures[upper] ?? 0;
    return a + (b - a) * t;
  }

  poseAt(distanceM: number): TrackPose {
    if (this.length < 4) return FALLBACK;
    const { lower, upper, t } = this.indexAt(distanceM);
    const a = this.points[lower];
    const b = this.points[upper];
    return {
      x: a.xM + (b.xM - a.xM) * t,
      z: a.zM + (b.zM - a.zM) * t,
      yaw: this.yawAt(distanceM),
      curvature: this.curvatureAt(distanceM),
    };
  }

  private indexAt(distanceM: number): { lower: number; upper: number; t: number } {
    const wrapped = ((distanceM % this.length) + this.length) % this.length;
    const lower = Math.floor(wrapped);
    return { lower, upper: (lower + 1) % this.length, t: wrapped - lower };
  }
}
