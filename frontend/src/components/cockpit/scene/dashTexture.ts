import * as THREE from "three";
import type { ReplayFrame } from "@shared/contracts";

/**
 * Digital dash drawn into a canvas texture.
 *
 * The driver gets four things and nothing else: speed, strategy intent, the
 * distance to the next braking zone and a small pack bar. One texture update
 * per telemetry frame is far cheaper than laying out DOM or troika text sixty
 * times a second.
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
const HEIGHT = 216;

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
    context.strokeStyle = COLORS.screenEdge;
    context.lineWidth = 5;
    context.strokeRect(2.5, 2.5, WIDTH - 5, HEIGHT - 5);

    // Speed: the only number large enough to read at a glance.
    context.textAlign = "left";
    context.textBaseline = "alphabetic";
    context.fillStyle = COLORS.ink;
    context.font = "700 96px ui-monospace, 'SFMono-Regular', Menlo, monospace";
    context.fillText(String(Math.max(0, Math.round(state.speedKmh))).padStart(3, " "), 16, 108);

    context.fillStyle = COLORS.muted;
    context.font = "600 17px ui-monospace, 'SFMono-Regular', Menlo, monospace";
    context.fillText("KM/H", 20, 132);

    // Strategy word.
    context.textAlign = "right";
    context.fillStyle = modeColor;
    context.font = "700 30px ui-monospace, 'SFMono-Regular', Menlo, monospace";
    context.fillText(modeLabel, WIDTH - 20, 52);

    // Braking distance.
    context.fillStyle = state.braking ? COLORS.critical : COLORS.ink;
    context.font = "600 26px ui-monospace, 'SFMono-Regular', Menlo, monospace";
    context.fillText(state.braking ? "BRAKE" : `${Math.round(state.distToBrakeM)} m`, WIDTH - 20, 96);
    context.fillStyle = COLORS.dim;
    context.font = "500 12px ui-monospace, 'SFMono-Regular', Menlo, monospace";
    context.fillText("TO BRAKING", WIDTH - 20, 113);

    // Pack bar.
    const barX = 216;
    const barY = 150;
    const barW = WIDTH - barX - 20;
    context.fillStyle = "#10171c";
    context.fillRect(barX, barY, barW, 9);
    const fill = Math.max(0, Math.min(1, state.socPct / 100));
    context.fillStyle = state.socPct <= 10 ? COLORS.caution : COLORS.accent;
    context.fillRect(barX, barY, barW * fill, 9);
    context.fillStyle = COLORS.dim;
    context.font = "500 12px ui-monospace, 'SFMono-Regular', Menlo, monospace";
    context.textAlign = "left";
    context.fillText(`PACK ${Math.round(state.socPct)}%`, 20, 158);

    context.textAlign = "right";
    context.fillStyle = COLORS.dim;
    context.font = "500 13px ui-monospace, 'SFMono-Regular', Menlo, monospace";
    context.fillText(state.lapLabel, WIDTH - 20, 190);

    texture.needsUpdate = true;
  };

  return { canvas, texture, draw };
}
