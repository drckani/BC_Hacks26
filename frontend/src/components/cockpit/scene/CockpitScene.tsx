import { useMemo, useRef } from "react";
import * as THREE from "three";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import type { ReplayFrame, TrackMap } from "@shared/contracts";
import { TrackPath } from "@/simulation/trackPath";
import { Chassis, FrontAxle } from "./CarBody";
import { SteeringWheel } from "./SteeringWheel";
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
  const eased = useRef({ pitch: -0.05, roll: 0, yaw: 0 });

  useFrame((state, delta) => {
    const position = clamp(positionRef.current, 0, Math.max(0, frames.length - 1));
    const base = Math.floor(position);
    const blend = position - base;
    const current = frames[base];
    const next = frames[Math.min(frames.length - 1, base + 1)] ?? current;
    const distance = current.lapDistanceM + Math.max(0, next.lapDistanceM - current.lapDistanceM) * blend;

    // The recorded lateral g is a magnitude: every corner on this track has an
    // unsigned curvature. The sign comes from the rendered geometry, which is
    // also what decides whether the horizon leans left or right.
    const direction = path.available ? Math.sign(path.poseAt(distance).curvature) : 0;
    const gLat = (current.gLat + (next.gLat - current.gLat) * blend) * direction;
    const gLong = current.gLong + (next.gLong - current.gLong) * blend;
    const speed = current.speedKmh;
    const braking = current.brakePct > 4 ? 1 : 0;
    // Curb strike: tight corner at speed. A 1.2 g lateral load is the threshold
    // where the chassis starts to pick up the kerb rather than the tyre.
    const curb = current.cornerRadiusM > 0 && current.cornerRadiusM < 45 ? clamp(Math.abs(gLat) / 1.1, 0, 1) : 0;

    const targetRoll = clamp(-gLat * 0.04, -0.09, 0.09);
    const targetPitch = -0.13 + clamp(-gLong * 0.035, -0.07, 0.07);
    const targetYaw = clamp(-gLat * 0.04, -0.09, 0.09);

    eased.current.roll = smooth(eased.current.roll, targetRoll, 5.5, delta);
    eased.current.pitch = smooth(eased.current.pitch, targetPitch, 6, delta);
    eased.current.yaw = smooth(eased.current.yaw, targetYaw, 4.5, delta);

    // Vibration is applied to position only, in millimetres: road buzz at speed,
    // a lower-frequency judder under braking, and a kerb rumble in tight
    // corners. None of it moves the aiming point of the eye.
    const t = state.clock.elapsedTime;
    const road = Math.sin(t * 41) * 0.00045 * clamp(speed / 90, 0, 1.4);
    const brakeJudder = Math.sin(t * 26) * 0.0022 * braking;
    const kerbRumble = Math.sin(t * 63) * 0.0018 * curb;
    const shake = road + brakeJudder + kerbRumble;
    camera.position.set(EYE[0] + Math.sin(t * 33) * 0.0006 * curb, EYE[1] + shake, EYE[2]);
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

  // Signed curvature for the steering wheel: direction from the road geometry
  // (looked up 6 m ahead, as a driver turns in before the apex), magnitude from
  // the recorded lateral acceleration so the angle matches corner severity.
  const signedCurvature = useMemo(() => {
    if (!hasTrack) return 0;
    const direction = Math.sign(path.poseAt(frame.lapDistanceM + 6).curvature);
    const speed = Math.max(frame.speedKmh / 3.6, 2);
    return (direction * Math.abs(frame.gLat * 9.81)) / (speed * speed);
  }, [hasTrack, path, frame.lapDistanceM, frame.gLat, frame.speedKmh]);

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
      <ambientLight intensity={1.55} />
      <hemisphereLight args={["#c4d2db", "#16241c", 1.0]} />
      <directionalLight position={[8, 14, -6]} intensity={3.0} />
      <directionalLight position={[-6, 8, 10]} intensity={0.9} />
      <directionalLight position={[-4, 3, -9]} intensity={0.35} color="#9fc4d8" />
      {/* Soft fill from the front so the wheel face and display stay legible. */}
      <pointLight position={[0.15, 0.9, -0.1]} intensity={1.1} distance={1.6} color="#c8d8e2" />
      <AdaptiveFov />

      {hasTrack && (
        <World frames={frames} positionRef={positionRef} path={path} track={track} />
      )}
      <Car frame={frame} />
      <SteeringWheel frame={frame} lapLabel={lapLabel} curvature={signedCurvature} />
      <DriverEye frames={frames} positionRef={positionRef} path={path} />
    </Canvas>
  );
}
