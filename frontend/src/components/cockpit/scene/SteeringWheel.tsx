import { useEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { useFrame } from "@react-three/fiber";
import type { ReplayFrame } from "@shared/contracts";
import { createDash } from "./dashTexture";
import { clamp } from "@/lib/format";

/** Cue lamp colours. Green is *off*: no instruction means no light. */
const CUE_COLORS: Record<ReplayFrame["driverCue"], string> = {
  GREEN: "#0d1418",
  YELLOW: "#f5b24a",
  RED: "#ff4d4f",
};

const WHEELBASE_M = 1.55;
const STEER_RATIO = 3.6;
const MAX_STEER_RAD = 0.62;

const SUEDE = "#16171a";
const CARBON = "#0e1216";
const CAP = "#e7e7e3";

const ROTARY_COLORS = ["#e05252", "#e0a64a", "#e8e05a", "#5ecb6a", "#4fb6d8", "#5a7fe0"];

/**
 * Formula SAE steering wheel.
 *
 * Geometry follows the reference car rather than an F1 wheel: a flat-bottom
 * D-shape about 300 mm across, suede grips with white end caps, a carbon face
 * plate that carries the driver display, mirrored button clusters and two
 * colour-ringed rotary selectors. One lamp at the top of the rim carries the
 * whole strategy cue.
 *
 * The display replaced the team logo because a driver cannot read paragraphs at
 * 90 km/h, and a chassis-mounted screen would sit in their sight line.
 */
export function SteeringWheel({
  frame,
  lapLabel,
  curvature,
}: {
  frame: ReplayFrame;
  lapLabel: string;
  /** Signed path curvature (1/m), positive = left. */
  curvature: number;
}) {
  const wheel = useRef<THREE.Group>(null);
  const lamp = useRef<THREE.MeshStandardMaterial>(null);
  const cueColor = useRef(new THREE.Color(CUE_COLORS[frame.driverCue]));
  const dash = useMemo(() => createDash(), []);
  const steer = useRef({ angle: 0, velocity: 0 });

  useEffect(() => {
    dash.draw({
      speedKmh: frame.speedKmh,
      lapLabel,
      socPct: frame.socPct,
      mode: frame.mode,
      liftDistanceM: frame.liftDistanceM,
      distToBrakeM: frame.distToNextBrakeM,
    });
  }, [dash, frame, lapLabel]);

  useEffect(() => () => dash.texture.dispose(), [dash]);

  useFrame((state, delta) => {
    const dt = Math.min(delta, 0.05);
    const target = new THREE.Color(CUE_COLORS[frame.driverCue]);
    cueColor.current.lerp(target, 1 - Math.exp(-dt * 10));

    if (lamp.current) {
      const active = frame.driverCue !== "GREEN";
      const period = frame.pulsePeriodS > 0.3 ? frame.pulsePeriodS : 0.7;
      // 1-2 Hz breathing, peripheral-vision band. Only this lamp pulses; the
      // screen and the rest of the cockpit stay still.
      const breath = 0.5 + 0.5 * Math.sin((state.clock.elapsedTime / period) * Math.PI * 2);
      lamp.current.color.copy(cueColor.current);
      lamp.current.emissive.copy(cueColor.current);
      lamp.current.emissiveIntensity = active
        ? (frame.driverCue === "RED" ? 3.2 : 2.4) * (0.35 + 0.65 * breath)
        : 0.0;
    }

    if (wheel.current) {
      const speed = Math.max(frame.speedKmh / 3.6, 1.5);
      // `curvature` is signed, taken from the same polyline that draws the road,
      // so left/right can never disagree with what the driver sees. The CSV's
      // `curvature_inv_m` is unsigned, which is why the old build could only
      // ever turn the rim one way.
      //
      // Positive curvature = left-hand bend, and a positive rotation about the
      // wheel's +Z axis is counter-clockwise from the driver, i.e. left.
      const targetAngle = clamp(
        Math.atan(WHEELBASE_M * curvature) * STEER_RATIO,
        -MAX_STEER_RAD,
        MAX_STEER_RAD,
      );

      // Critically damped spring: no snapping, no overshoot, and the rim keeps
      // moving for a moment after the corner ends, like a real rack unloading.
      const stiffness = 52;
      const damping = 12.5;
      const acceleration =
        (targetAngle - steer.current.angle) * stiffness - steer.current.velocity * damping;
      steer.current.velocity += acceleration * dt;
      steer.current.angle += steer.current.velocity * dt;

      // Road/tyre tremor, sub-degree, scaled by speed.
      const tremor = Math.sin(state.clock.elapsedTime * 21.0) * 0.0016 * clamp(speed / 25, 0, 1);
      wheel.current.rotation.z = steer.current.angle + tremor;
    }
  });

  // Kept clear of the screen: a button that occludes the speed readout is a
  // safety problem, not a styling one.
  const buttons: Array<{ x: number; y: number; color: string }> = [
    { x: -0.067, y: 0.032, color: "#cf3b3b" },
    { x: -0.067, y: 0.006, color: "#3f6fd8" },
    { x: -0.067, y: -0.026, color: "#2f9e57" },
    { x: -0.067, y: -0.052, color: "#1b2228" },
    { x: 0.067, y: 0.032, color: "#cf3b3b" },
    { x: 0.067, y: 0.006, color: "#3f6fd8" },
    { x: 0.067, y: -0.026, color: "#2f9e57" },
    { x: 0.067, y: -0.052, color: "#1b2228" },
  ];

  // Arc leaves a gap at the bottom for the D-wheel's straight chord.
  const ARC = Math.PI * 1.56;
  const ARC_ROTATION = -0.86;

  return (
    <group position={[0, 0.6, -0.205]} rotation-x={-0.34}>
      <group ref={wheel}>
        {/* D-shaped rim. */}
        <mesh rotation-z={ARC_ROTATION}>
          <torusGeometry args={[0.152, 0.0155, 12, 44, ARC]} />
          <meshStandardMaterial color={CARBON} roughness={0.5} metalness={0.35} />
        </mesh>
        <mesh position={[0, -0.116, 0]}>
          <boxGeometry args={[0.196, 0.019, 0.028]} />
          <meshStandardMaterial color={CARBON} roughness={0.45} metalness={0.35} />
        </mesh>

        {/* Suede grips with white end caps. */}
        {[-1, 1].map((side) => (
          <group key={side}>
            <mesh position={[side * 0.145, -0.005, 0]} rotation-z={side * (Math.PI / 2 - 0.1)}>
              <capsuleGeometry args={[0.024, 0.085, 8, 16]} />
              <meshStandardMaterial color={SUEDE} roughness={0.98} metalness={0} />
            </mesh>
            <mesh position={[side * 0.158, -0.06, 0]} rotation-z={side * 0.18}>
              <cylinderGeometry args={[0.023, 0.023, 0.03, 14]} />
              <meshStandardMaterial color={CAP} roughness={0.55} metalness={0.05} />
            </mesh>
            <mesh position={[side * 0.152, 0.062, 0]} rotation-z={side * 0.12}>
              <cylinderGeometry args={[0.024, 0.024, 0.026, 14]} />
              <meshStandardMaterial color={CAP} roughness={0.55} metalness={0.05} />
            </mesh>
          </group>
        ))}

        {/* Carbon face plate and the driver display. */}
        <mesh position={[0, 0.006, 0.002]}>
          <boxGeometry args={[0.152, 0.178, 0.012]} />
          <meshStandardMaterial color={CARBON} roughness={0.4} metalness={0.4} />
        </mesh>
        <mesh position={[0, 0.014, 0.0095]}>
          <planeGeometry args={[0.112, 0.07]} />
          <meshBasicMaterial map={dash.texture} toneMapped={false} />
        </mesh>

        {/* Mirrored button clusters flanking the display. */}
        {buttons.map((button, index) => (
          <mesh key={index} position={[button.x, button.y, 0.012]} rotation-x={Math.PI / 2}>
            <cylinderGeometry args={[0.0062, 0.0062, 0.007, 12]} />
            <meshStandardMaterial color={button.color} roughness={0.5} metalness={0.2} />
          </mesh>
        ))}

        {/* Rotary selectors. */}
        {[-1, 1].map((side) => (
          <group key={side} position={[side * 0.049, -0.054, 0.012]}>
            {Array.from({ length: 12 }, (_, index) => {
              const color = ROTARY_COLORS[index % ROTARY_COLORS.length];
              const angle = (index / 12) * Math.PI * 2;
              return (
                <mesh
                  key={index}
                  position={[Math.cos(angle) * 0.0165, Math.sin(angle) * 0.0165, 0]}
                  rotation={[0, 0, angle]}
                >
                  <boxGeometry args={[0.0058, 0.0038, 0.003]} />
                  <meshStandardMaterial color={color} roughness={0.45} emissive={color} emissiveIntensity={0.2} />
                </mesh>
              );
            })}
            <mesh rotation-x={Math.PI / 2}>
              <cylinderGeometry args={[0.0115, 0.0115, 0.012, 16]} />
              <meshStandardMaterial color="#0b0f12" roughness={0.55} metalness={0.4} />
            </mesh>
            <mesh position={[0, 0.011, 0.001]}>
              <boxGeometry args={[0.0028, 0.006, 0.002]} />
              <meshStandardMaterial color="#eef2f4" />
            </mesh>
          </group>
        ))}

        {/* The single cue lamp, centred at the top of the rim. */}
        <group position={[0, 0.162, 0.016]}>
          <mesh position={[0, 0, -0.004]}>
            <boxGeometry args={[0.046, 0.028, 0.018]} />
            <meshStandardMaterial color="#070a0c" roughness={0.9} />
          </mesh>
          <mesh>
            <sphereGeometry args={[0.0092, 16, 16]} />
            <meshStandardMaterial
              ref={lamp}
              color={CUE_COLORS[frame.driverCue]}
              emissive={CUE_COLORS[frame.driverCue]}
              emissiveIntensity={2.0}
              toneMapped={false}
              roughness={0.28}
            />
          </mesh>
          {/* Faint lens ring so the lamp reads as hardware even when dark. */}
          <mesh rotation-x={Math.PI / 2} position={[0, 0, 0.0085]}>
            <torusGeometry args={[0.0105, 0.0016, 6, 18]} />
            <meshStandardMaterial color="#2a3339" metalness={0.7} roughness={0.4} />
          </mesh>
        </group>
      </group>
    </group>
  );
}
