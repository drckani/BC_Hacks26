import * as THREE from "three";

/**
 * Textures for the steering wheel: the driver display, the shift-light strip
 * above it, and the two numbered rotaries below it.
 *
 * The display keeps the reference wheel's layout - a three-cell top row, a
 * three-cell bottom row and a maker's caption - but every cell carries a value
 * the driver can act on: lap, speed, gear, strategy mode, distance to the lift
 * point and distance to the braking zone. SoC, voltage, power, energy and the
 * projected finish stay on the engineer's dashboard.
 */
export type DriverMode = "PUSH" | "SAVE" | "LIFT" | "RECOVER";

export interface DashState {
  speedKmh: number;
  lapLabel: string;
  gear: string;
  mode: DriverMode;
  distToLiftM: number;
  distToBrakeM: number;
  batteryWarning: boolean;
  /** True while the lift point is live, so the cell can read LIFT. */
  lifting: boolean;
}

const COLORS = {
  ink: "#eef4f7",
  muted: "#8fa0ab",
  dim: "#5a6771",
  accent: "#3ce08d",
  caution: "#ffb524",
  lift: "#b26bff",
  critical: "#ff4d50",
  screen: "#04070a",
  cell: "#0b1116",
  cellEdge: "#1d2830",
  caption: "#6d7b86",
};

const WIDTH = 400;
const HEIGHT = 250;
const CAPTION_H = 34;

const MODE_COLORS: Record<DriverMode, string> = {
  PUSH: COLORS.accent,
  SAVE: COLORS.caution,
  LIFT: COLORS.lift,
  RECOVER: COLORS.critical,
};

export function createDash() {
  const canvas = document.createElement("canvas");
  canvas.width = WIDTH;
  canvas.height = HEIGHT;
  const context = canvas.getContext("2d");
  if (!context) throw new Error("2D canvas unavailable");

  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.anisotropy = 4;
  texture.minFilter = THREE.LinearFilter;
  texture.magFilter = THREE.LinearFilter;

  let lastKey = "";

  const cell = (x: number, y: number, w: number, h: number) => {
    context.fillStyle = COLORS.cell;
    context.fillRect(x, y, w, h);
    context.strokeStyle = COLORS.cellEdge;
    context.lineWidth = 2;
    context.strokeRect(x + 1, y + 1, w - 2, h - 2);
  };

  const draw = (state: DashState) => {
    const liftText = state.lifting
      ? "LIFT"
      : state.distToLiftM > 0
        ? `${Math.round(state.distToLiftM)}`
        : "--";
    const key = [
      Math.round(state.speedKmh),
      state.lapLabel,
      state.gear,
      state.mode,
      liftText,
      Math.round(state.distToBrakeM),
      state.batteryWarning ? 1 : 0,
    ].join("|");
    if (key === lastKey) return;
    lastKey = key;

    context.fillStyle = COLORS.screen;
    context.fillRect(0, 0, WIDTH, HEIGHT);

    const top = 8;
    const rowH = 96;
    const gap = 6;
    const margin = 10;
    const colW = (WIDTH - margin * 2 - gap * 2) / 3;

    // ---- top row: lap | gear | speed -----------------------------------
    cell(margin, top, colW, rowH);
    cell(margin + colW + gap, top, colW, rowH);
    cell(margin + (colW + gap) * 2, top, colW, rowH);

    const label = (text: string, x: number, y: number, align: CanvasTextAlign = "center") => {
      context.textAlign = align;
      context.textBaseline = "middle";
      context.fillStyle = COLORS.muted;
      context.font = "600 15px ui-monospace, Menlo, monospace";
      context.fillText(text, x, y);
    };
    const value = (
      text: string,
      x: number,
      y: number,
      size: number,
      color = COLORS.ink,
      align: CanvasTextAlign = "center",
    ) => {
      context.textAlign = align;
      context.textBaseline = "middle";
      context.fillStyle = color;
      context.font = `700 ${size}px ui-monospace, Menlo, monospace`;
      context.fillText(text, x, y);
    };

    const lapX = margin + colW / 2;
    const gearX = margin + colW + gap + colW / 2;
    const spdX = margin + (colW + gap) * 2 + colW / 2;

    label("LAP", lapX, top + 22);
    value(state.lapLabel.replace(/^L\s*/i, ""), lapX, top + 62, 40);

    // Left blank on purpose: no gear indicator worth showing, so the cell stays
    // empty instead of displaying an invented one.
    if (state.gear) {
      label("GEAR", gearX, top + 22);
      value(state.gear, gearX, top + 58, 62);
    }

    label("SPD", spdX, top + 22);
    value(String(Math.max(0, Math.round(state.speedKmh))), spdX, top + 58, 52);
    label("KM/H", spdX, top + 82, "center");

    // ---- bottom row: mode | lift | brake -------------------------------
    const row2 = top + rowH + gap;
    const row2H = 64;
    cell(margin, row2, colW, row2H);
    cell(margin + colW + gap, row2, colW, row2H);
    cell(margin + (colW + gap) * 2, row2, colW, row2H);

    label("MODE", lapX, row2 + 16);
    value(state.mode, lapX, row2 + 44, 26, MODE_COLORS[state.mode]);

    label("TO LIFT", gearX, row2 + 16);
    value(
      liftText === "--" ? "--" : `${liftText}m`,
      gearX,
      row2 + 44,
      liftText === "LIFT" ? 28 : 26,
      state.lifting ? COLORS.lift : COLORS.ink,
    );

    label("TO BRAKE", spdX, row2 + 16);
    value(
      `${Math.round(state.distToBrakeM)}m`,
      spdX,
      row2 + 44,
      26,
      state.distToBrakeM < 45 ? COLORS.critical : COLORS.ink,
    );

    // ---- caption ------------------------------------------------------
    context.textAlign = "center";
    context.textBaseline = "middle";
    context.fillStyle = COLORS.caption;
    context.font = "600 16px Helvetica, Arial, sans-serif";
    context.fillText("FORMULA SAE", WIDTH / 2, HEIGHT - CAPTION_H / 2);

    // Battery warning: only when the pack needs protecting.
    if (state.batteryWarning) {
      const x = WIDTH - 42;
      const y = 2;
      context.strokeStyle = COLORS.critical;
      context.lineWidth = 3;
      context.strokeRect(x, y, 26, 22);
      context.fillStyle = COLORS.critical;
      context.fillRect(x + 26, y + 7, 5, 8);
      context.font = "700 19px ui-monospace, Menlo, monospace";
      context.textAlign = "center";
      context.fillStyle = COLORS.critical;
      context.fillText("!", x + 13, y + 12);
    }

    texture.needsUpdate = true;
  };

  return { canvas, texture, draw };
}

/**
 * Shift-light strip: eight lamps, green through amber to red, lit up to the
 * fraction of top speed the car is doing. One texture, redrawn only when the
 * lit count changes.
 */
export function createStrip() {
  const canvas = document.createElement("canvas");
  canvas.width = 128;
  canvas.height = 22;
  const context = canvas.getContext("2d");
  if (!context) throw new Error("2D canvas unavailable");
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.minFilter = THREE.LinearFilter;
  texture.magFilter = THREE.LinearFilter;
  const LAMPS = 8;
  let last = -1;

  const draw = (lit: number) => {
    if (lit === last) return;
    last = lit;
    context.clearRect(0, 0, 128, 22);
    for (let index = 0; index < LAMPS; index += 1) {
      const on = index < lit;
      const color =
        index < 4 ? "#2ee06a" : index < 6 ? "#e8d23c" : index < 7 ? "#f0a13a" : "#f24a3f";
      context.beginPath();
      context.arc(10 + index * 15.4, 11, 5, 0, Math.PI * 2);
      context.fillStyle = on ? color : "#11181d";
      context.fill();
      if (on) {
        context.shadowColor = color;
        context.shadowBlur = 8;
        context.fill();
        context.shadowBlur = 0;
      }
    }
    texture.needsUpdate = true;
  };

  draw(0);
  return { texture, draw };
}

/**
 * One numbered rotary, as on the reference wheel: a printed scale with end
 * stops, a coloured arc and the knob's label underneath.
 */
export function createDial(max: number, color: string, label: string) {
  const canvas = document.createElement("canvas");
  canvas.width = 128;
  canvas.height = 128;
  const context = canvas.getContext("2d");
  if (!context) throw new Error("2D canvas unavailable");
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.minFilter = THREE.LinearFilter;
  texture.magFilter = THREE.LinearFilter;

  // Static scale, drawn once.
  context.clearRect(0, 0, 128, 128);
  context.strokeStyle = "#8c99a3";
  context.lineWidth = 2;
  context.beginPath();
  context.arc(64, 56, 40, Math.PI * 0.95, Math.PI * 2.05);
  context.stroke();
  context.fillStyle = "#c9d3da";
  context.font = "600 15px ui-monospace, Menlo, monospace";
  context.textAlign = "center";
  context.textBaseline = "middle";
  const start = 0.95 * Math.PI;
  for (let index = 0; index <= max; index += 1) {
    const angle = start + (index / max) * Math.PI * 1.1;
    const x = 64 + Math.cos(angle) * 31;
    const y = 56 + Math.sin(angle) * 31;
    context.fillText(String(index), x, y);
  }
  context.fillStyle = color;
  context.font = "700 17px Helvetica, Arial, sans-serif";
  context.fillText(label, 64, 112);
  texture.needsUpdate = true;

  return { texture };
}
