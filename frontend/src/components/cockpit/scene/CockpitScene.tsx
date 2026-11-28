import { useMemo, useRef } from "react";
import * as THREE from "three";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import type { ReplayFrame, TrackMap } from "@shared/contracts";
import { TrackPath } from "@/simulation/trackPath";
import { Chassis, FrontAxle } from "./CarBody";
import { SteeringWheel } from "./SteeringWheel";
import { Dashboard } from "./Dashboard";
import { Circuit } from "./Circuit";
import { clamp } from "@/lib/format";

interface CockpitSceneProps {
  frames: ReplayFrame[];
  positionRef: React.MutableRefObject<number>;
  track: TrackMap;
  frame: ReplayFrame;
  lapLabel: string;
}

const EYE: [number, number, number] = [0, 0.985, 0.37];

/**
 * Keep a usable horizontal field of view at any panel aspect.
 *
 * The split layout gives the cockpit a portrait column; a fixed vertical FOV
 * there magnifies the wheel until nothing else is visible. Solving for a
 * constant horizontal angle keeps the car framed the same way in every layout.
 */
function AdaptiveFov() {
  const camera = useThree((state) => state.camera) as THREE.PerspectiveCamera;
  useFrame((state) => {
    const aspect = state.size.width / Math.max(1, state.size.height);
    // Widen as the panel becomes portrait, but never so far that the car
    // shrinks into the middle of the frame.
    const next = clamp(75 + (1 - aspect) * 30, 72, 96);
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

/** World transform: the circuit moves under a car that stays at the origin. */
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

  useFrame(() => {
    const position = clamp(positionRef.current, 0, Math.max(0, frames.length - 1));
    const base = Math.floor(position);
    const blend = position - base;
    const current = frames[base];
    const next = frames[Math.min(frames.length - 1, base + 1)];
    const nextDistance = next && next.lapDistanceM >= current.lapDistanceM
      ? next.lapDistanceM
      : current.lapDistanceM;
    const distance = current.lapDistanceM + (nextDistance - current.lapDistanceM) * blend;
    const pose = path.poseAt(distance);
    if (rotated.current) rotated.current.rotation.y = pose.yaw;
    if (offset.current) offset.current.position.set(-pose.x, 0, -pose.z);
  });

  return (
    <group ref={rotated}>
      <group ref={offset}>
        <Circuit points={track.points} zones={track.zones} />
      </group>
    </group>
  );
}

/**
 * Camera rig: the driver's eyes. Lean follows lateral acceleration, pitch
 * follows longitudinal acceleration, and both are damped so braking and
 * cornering read as a body moving on its suspension rather than a camera snap.
 */
function DriverEye({ frames, positionRef }: { frames: ReplayFrame[]; positionRef: React.MutableRefObject<number> }) {
  const camera = useThree((state) => state.camera);
  const eased = useRef({ pitch: -0.05, roll: 0, yaw: 0 });

  useFrame((state, delta) => {
    const position = clamp(positionRef.current, 0, Math.max(0, frames.length - 1));
    const base = Math.floor(position);
    const blend = position - base;
    const current = frames[base];
    const next = frames[Math.min(frames.length - 1, base + 1)] ?? current;

    const gLat = current.gLat + (next.gLat - current.gLat) * blend;
    const gLong = current.gLong + (next.gLong - current.gLong) * blend;
    const speed = current.speedKmh;

    const targetRoll = clamp(-gLat * 0.04, -0.09, 0.09);
    const targetPitch = -0.13 + clamp(-gLong * 0.035, -0.07, 0.07);
    const targetYaw = clamp(-gLat * 0.04, -0.09, 0.09);

    eased.current.roll = smooth(eased.current.roll, targetRoll, 5.5, delta);
    eased.current.pitch = smooth(eased.current.pitch, targetPitch, 6, delta);
    eased.current.yaw = smooth(eased.current.yaw, targetYaw, 4.5, delta);

    // Engine and road vibration, scaled by speed. Sub-millimetre.
    const shake = Math.sin(state.clock.elapsedTime * 37) * 0.0005 * clamp(speed / 90, 0, 1.4);
    camera.position.set(EYE[0], EYE[1] + shake, EYE[2]);
    camera.rotation.order = "YXZ";
    camera.rotation.set(eased.current.pitch, eased.current.yaw, eased.current.roll);
  });

  return null;
}

/** Static car at the origin; the world slides past it. */
function Car({ frame }: { frame: ReplayFrame }) {
  return (
    <group>
      <Chassis />
      <FrontAxle frame={frame} />
    </group>
  );
}

export function CockpitScene({ frames, positionRef, track, frame, lapLabel }: CockpitSceneProps) {
  const path = useMemo(() => new TrackPath(track.points), [track.points]);
  const hasTrack = path.available;

  return (
    <Canvas
      dpr={[1, 1.75]}
      gl={{ antialias: true, powerPreference: "high-performance", alpha: true }}
      camera={{ position: EYE, fov: 76, near: 0.02, far: 520 }}
      onCreated={({ gl }) => {
        gl.setClearColor("#0b1418", 0);
      }}
    >
      <fog attach="fog" args={["#101c1c", 90, 340]} />
      <ambientLight intensity={1.3} />
      <hemisphereLight args={["#b6c6d0", "#12211a", 0.9]} />
      <directionalLight position={[8, 14, -6]} intensity={2.6} />
      <directionalLight position={[-6, 8, 10]} intensity={0.7} />
      <directionalLight position={[-4, 3, -9]} intensity={0.5} color="#9fc4d8" />
      <AdaptiveFov />

      {hasTrack && (
        <World frames={frames} positionRef={positionRef} path={path} track={track} />
      )}
      <Car frame={frame} />
      <Dashboard frame={frame} lapLabel={lapLabel} />
      <SteeringWheel frame={frame} />
      <DriverEye frames={frames} positionRef={positionRef} />
    </Canvas>
  );
}
