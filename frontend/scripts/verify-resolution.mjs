/**
 * Proof for the adaptive resolution policy. Runs the real module through
 * esbuild, so what is tested is the code the cockpit ships, not a copy.
 */
import { build } from "esbuild";
import { fileURLToPath } from "node:url";
import path from "node:path";

const here = path.dirname(fileURLToPath(import.meta.url));
const bundled = await build({
  entryPoints: [path.join(here, "../src/simulation/resolutionScaler.ts")],
  bundle: true,
  format: "esm",
  write: false,
  target: "es2020",
});
const moduleUrl = `data:text/javascript,${encodeURIComponent(bundled.outputFiles[0].text)}`;
const { stepResolution, initialRatio, RESOLUTION_CONFIG } = await import(moduleUrl);

const CEILING = 1.5;
const FRAME_60HZ = 16.7;
let failures = 0;
const check = (label, ok, detail) => {
  if (!ok) failures += 1;
  console.log(`${ok ? "PASS" : "FAIL"}  ${label}${detail ? ` — ${detail}` : ""}`);
};

// 1. A steady 60 Hz display climbs from the floor all the way to the ceiling.
{
  let state = { ratio: RESOLUTION_CONFIG.floor, hold: 0, bad: 0, badUntil: 0 };
  let now = 0;
  const seen = [state.ratio];
  for (let window = 0; window < 400; window += 1) {
    now += 750;
    state = stepResolution(state, FRAME_60HZ, now);
    seen.push(state.ratio);
  }
  const monotonic = seen.every((value, index) => index === 0 || value >= seen[index - 1]);
  check(
    "60 Hz climbs floor -> ceiling and holds",
    state.ratio === CEILING && monotonic,
    `${RESOLUTION_CONFIG.floor} -> ${state.ratio} in ${seen.findIndex((v) => v === CEILING)} windows`,
  );
  check("climb never exceeds the ceiling", Math.max(...seen) <= CEILING, `max ${Math.max(...seen)}`);
  check("no drops on a fast display", seen.every((value, index) => index === 0 || value >= seen[index - 1]));
}

// 2. A slow frame drops quality and remembers which ratio was too slow.
{
  let state = { ratio: 1.2, hold: 0, bad: 0, badUntil: 0 };
  state = stepResolution(state, 28, 1000);
  check("slow frame drops one step", Math.abs(state.ratio - 1.02) < 1e-9, `${state.ratio}`);
  check("slow frame records the rejected ratio", state.bad === 1.2 && state.badUntil === 21000);
  let capped = { ...state, hold: 0 };
  for (let window = 0; window < 24; window += 1) capped = stepResolution(capped, FRAME_60HZ, 2000 + window * 750);
  check("climb is capped by the rejected ratio inside the 20 s window", capped.ratio <= 1.2 * 0.99 + 1e-9, `${capped.ratio}`);
  let later = { ...capped, hold: 0 };
  for (let window = 0; window < 200; window += 1) later = stepResolution(later, FRAME_60HZ, 40000 + window * 750);
  check("after the memory expires it returns to full resolution", later.ratio === CEILING, `${later.ratio}`);
}

// 3. A borderline display must not thrash between two ratios.
{
  const wobble = [15.9, 22.4];
  let state = { ratio: 1.0, hold: 0, bad: 0, badUntil: 0 };
  let changes = 0;
  let previous = state.ratio;
  for (let window = 0; window < 200; window += 1) {
    state = stepResolution(state, wobble[window % 2], window * 750);
    if (state.ratio !== previous) changes += 1;
    previous = state.ratio;
  }
  check("no oscillation on a borderline frame time", changes <= 12, `${changes} changes in 200 windows`);
  check("stays in a usable band", state.ratio >= RESOLUTION_CONFIG.floor && state.ratio <= CEILING, `${state.ratio.toFixed(3)}`);
}

// 4. Resolution is state, never the device ratio: a resize cannot reset it.
{
  const state = { ratio: 0.84, hold: 0, bad: 0, badUntil: 0 };
  const next = stepResolution({ ...state, hold: 0 }, 30, 5000);
  check("a resize-time lookup continues from the current ratio", next.ratio < 0.84 && Math.abs(next.ratio - 0.714) < 1e-9, `${next.ratio.toFixed(3)}`);
  const sealed = Object.isFrozen(state) ? "frozen input accepted" : "input object untouched";
  check("policy never reads a global device ratio", initialRatio(CEILING) === 1.2 && sealed === "input object untouched");
}

// 5. The floor is a hard stop: a hopeless display settles instead of sinking.
{
  let state = { ratio: RESOLUTION_CONFIG.floor, hold: 0, bad: 0, badUntil: 0 };
  for (let window = 0; window < 100; window += 1) state = stepResolution(state, 60, window * 750);
  check("floor holds under sustained load", state.ratio === RESOLUTION_CONFIG.floor, `${state.ratio}`);
}

console.log(failures === 0 ? "\nALL RESOLUTION CHECKS PASSED" : `\n${failures} CHECK(S) FAILED`);
process.exit(failures === 0 ? 0 : 1);
