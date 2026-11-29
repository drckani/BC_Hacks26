import { useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import type { ReplayFrame, TrackMap } from "@shared/contracts";
import { TrackPath } from "@/simulation/trackPath";
import { Chassis, FrontAxle } from "./CarBody";
import { SteeringWheel } from "./SteeringWheel";
import { Circuit, createGrassTexture } from "./Circuit";
import { clamp } from "@/lib/format";
import { initialRatio, stepResolution } from "@/simulation/resolutionScaler";

interface CockpitSceneProps {
  frames: ReplayFrame[];
  positionRef: React.MutableRefObject<number>;
  track: TrackMap;
  frame: ReplayFrame;
  lapLabel: string;
}

/** Driver's eye point, metres, in the car's own frame (origin at the axle line). */
const EYE: [number, number, number] = [0, 0.99, 0.44];

/**
 * Sky: a two-pixel-wide vertical gradient used as the scene background. Three
 * draws a texture background as a full-screen quad, so the horizon costs one
 * blit and never a sphere that could occlude the circuit.
 */
function SkyBackdrop() {
  const scene = useThree((state) => state.scene);
  useEffect(() => {
    const canvas = document.createElement("canvas");
    canvas.width = 2;
    canvas.height = 256;
    const context = canvas.getContext("2d");
    if (!context) return;
    const gradient = context.createLinearGradient(0, 0, 0, 256);
    gradient.addColorStop(0, "#3f7db8");
    gradient.addColorStop(0.42, "#7aa9c9");
    gradient.addColorStop(0.72, "#bdd6e1");
    gradient.addColorStop(0.9, "#e2ecef");
    gradient.addColorStop(1, "#e6eeef");
    context.fillStyle = gradient;
    context.fillRect(0, 0, 2, 256);
    const texture = new THREE.CanvasTexture(canvas);
    texture.colorSpace = THREE.SRGBColorSpace;
    scene.background = texture;
    return () => {
      scene.background = null;
      texture.dispose();
    };
  }, [scene]);
  return null;
}

/**
 * Infield: a uniform grass plane that stays put under the car. It is not part
 * of the moving circuit, because grass looks the same from anywhere on it and
 * translating a 1.6 km plane with the track only invites float error.
 */
function Infield() {
  const grass = useMemo(createGrassTexture, []);
  return (
    <mesh rotation-x={-Math.PI / 2} position={[0, -0.12, 0]} frustumCulled={false}>
      <planeGeometry args={[1100, 1100]} />
      <meshStandardMaterial map={grass} color="#ffffff" roughness={1} metalness={0} />
    </mesh>
  );
}

/**
 * Keeps the frame budget without fighting a 60 Hz display.
 *
 * A 60 Hz screen delivers a frame every 16.7 ms, which is above the old
 * "climb back" threshold of 13.5 ms, so quality could only ever fall. The band
 * is now: below 17.8 ms the renderer may step up, above 21.5 ms it steps down,
 * and between the two it holds. At vsync on 60 Hz the average sits at 16.7 ms,
 * inside the climb side of the band.
 *
 * Two guards stop it oscillating: one step per sample window with a short hold
 * afterwards, and a 20 s memory of the ratio that was just too slow, which caps
 * the climb so the scaler cannot immediately re-test a resolution it rejected.
 */
/**
 * Measures the frame time and reports the resolution it wants.
 *
 * The value is applied through the Canvas `dpr` prop rather than by poking the
 * renderer: R3F owns the pixel ratio, and anything written straight onto
 * `gl.setPixelRatio` is overwritten by the next container resize, which is how
 * the view used to snap back to the device ratio after a window resize.
 */
function ResolutionGovernor({
  current,
  onChange,
}: {
  current: number;
  onChange: (ratio: number) => void;
}) {
  const sample = useRef({ frames: 0, elapsed: 0 });
  // Seeded with the ratio actually on screen: a state that starts at zero can
  // never climb or drop, because zero already looks like the floor.
  const control = useRef({ ratio: current, hold: 0, bad: 0, badUntil: 0 });

  useFrame((_, delta) => {
    const budget = sample.current;
    budget.frames += 1;
    budget.elapsed += delta;
    if (budget.elapsed < 0.75) return;
    const averageMs = (budget.elapsed / budget.frames) * 1000;
    budget.frames = 0;
    budget.elapsed = 0;

    const next = stepResolution(control.current, averageMs, performance.now());
    if (next.ratio !== control.current.ratio) {
      control.current = next;
      onChange(next.ratio);
    } else {
      control.current = next;
    }
  });

  return null;
}

function AdaptiveFov() {
  const camera = useThree((state) => state.camera) as THREE.PerspectiveCamera;
  useFrame((state) => {
    const aspect = state.size.width / Math.max(1, state.size.height);
    const next = clamp(70 + (1 - aspect) * 26, 68, 92);
    if (Math.abs(camera.fov - next) > 0.05) {
      camera.fov = next;
      camera.updateProjectionMatrix();
    }
  });
  return null;
}

function smooth(current: number, target: number, rate: number, delta: number): number {
  return current + (target - current) * (1 - Math.exp(-rate * delta));
}

/**
 * World transform: the circuit moves under a car that stays at the origin.
 *
 * The car is placed on the inferred racing line, not the centreline, and is
 * yawed by the line's own heading so it does not look like it is sliding
 * sideways through the corner.
 */
function World({
  frames,
  positionRef,
  path,
  track,
}: {
  frames: ReplayFrame[];
  positionRef: React.MutableRefObject<number>;
  path: TrackPath;
  track: TrackMap;
}) {
  const rotated = useRef<THREE.Group>(null);
  const offset = useRef<THREE.Group>(null);
  const pitch = useRef<THREE.Group>(null);
  const grade = useRef(0);

  useFrame((_, delta) => {
    const position = clamp(positionRef.current, 0, Math.max(0, frames.length - 1));
    const base = Math.floor(position);
    const blend = position - base;
    const current = frames[base];
    const next = frames[Math.min(frames.length - 1, base + 1)];
    const nextDistance = next && next.lapDistanceM >= current.lapDistanceM
      ? next.lapDistanceM
      : current.lapDistanceM;
    const distance = current.lapDistanceM + (nextDistance - current.lapDistanceM) * blend;

    // Point and tangent come from the same line, so the car's heading is the
    // direction it is actually travelling: no sideways crab when the line moves
    // across the road.
    const line = path.lineAt(distance);
    const targetYaw = Math.atan2(-line.tx, -line.tz);
    if (rotated.current) {
      const dt = Math.min(delta, 0.05);
      let dYaw = targetYaw - rotated.current.rotation.y;
      if (dYaw > Math.PI) dYaw -= Math.PI * 2;
      if (dYaw < -Math.PI) dYaw += Math.PI * 2;
      rotated.current.rotation.y += dYaw * (1 - Math.exp(-30 * dt));
    }
    if (offset.current) {
      offset.current.position.set(-line.x, 0, -line.z);
    }
    if (pitch.current) {
      // Grade from the track's own elevation profile, 8 m either side. Tilting
      // the world about the car's lateral axis is what a driver actually sees
      // climbing or dropping into a corner; it costs no extra geometry.
      const slope = Math.atan2(path.poseAt(distance + 8).y - path.poseAt(distance - 8).y, 16);
      if (Number.isFinite(slope)) {
        grade.current = smooth(grade.current, slope, 6, Math.min(delta, 0.05));
        pitch.current.rotation.x = grade.current;
      }
    }
  });

  return (
    // world = R_yaw * R_grade * (v - pose): the translation happens first, so
    // both rotations pivot about the car. Applying the grade to raw map
    // coordinates instead would lever the asphalt metres into the air, because
    // those coordinates run to +-800 m from the map origin.
    <group ref={rotated}>
      <group ref={pitch}>
        <group ref={offset}>
          <Circuit path={path} zones={track.zones} />
        </group>
      </group>
    </group>
  );
}

/**
 * Camera rig: the driver's eyes. Lean follows lateral acceleration, pitch
 * follows longitudinal acceleration, both damped so braking and cornering read
 * as a body moving on its suspension rather than a camera snap.
 */
function DriverEye({
  frames,
  positionRef,
  path,
}: {
  frames: ReplayFrame[];
  positionRef: React.MutableRefObject<number>;
  path: TrackPath;
}) {
  const camera = useThree((state) => state.camera);
  const eased = useRef({ pitch: -0.24, roll: 0, yaw: 0 });

  useFrame((state, delta) => {
    const position = clamp(positionRef.current, 0, Math.max(0, frames.length - 1));
    const base = Math.floor(position);
    const blend = position - base;
    const current = frames[base];
    const next = frames[Math.min(frames.length - 1, base + 1)] ?? current;
    const distance = current.lapDistanceM + Math.max(0, next.lapDistanceM - current.lapDistanceM) * blend;

    const direction = path.available ? Math.sign(path.poseAt(distance).curvature) : 0;
    const gLat = (current.gLat + (next.gLat - current.gLat) * blend) * direction;
    const gLong = current.gLong + (next.gLong - current.gLong) * blend;
    const speed = current.speedKmh;
    const braking = current.brakePct > 4 ? 1 : 0;
    const curb =
      current.cornerRadiusM > 0 && current.cornerRadiusM < 45
        ? clamp(Math.abs(gLat) / 1.1, 0, 1)
        : 0;

    const targetRoll = clamp(-gLat * 0.032, -0.07, 0.07);
    const targetPitch = -0.24 + clamp(-gLong * 0.03, -0.05, 0.05);
    const targetYaw = clamp(-gLat * 0.03, -0.06, 0.06);

    eased.current.roll = smooth(eased.current.roll, targetRoll, 5.5, delta);
    eased.current.pitch = smooth(eased.current.pitch, targetPitch, 6, delta);
    eased.current.yaw = smooth(eased.current.yaw, targetYaw, 4.5, delta);

    // Vibration on position only, in millimetres: road buzz at speed, a lower
    // frequency judder under braking, kerb rumble in tight corners.
    const t = state.clock.elapsedTime;
    const road = Math.sin(t * 41) * 0.0004 * clamp(speed / 90, 0, 1.4);
    const brakeJudder = Math.sin(t * 26) * 0.0019 * braking;
    const kerbRumble = Math.sin(t * 63) * 0.0016 * curb;
    camera.position.set(
      EYE[0] + Math.sin(t * 33) * 0.0005 * curb,
      EYE[1] + road + brakeJudder + kerbRumble,
      EYE[2],
    );
    camera.rotation.order = "YXZ";
    camera.rotation.set(eased.current.pitch, eased.current.yaw, eased.current.roll);
  });

  return null;
}

export function CockpitScene({ frames, positionRef, track, frame, lapLabel }: CockpitSceneProps) {
  const path = useMemo(() => new TrackPath(track.points), [track.points]);
  const [dpr, setDpr] = useState(() =>
    initialRatio(Math.min(typeof window === "undefined" ? 1 : window.devicePixelRatio || 1, 1.5)),
  );
  const hasTrack = path.available;

  // Steering input is read straight off the line the car is driving, looked up
  // a few metres ahead like a driver turning in before the apex. Deriving it
  // from the recorded lateral g instead made the wheel lag the corner by most
  // of a second, which is what made the car look like it was sliding.
  const signedCurvature = useMemo(() => {
    if (!hasTrack) return 0;
    return path.poseAt(frame.lapDistanceM + 4).curvature;
  }, [hasTrack, path, frame.lapDistanceM]);

  return (
    <Canvas
      dpr={dpr}
      gl={{ antialias: false, powerPreference: "high-performance", alpha: false, stencil: false }}
      camera={{ position: EYE, fov: 70, near: 0.09, far: 700 }}
      performance={{ min: 0.6 }}
    >
      <fog attach="fog" args={["#dfe9ec", 150, 760]} />
      <hemisphereLight args={["#dcecf7", "#6d7364", 1.0]} />
      <ambientLight intensity={0.62} />
      <directionalLight position={[55, 80, -35]} intensity={2.8} color="#fff3e0" />
      {/* Fill from the driver's side so the wheel face and its display stay
          legible in the shade of the cockpit. */}
      <SkyBackdrop />
      <Infield />
      <ResolutionGovernor current={dpr} onChange={setDpr} />
      <AdaptiveFov />

      {hasTrack && (
        <World frames={frames} positionRef={positionRef} path={path} track={track} />
      )}
      <Chassis />
      <FrontAxle frames={frames} positionRef={positionRef} />
      <SteeringWheel frame={frame} lapLabel={lapLabel} curvature={signedCurvature} />
      <DriverEye frames={frames} positionRef={positionRef} path={path} />
    </Canvas>
  );
}
