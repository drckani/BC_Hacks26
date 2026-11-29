/**
 * Checks the racing-line construction and the car's heading on a synthetic
 * circuit with one known corner, so the geometry can be judged exactly rather
 * than by eye.
 */
import { build } from "esbuild";
import { fileURLToPath } from "node:url";
import path from "node:path";

const here = path.dirname(fileURLToPath(import.meta.url));
const bundled = await build({
  entryPoints: [path.join(here, "../src/simulation/trackPath.ts")],
  bundle: true,
  format: "esm",
  write: false,
  target: "es2020",
});
const { TrackPath } = await import(
  `data:text/javascript,${encodeURIComponent(bundled.outputFiles[0].text)}`
);

let failures = 0;
const check = (label, ok, detail) => {
  if (!ok) failures += 1;
  console.log(`${ok ? "PASS" : "FAIL"}  ${label}${detail ? ` — ${detail}` : ""}`);
};

// Closed stadium circuit: a 120 m straight, a 180 degree hairpin of R = 30 m,
// a second straight, and a hairpin back to the start. Closed on purpose: an
// open polyline would make the wrap between last and first sample a fake join.
const RADIUS = 30;
const STRAIGHT = 120;
const ARC = Math.PI * RADIUS;
const points = [];
const push = (xM, zM) => points.push({ xM, zM, distanceM: points.length, yM: 0 });
for (let s = 0; s < STRAIGHT; s += 1) push(0, s);
for (let s = 0; s < ARC; s += 1) {
  const a = s / RADIUS;
  push(RADIUS - RADIUS * Math.cos(a), STRAIGHT + RADIUS * Math.sin(a));
}
for (let s = 0; s < STRAIGHT; s += 1) push(2 * RADIUS, STRAIGHT - s);
for (let s = 0; s < ARC; s += 1) {
  const a = s / RADIUS;
  push(RADIUS + RADIUS * Math.cos(a), -RADIUS * Math.sin(a));
}
const track = new TrackPath(points);
const n = track.count;

// First hairpin runs from STRAIGHT to STRAIGHT + ARC.
const apex = Math.round(STRAIGHT + ARC / 2);
const exitIndex = Math.round(STRAIGHT + ARC + STRAIGHT * 0.4);
const lateralAt = (i) => track.lateral[(Math.round(i) + n) % n];

check(
  "line runs outside before the corner",
  lateralAt(STRAIGHT - 20) < -0.8,
  `${lateralAt(STRAIGHT - 20).toFixed(2)} m`,
);
check(
  "line reaches the inside at the apex",
  lateralAt(apex) > 0.8,
  `${lateralAt(apex).toFixed(2)} m`,
);
check(
  "line returns outside after the exit",
  lateralAt(exitIndex) < -0.8,
  `${lateralAt(exitIndex).toFixed(2)} m`,
);
check(
  "line never leaves the asphalt",
  [...track.lateral].every((v) => Math.abs(v) <= 2.0001),
  `max |lateral| ${Math.max(...[...track.lateral].map(Math.abs)).toFixed(2)} m of 2.00 allowed`,
);
check(
  "lateral offset is continuous (no steps)",
  [...track.lateral].every((v, i) => Math.abs(v - track.lateral[(i + 1) % n]) < 0.35),
  `largest step ${Math.max(...[...track.lateral].map((v, i) => Math.abs(v - track.lateral[(i + 1) % n]))).toFixed(2)} m/m`,
);

// The car must face the way it travels: compare the reported tangent with the
// actual chord between two points on the line half a metre apart.
let worst = 0;
for (let d = 0; d < n; d += 1) {
  const here1 = track.lineAt(d);
  const ahead = track.lineAt(d + 0.5);
  const chordDx = ahead.x - here1.x;
  const chordDz = ahead.z - here1.z;
  const length = Math.hypot(chordDx, chordDz) || 1;
  const dot = (chordDx / length) * here1.tx + (chordDz / length) * here1.tz;
  worst = Math.max(worst, Math.acos(Math.min(1, Math.max(-1, dot))) * (180 / Math.PI));
}
check("heading matches the direction of travel (no crabbing)", worst < 6, `worst ${worst.toFixed(2)} deg`);

// Steering angle must be zero on the straights and grow through the corner.
const wheelAngle = (d) => Math.atan(1.6 * track.poseAt(d).curvature);
check(
  "steering is straight on the straight",
  Math.abs(wheelAngle(STRAIGHT * 0.5)) < 0.01,
  `${(wheelAngle(STRAIGHT * 0.5) * 180 / Math.PI).toFixed(2)} deg`,
);
check(
  "steering turns into the corner",
  Math.abs(wheelAngle(apex)) > 0.03 && Math.sign(wheelAngle(apex)) === Math.sign(track.poseAt(apex).curvature),
  `${(wheelAngle(apex) * 180 / Math.PI).toFixed(2)} deg at the apex`,
);
check(
  "curvature matches the drawn radius",
  Math.abs(Math.abs(track.poseAt(apex).curvature) - 1 / RADIUS) < 0.01,
  `${(1 / Math.abs(track.poseAt(apex).curvature)).toFixed(1)} m vs ${RADIUS} m built`,
);

console.log(failures === 0 ? "\nALL RACING-LINE CHECKS PASSED" : `\n${failures} CHECK(S) FAILED`);
process.exit(failures === 0 ? 0 : 1);
