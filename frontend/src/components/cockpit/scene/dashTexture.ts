import * as THREE from "three";
import type { ReplayFrame } from "@shared/contracts";

/**
 * Digital dash rendered into a canvas texture.
 *
 * The driver gets four things and nothing else: speed, strategy intent, the
 * distance to the next braking zone and a small pack bar. Canvas is used
 * because a 0.25 m screen only needs one texture update per telemetry frame,
 * which is far cheaper than re-laying out DOM or troika text sixty times a
 * second.
 */
export interface DashState {
  speedKmh: number;
  mode: ReplayFrame["mode"];
  distToBrakeM: number;
  braking: boolean;
  socPct: number;
  lapLabel: string;
  cue: ReplayFrame["driverCue"];
}

const COLORS = {
  ink: "#e9eff3",
  muted: "#8d9aa4",
  dim: "#5d6a73",
  accent: "#35e08a",
  caution: "#f5b24a",
  critical: "#ff5a5f",
  screen: "#04070a",
  screenEdge: "#131a20",
};

const WIDTH = 512;
const HEIGHT = 300;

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

  const draw = (state: DashState) => {
    const modeColor =
      state.mode === "ENERGY_CRITICAL"
        ? COLORS.critical
        : state.mode === "LIFT_COAST"
          ? COLORS.caution
          : COLORS.accent;
    const modeLabel =
      state.mode === "ENERGY_CRITICAL" ? "CRITICAL" : state.mode === "LIFT_COAST" ? "LIFT" : "PUSH";

    context.fillStyle = COLORS.screen;
    context.fillRect(0, 0, WIDTH, HEIGHT);

    // Screen bezel glow.
    context.strokeStyle = COLORS.screenEdge;
    context.lineWidth = 6;
    context.strokeRect(3, 3, WIDTH - 6, HEIGHT - 6);

    // Speed: the only number large enough to read at a glance.
    context.textAlign = "left";
    context.textBaseline = "alphabetic";
    context.fillStyle = COLORS.ink;
    context.font = "700 132px ui-monospace, 'SFMono-Regular', Menlo, monospace";
    const speed = String(Math.max(0, Math.round(state.speedKmh))).padStart(3, " ");
    context.fillText(speed, 22, 168);

    context.fillStyle = COLORS.muted;
    context.font = "600 22px ui-monospace, 'SFMono-Regular', Menlo, monospace";
    context.fillText("KM/H", 26, 198);

    // Strategy word.
    context.textAlign = "right";
    context.fillStyle = modeColor;
    context.font = "700 34px ui-monospace, 'SFMono-Regular', Menlo, monospace";
    context.fillText(modeLabel, WIDTH - 24, 62);

    // Braking distance (or the word BRAKING inside a zone).
    context.fillStyle = state.braking ? COLORS.critical : COLORS.ink;
    context.font = "600 28px ui-monospace, 'SFMono-Regular', Menlo, monospace";
    context.fillText(
      state.braking ? "BRAKE" : `${Math.round(state.distToBrakeM)} m`,
      WIDTH - 24,
      118,
    );
    context.fillStyle = COLORS.dim;
    context.font = "500 15px ui-monospace, 'SFMono-Regular', Menlo, monospace";
    context.fillText("TO BRAKING", WIDTH - 24, 140);

    // Pack bar.
    const barX = 250;
    const barY = 214;
    const barW = WIDTH - barX - 24;
    context.fillStyle = "#10171c";
    context.fillRect(barX, barY, barW, 14);
    const fill = Math.max(0, Math.min(1, state.socPct / 100));
    context.fillStyle = state.socPct <= 10 ? COLORS.caution : COLORS.accent;
    context.fillRect(barX, barY, barW * fill, 14);
    context.fillStyle = COLORS.dim;
    context.font = "500 14px ui-monospace, 'SFMono-Regular', Menlo, monospace";
    context.textAlign = "left";
    context.fillText(`PACK ${Math.round(state.socPct)}%`, 26, 226);

    // Lap, bottom right.
    context.textAlign = "right";
    context.fillStyle = COLORS.dim;
    context.font = "500 15px ui-monospace, 'SFMono-Regular', Menlo, monospace";
    context.fillText(state.lapLabel, WIDTH - 24, 252);

    texture.needsUpdate = true;
  };

  return { canvas, texture, draw };
}
