import { useEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { useFrame } from "@react-three/fiber";
import type { ReplayFrame } from "@shared/contracts";
import { createWheelPlate } from "./wheelTexture";
import { clamp } from "@/lib/format";

const CUE_COLORS: Record<ReplayFrame["driverCue"], string> = {
  GREEN: "#2ce489",
  YELLOW: "#f5b24a",
  RED: "#ff4d4f",
};

const WHEELBASE_M = 1.6;
const STEER_RATIO = 3.8;

const SUEDE = "#17181a";
const CARBON = "#101418";
const CAP = "#e8e8e6";

const ROTARY_COLORS = ["#e05252", "#e0a64a", "#e8e05a", "#5ecb6a", "#4fb6d8", "#5a7fe0", "#a56ae0", "#e06ab0"];

/**
 * Formula SAE steering wheel, modelled from the reference car: carbon face
 * plate with team branding, suede grips with white end caps, mirrored button
 * clusters, two colour-ringed rotary selectors, and the cue LED bar along the
 * top edge of the rim.
 */
export function SteeringWheel({ frame }: { frame: ReplayFrame }) {
  const wheel = useRef<THREE.Group>(null);
  const segments = useRef<Array<THREE.MeshStandardMaterial | null>>([]);
  const cueColor = useRef(new THREE.Color(CUE_COLORS[frame.driverCue]));
  const plate = useMemo(() => createWheelPlate(), []);

  useEffect(() => () => plate.texture.dispose(), [plate]);

  useFrame((state, delta) => {
    const target = new THREE.Color(CUE_COLORS[frame.driverCue]);
    // 0.4 s perceived transition: a state change fades, it never snaps.
    cueColor.current.lerp(target, 1 - Math.exp(-delta * 6));

    const clock = state.clock.elapsedTime;
    const phase = frame.pulsePeriodS > 0.5 ? frame.pulsePeriodS : 2.6;
    const breath = 0.5 + 0.5 * Math.sin((clock / phase) * Math.PI * 2);
    const pulse = frame.driverCue === "GREEN" ? 1 : 0.42 + 0.58 * breath;
    const intensity =
      frame.driverCue === "RED" ? 2.4 * pulse : frame.driverCue === "YELLOW" ? 1.7 * pulse : 1.15;

    for (const material of segments.current) {
      if (!material) continue;
      material.color.copy(cueColor.current);
      material.emissive.copy(cueColor.current);
      material.emissiveIntensity = intensity;
    }

    if (wheel.current) {
      const speed = Math.max(frame.speedKmh / 3.6, 1);
      const curvature = (frame.gLat * 9.81) / (speed * speed);
      const steer = clamp(Math.atan(WHEELBASE_M * curvature) * STEER_RATIO, -0.6, 0.6);
      wheel.current.rotation.z += (steer - wheel.current.rotation.z) * (1 - Math.exp(-delta * 7));
    }
  });

  const buttonRows: Array<{ x: number; y: number; color: string }> = [
    { x: -0.082, y: -0.012, color: "#cf3b3b" },
    { x: -0.1, y: -0.05, color: "#3f6fd8" },
    { x: -0.062, y: -0.07, color: "#2f9e57" },
    { x: -0.028, y: -0.082, color: "#1b2228" },
    { x: 0.082, y: -0.012, color: "#cf3b3b" },
    { x: 0.1, y: -0.05, color: "#3f6fd8" },
    { x: 0.062, y: -0.07, color: "#2f9e57" },
    { x: 0.028, y: -0.082, color: "#1b2228" },
  ];

  return (
    <group position={[0, 0.6, -0.36]} rotation-x={-0.38}>
      <group ref={wheel}>
        {/* Rim. */}
        <mesh>
          <torusGeometry args={[0.152, 0.017, 12, 48]} />
          <meshStandardMaterial color={CARBON} roughness={0.55} metalness={0.35} />
        </mesh>

        {/* Suede grips with white end caps. */}
        {[-1, 1].map((side) => (
          <group key={side}>
            <mesh position={[side * 0.126, -0.028, 0]} rotation-z={side * (Math.PI / 2 - 0.16)}>
              <capsuleGeometry args={[0.026, 0.075, 8, 16]} />
              <meshStandardMaterial color={SUEDE} roughness={0.98} metalness={0} />
            </mesh>
            <mesh position={[side * 0.138, -0.083, 0]} rotation-z={side * 0.22}>
              <cylinderGeometry args={[0.025, 0.025, 0.026, 14]} />
              <meshStandardMaterial color={CAP} roughness={0.5} metalness={0.1} />
            </mesh>
            <mesh position={[side * 0.128, 0.043, 0]} rotation-z={side * 0.12}>
              <cylinderGeometry args={[0.026, 0.026, 0.024, 14]} />
              <meshStandardMaterial color={CAP} roughness={0.5} metalness={0.1} />
            </mesh>
          </group>
        ))}

        {/* Carbon face plate with branding. */}
        <mesh position={[0, 0, 0.004]}>
          <boxGeometry args={[0.148, 0.112, 0.012]} />
          <meshStandardMaterial color={CARBON} roughness={0.42} metalness={0.4} />
        </mesh>
        <mesh position={[0, 0, 0.0115]}>
          <planeGeometry args={[0.138, 0.104]} />
          <meshBasicMaterial map={plate.texture} toneMapped={false} />
        </mesh>

        {/* Mirrored button clusters. */}
        {buttonRows.map((button, index) => (
          <mesh key={index} position={[button.x, button.y, 0.016]} rotation-x={Math.PI / 2}>
            <cylinderGeometry args={[0.0085, 0.0085, 0.008, 12]} />
            <meshStandardMaterial color={button.color} roughness={0.5} metalness={0.2} />
          </mesh>
        ))}

        {/* Rotary selectors with colour rings. */}
        {[-1, 1].map((side) => (
          <group key={side} position={[side * 0.046, -0.048, 0.016]}>
            {Array.from({ length: 12 }, (_, index) => {
              const color = ROTARY_COLORS[index % ROTARY_COLORS.length];
              const angle = (index / 12) * Math.PI * 2;
              return (
                <mesh
                  key={index}
                  position={[Math.cos(angle) * 0.0165, Math.sin(angle) * 0.0165, 0]}
                  rotation={[0, 0, angle]}
                >
                  <boxGeometry args={[0.0062, 0.0042, 0.003]} />
                  <meshStandardMaterial color={color} roughness={0.45} emissive={color} emissiveIntensity={0.15} />
                </mesh>
              );
            })}
            <mesh rotation-x={Math.PI / 2}>
              <cylinderGeometry args={[0.012, 0.012, 0.012, 16]} />
              <meshStandardMaterial color="#0d1114" roughness={0.5} metalness={0.4} />
            </mesh>
            <mesh position={[0, 0.009, 0.001]}>
              <boxGeometry args={[0.003, 0.007, 0.002]} />
              <meshStandardMaterial color="#f2f5f7" />
            </mesh>
          </group>
        ))}

        {/* Cue bar: seven segments across the top of the rim. */}
        <group position={[0, 0.161, 0.012]}>
          <mesh position={[0, 0, -0.006]}>
            <boxGeometry args={[0.148, 0.019, 0.008]} />
            <meshStandardMaterial color="#070a0c" roughness={0.9} />
          </mesh>
          {Array.from({ length: 7 }, (_, index) => (
            <mesh key={index} position={[(index - 3) * 0.0185, 0, 0]}>
              <boxGeometry args={[0.013, 0.01, 0.006]} />
              <meshStandardMaterial
                ref={(material) => {
                  segments.current[index] = material;
                }}
                emissive={CUE_COLORS[frame.driverCue]}
                emissiveIntensity={1.2}
                color={CUE_COLORS[frame.driverCue]}
                toneMapped={false}
                roughness={0.3}
              />
            </mesh>
          ))}
        </group>
      </group>
    </group>
  );
}
