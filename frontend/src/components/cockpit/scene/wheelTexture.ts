import * as THREE from "three";

/**
 * Face plate of the steering wheel: team mark, model line and a pair of accent
 * sweeps, drawn once into a texture. The reference wheel is a carbon plate with
 * printed branding, so this is a decal rather than a re-render every frame.
 */
export function createWheelPlate() {
  const canvas = document.createElement("canvas");
  canvas.width = 256;
  canvas.height = 192;
  const context = canvas.getContext("2d");
  if (!context) throw new Error("2D canvas unavailable");

  context.fillStyle = "#0a0d0f";
  context.fillRect(0, 0, 256, 192);

  // Carbon weave hint.
  context.strokeStyle = "rgba(255,255,255,0.035)";
  context.lineWidth = 1;
  for (let x = -192; x < 256; x += 9) {
    context.beginPath();
    context.moveTo(x, 0);
    context.lineTo(x + 192, 192);
    context.stroke();
  }
  for (let x = 0; x < 448; x += 9) {
    context.beginPath();
    context.moveTo(x, 0);
    context.lineTo(x - 192, 192);
    context.stroke();
  }

  context.strokeStyle = "#232b31";
  context.lineWidth = 4;
  context.strokeRect(4, 4, 248, 184);

  context.textAlign = "center";
  context.fillStyle = "#eef2f4";
  context.font = "700 44px ui-sans-serif, system-ui, -apple-system, sans-serif";
  context.fillText("FSAE", 128, 74);

  context.fillStyle = "#8d9aa4";
  context.font = "600 13px ui-monospace, Menlo, monospace";
  context.fillText("W I L D F O U", 128, 96);

  // Accent sweeps.
  context.lineWidth = 3;
  context.strokeStyle = "#2ce489";
  context.beginPath();
  context.arc(128, 132, 34, Math.PI * 1.15, Math.PI * 1.65);
  context.stroke();
  context.strokeStyle = "#4a9df8";
  context.beginPath();
  context.arc(128, 132, 34, Math.PI * 1.35, Math.PI * 1.85);
  context.stroke();

  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.anisotropy = 4;
  return { canvas, texture };
}
