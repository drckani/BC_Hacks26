import * as THREE from "three";
import type { ReplayFrame } from "@shared/contracts";

/**
 * The driver's display, drawn into the steering-wheel screen.
 *
 * Seven items, because a driver at 90 km/h cannot read more:
 * speed, lap, state of charge, battery bar, strategy, distance to lift and
 * distance to brake. The cue light lives on the rim, not here, so nothing on
 * this screen flashes.
 */
export interface DashState {
  speedKmh: number;
  lapLabel: string;
  socPct: number;
  mode: ReplayFrame["mode"];
  liftDistanceM: number;
  distToBrakeM: number;
}

const COLORS = {
  ink: "#eaf1f5",
  muted: "#8b98a2",
  dim: "#5a666f",
  accent: "#35e08a",
  caution: "#f5b24a",
  critical: "#ff5a5f",
  screen: "#04070a",
  edge: "#151d23",
  track: "#101a20",
};

const WIDTH = 320;
const HEIGHT = 200;

export function createDash() {
  const canvas = document.createElement("canvas");
  canvas.width = WIDTH;
  canvas.height = HEIGHT;
  const context = canvas.getContext("2d");
  if (!context) throw new Error("2D canvas unavailable");

  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.anisotropy = 8;
  texture.minFilter = THREE.LinearFilter;
  texture.magFilter = THREE.LinearFilter;

  const draw = (state: DashState) => {
    const modeColor =
      state.mode === "ENERGY_CRITICAL"
        ? COLORS.critical
        : state.mode === "LIFT_COAST"
          ? COLORS.caution
          : COLORS.accent;

    context.fillStyle = COLORS.screen;
    context.fillRect(0, 0, WIDTH, HEIGHT);
    context.strokeStyle = COLORS.edge;
    context.lineWidth = 4;
    context.strokeRect(2, 2, WIDTH - 4, HEIGHT - 4);

    context.textBaseline = "alphabetic";

    // Speed: the one number big enough to read mid-corner.
    context.textAlign = "left";
    context.fillStyle = COLORS.muted;
    context.font = "600 13px ui-monospace, Menlo, monospace";
    context.fillText("SPEED", 14, 22);
    context.fillStyle = COLORS.ink;
    context.font = "700 66px ui-monospace, Menlo, monospace";
    context.fillText(String(Math.max(0, Math.round(state.speedKmh))), 12, 84);
    context.fillStyle = COLORS.dim;
    context.font = "600 12px ui-monospace, Menlo, monospace";
    context.fillText("KM/H", 15, 100);

    // Lap.
    context.textAlign = "right";
    context.fillStyle = COLORS.muted;
    context.font = "600 13px ui-monospace, Menlo, monospace";
    context.fillText("LAP", WIDTH - 14, 22);
    context.fillStyle = COLORS.ink;
    context.font = "700 26px ui-monospace, Menlo, monospace";
    context.fillText(state.lapLabel.replace(/^LAP\s*/i, ""), WIDTH - 14, 50);

    // Strategy.
    context.fillStyle = modeColor;
    context.font = "700 22px ui-monospace, Menlo, monospace";
    context.fillText(
      state.mode === "ENERGY_CRITICAL" ? "CRITICAL" : state.mode === "LIFT_COAST" ? "LIFT" : "PUSH",
      WIDTH - 14,
      82,
    );

    // State of charge and the pack bar.
    context.textAlign = "left";
    context.fillStyle = COLORS.muted;
    context.font = "600 12px ui-monospace, Menlo, monospace";
    context.fillText("SOC", 14, 124);
    context.fillStyle = COLORS.ink;
    context.font = "700 22px ui-monospace, Menlo, monospace";
    context.fillText(`${Math.round(state.socPct)}%`, 48, 126);

    const barX = 14;
    const barY = 136;
    const barW = WIDTH - 28;
    context.fillStyle = COLORS.track;
    context.fillRect(barX, barY, barW, 10);
    const fill = Math.max(0, Math.min(1, state.socPct / 100));
    context.fillStyle = state.socPct <= 10 ? COLORS.caution : COLORS.accent;
    context.fillRect(barX, barY, barW * fill, 10);

    // The two distances the strategy actually asks the driver to use.
    context.fillStyle = COLORS.dim;
    context.font = "600 11px ui-monospace, Menlo, monospace";
    context.textAlign = "left";
    context.fillText("PLANNED LIFT", 14, 158);
    context.textAlign = "right";
    context.fillText("TO BRAKE", WIDTH - 14, 158);
    context.fillStyle = COLORS.ink;
    context.font = "700 24px ui-monospace, Menlo, monospace";
    context.textAlign = "left";
    context.fillText(`${Math.round(state.liftDistanceM)}m`, 14, 194);
    context.fillStyle = state.distToBrakeM < 40 ? COLORS.critical : COLORS.ink;
    context.textAlign = "right";
    context.fillText(`${Math.round(state.distToBrakeM)}m`, WIDTH - 14, 194);

    texture.needsUpdate = true;
  };

  return { canvas, texture, draw };
}
