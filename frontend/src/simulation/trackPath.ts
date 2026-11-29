import type { TrackPoint } from "@shared/contracts";

/**
 * Spatial track model for the 3D cockpit.
 *
 * The circuit is a closed 1 m polyline, which is dense enough to drive but not
 * smooth enough to render: raw vertex-to-vertex headings step by a degree or
 * two and the horizon visibly snaps through a corner. Everything below is
 * precomputed once per track:
 *
 *  1. positions are smoothed with a circular 5-tap kernel (twice), which removes
 *     the metre-scale jitter of the survey without moving the road;
 *  2. heading comes from a wide central difference of those positions, so the
 *     tangent is continuous rather than per-segment;
 *  3. curvature is the smoothed derivative of that heading, so the steering
 *     wheel and the racing line read the same geometry the road is drawn from;
 *  4. a racing line is derived from that curvature and applied as a lateral
 *     offset in metres. The offset leads the corner (outside), crosses to the
 *     inside at the apex and unwinds on exit - the classic out/in/out shape -
 *     without ever touching track.csv.
 */

export interface TrackPose {
  x: number;
  z: number;
  /** Asphalt elevation at this sample, metres. */
  y: number;
  /** World rotation that points the circuit tangent along -Z. */
  yaw: number;
  /** Signed curvature (1/m); positive is a left-hand bend. */
  curvature: number;
  /** Racing-line offset from the centreline (m); positive is left. */
  lateral: number;
}

const FALLBACK: TrackPose = { x: 0, z: 0, y: 0, yaw: Math.PI, curvature: 0, lateral: 0 };

/** Largest lateral move the car can make without leaving the asphalt. The road
 * is 6.4 m wide and the car 1.36 m, so 2.0 m still leaves half a metre either
 * side at the worst point of the line. */
const LATERAL_LIMIT_M = 2.0;
/** Curvature that starts and ends a corner in the line construction (1/m). */
const CORNER_ENTRY_CURVATURE = 0.0085;
/** How far before the turn-in the car sits on the outside of the road. */
const LINE_APEX_LEAD_M = 14;
/** How far past the exit it drifts back out. */
const LINE_EXIT_M = 26;

const TAU = Math.PI * 2;

function wrapIndex(index: number, count: number): number {
  return ((index % count) + count) % count;
}

/** Circular smoothing with a symmetric kernel. */
function smoothCircular(
  source: Float32Array,
  kernel: readonly number[],
  passes: number,
): Float32Array {
  const count = source.length;
  if (count < kernel.length * 2) return source.slice();
  const half = (kernel.length - 1) / 2;
  const total = kernel.reduce((sum, weight) => sum + weight, 0);
  let current = source;
  for (let pass = 0; pass < passes; pass += 1) {
    const next = new Float32Array(count);
    for (let index = 0; index < count; index += 1) {
      let sum = 0;
      for (let tap = 0; tap < kernel.length; tap += 1) {
        sum += current[wrapIndex(index + tap - half, count)] * kernel[tap];
      }
      next[index] = sum / total;
    }
    current = next;
  }
  return current;
}

/** Shortest signed difference between two angles. */
function angleDelta(from: number, to: number): number {
  let delta = (to - from) % TAU;
  if (delta > Math.PI) delta -= TAU;
  if (delta < -Math.PI) delta += TAU;
  return delta;
}


interface CornerAnchor {
  entry: number;
  apex: number;
  exit: number;
  sign: number;
}

/** Contiguous stretches of curvature, merged when the gap between them is short. */
function findCorners(curvature: Float32Array, count: number): CornerAnchor[] {
  const corners: CornerAnchor[] = [];
  let start = -1;
  let best = 0;
  let bestIndex = 0;
  let sign = 0;
  for (let index = 0; index < count; index += 1) {
    const value = curvature[index];
    if (Math.abs(value) > CORNER_ENTRY_CURVATURE) {
      if (start < 0) {
        start = index;
        best = 0;
        sign = Math.sign(value) || 1;
      }
      if (Math.abs(value) > Math.abs(best)) {
        best = value;
        bestIndex = index;
      }
    } else if (start >= 0) {
      // A short straight inside one corner should not split it in two.
      let probe = index;
      let resumed = false;
      for (let step = 0; step < 8 && probe < count; step += 1, probe += 1) {
        if (Math.abs(curvature[probe]) > CORNER_ENTRY_CURVATURE) {
          resumed = true;
          break;
        }
      }
      if (!resumed) {
        if (index - start >= 8) {
          corners.push({ entry: start, apex: bestIndex, exit: index, sign });
        }
        start = -1;
      }
    }
  }
  if (start >= 0 && count - start >= 8) {
    corners.push({ entry: start, apex: bestIndex, exit: count - 1, sign });
  }
  return corners;
}

/**
 * Outside -> turn-in -> apex -> track-out, as a lateral offset per sample.
 *
 * Each corner contributes three anchors: outside before the entry, inside at
 * the apex, outside again after the exit. Between anchors the offset follows a
 * smoothstep, so the car changes direction once and progressively; the whole
 * array is then smoothed to take out the corners of the anchor polyline.
 */
function buildRacingLine(
  curvature: Float32Array,
  count: number,
  limit: number,
): Float32Array {
  const corners = findCorners(curvature, count);
  const line = new Float32Array(count);
  if (corners.length === 0) return line;

  const anchors: { index: number; value: number }[] = [];
  for (const corner of corners) {
    const outside = -corner.sign * limit;
    const inside = corner.sign * limit;
    anchors.push({ index: wrapIndex(corner.entry - LINE_APEX_LEAD_M, count), value: outside });
    anchors.push({ index: wrapIndex(corner.apex, count), value: inside });
    anchors.push({ index: wrapIndex(corner.exit + LINE_EXIT_M, count), value: outside });
  }
  anchors.sort((a, b) => a.index - b.index);

  const smoothstep = (t: number) => t * t * (3 - 2 * t);
  for (let index = 0; index < count; index += 1) {
    // Find the pair of anchors that straddles this sample, wrapping the seam.
    let before = anchors[anchors.length - 1];
    let after = anchors[0];
    for (let step = 0; step < anchors.length; step += 1) {
      const anchor = anchors[step];
      if (anchor.index <= index) before = anchor;
      else {
        after = anchor;
        break;
      }
    }
    let span = after.index - before.index;
    if (span <= 0) span += count;
    let offset = index - before.index;
    if (offset < 0) offset += count;
    const t = span > 0 ? smoothstep(Math.min(1, offset / span)) : 0;
    line[index] = before.value + (after.value - before.value) * t;
  }

  const smoothed = smoothCircular(line, [1, 4, 6, 4, 1], 2);
  for (let index = 0; index < count; index += 1) {
    smoothed[index] = Math.max(-limit, Math.min(limit, smoothed[index]));
  }
  return smoothed;
}

export class TrackPath {
  readonly xs: Float32Array;
  readonly ys: Float32Array;
  readonly zs: Float32Array;
  /** Left-hand unit normal of the centreline at each sample. */
  readonly nx: Float32Array;
  readonly nz: Float32Array;
  /** Unwrapped heading (radians), used for smooth interpolation. */
  readonly heading: Float32Array;
  readonly curvature: Float32Array;
  readonly lateral: Float32Array;
  readonly count: number;

  constructor(points: TrackPoint[]) {
    this.count = points.length;
    const count = this.count;
    const rawX = new Float32Array(count);
    const rawZ = new Float32Array(count);
    const rawY = new Float32Array(count);
    points.forEach((point, index) => {
      rawX[index] = point.xM;
      rawZ[index] = point.zM;
      rawY[index] = point.yM ?? 0;
    });

    const kernel5 = [1, 4, 6, 4, 1];
    this.xs = smoothCircular(rawX, kernel5, 2);
    this.zs = smoothCircular(rawZ, kernel5, 2);
    // Elevation is real terrain from track.csv; smoothing it keeps the chassis
    // from stepping over the 1 m survey samples.
    this.ys = smoothCircular(rawY, kernel5, 2);

    const heading = new Float32Array(count);
    const nx = new Float32Array(count);
    const nz = new Float32Array(count);
    for (let index = 0; index < count; index += 1) {
      const ahead = wrapIndex(index + 2, count);
      const behind = wrapIndex(index - 2, count);
      const dx = this.xs[ahead] - this.xs[behind];
      const dz = this.zs[ahead] - this.zs[behind];
      const length = Math.hypot(dx, dz) || 1;
      const tx = dx / length;
      const tz = dz / length;
      heading[index] = Math.atan2(tx, tz);
      // Left of travel: up x tangent.
      nx[index] = tz;
      nz[index] = -tx;
    }

    // Unwrap so interpolation never crosses the ±pi seam.
    const unwrapped = new Float32Array(count);
    unwrapped[0] = heading[0];
    for (let index = 1; index < count; index += 1) {
      unwrapped[index] = unwrapped[index - 1] + angleDelta(heading[index - 1], heading[index]);
    }
    this.heading = unwrapped;

    // Curvature from heading change over a 6 m stencil, then smoothed: the raw
    // difference is dominated by the 0.1 m positional noise of the survey.
    const curvature = new Float32Array(count);
    for (let index = 0; index < count; index += 1) {
      const ahead = wrapIndex(index + 3, count);
      const behind = wrapIndex(index - 3, count);
      curvature[index] = (unwrapped[ahead] - unwrapped[behind]) / 6;
    }
    this.curvature = smoothCircular(curvature, kernel5, 1);
    this.nx = nx;
    this.nz = nz;

    // Racing line, built the way a driver walks a circuit: run wide on the
    // approach, cross to the inside at the apex, unwind back to the outside on
    // the exit. Corners are found from the smoothed curvature, and the line is
    // a piecewise-smoothstep through those anchor points rather than a scaled
    // copy of the curvature signal.
    this.lateral = buildRacingLine(this.curvature, count, LATERAL_LIMIT_M);
  }

  get available(): boolean {
    return this.count >= 8;
  }

  get length(): number {
    return this.count;
  }

  private sample(array: Float32Array, index: number): number {
    return array[index] ?? 0;
  }

  /** Pose on the racing line at a lap distance (metres). */
  poseAt(distanceM: number): TrackPose {
    if (!this.available) return FALLBACK;
    const wrapped = ((distanceM % this.count) + this.count) % this.count;
    const lower = Math.floor(wrapped);
    const upper = wrapIndex(lower + 1, this.count);
    const t = wrapped - lower;
    const x = this.sample(this.xs, lower) + (this.sample(this.xs, upper) - this.sample(this.xs, lower)) * t;
    const z = this.sample(this.zs, lower) + (this.sample(this.zs, upper) - this.sample(this.zs, lower)) * t;
    const y = this.sample(this.ys, lower) + (this.sample(this.ys, upper) - this.sample(this.ys, lower)) * t;
    let heading = this.sample(this.heading, lower);
    heading +=
      (this.sample(this.heading, upper) - this.sample(this.heading, lower)) * t;
    const curvature =
      this.sample(this.curvature, lower) +
      (this.sample(this.curvature, upper) - this.sample(this.curvature, lower)) * t;
    const lateral =
      this.sample(this.lateral, lower) +
      (this.sample(this.lateral, upper) - this.sample(this.lateral, lower)) * t;
    // World rotation that maps the car's forward (-Z) onto the tangent.
    const yaw = Math.PI - heading;
    return { x, z, y, yaw, curvature, lateral };
  }

  /**
   * A point on the racing line and the direction of travel there.
   *
   * The tangent is taken from the line itself, not from the centreline, so the
   * car yaw and the world offset agree: without it the car visibly crabs
   * sideways whenever the line moves across the road.
   */
  lineAt(distanceM: number): { x: number; z: number; tx: number; tz: number } {
    if (!this.available) return { x: 0, z: 0, tx: 0, tz: -1 };
    const point = this.pointAt(distanceM);
    const ahead = this.pointAt(distanceM + 2.5);
    const behind = this.pointAt(distanceM - 2.5);
    const dx = ahead.x - behind.x;
    const dz = ahead.z - behind.z;
    const length = Math.hypot(dx, dz) || 1;
    return { x: point.x, z: point.z, tx: dx / length, tz: dz / length };
  }

  private pointAt(distanceM: number): { x: number; z: number } {
    const wrapped = ((distanceM % this.count) + this.count) % this.count;
    const lower = Math.floor(wrapped);
    const upper = wrapIndex(lower + 1, this.count);
    const t = wrapped - lower;
    const lateral = this.sample(this.lateral, lower) + (this.sample(this.lateral, upper) - this.sample(this.lateral, lower)) * t;
    const nx = this.sample(this.nx, lower) + (this.sample(this.nx, upper) - this.sample(this.nx, lower)) * t;
    const nz = this.sample(this.nz, lower) + (this.sample(this.nz, upper) - this.sample(this.nz, lower)) * t;
    const x = this.sample(this.xs, lower) + (this.sample(this.xs, upper) - this.sample(this.xs, lower)) * t;
    const z = this.sample(this.zs, lower) + (this.sample(this.zs, upper) - this.sample(this.zs, lower)) * t;
    return { x: x + nx * lateral, z: z + nz * lateral };
  }

  /** Lateral offset of the racing line, in metres (positive = left). */
  lateralAt(distanceM: number): number {
    if (!this.available) return 0;
    const wrapped = ((distanceM % this.count) + this.count) % this.count;
    const lower = Math.floor(wrapped);
    const upper = wrapIndex(lower + 1, this.count);
    return this.sample(this.lateral, lower) +
      (this.sample(this.lateral, upper) - this.sample(this.lateral, lower)) * (wrapped - lower);
  }

  /** Heading error of the racing line relative to the centreline, radians. */
  racingYawOffset(distanceM: number): number {
    const ahead = this.lateralAt(distanceM + 2);
    const behind = this.lateralAt(distanceM - 2);
    return Math.atan2(ahead - behind, 4);
  }
}
