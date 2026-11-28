import { useEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { useFrame } from "@react-three/fiber";
import type { ReplayFrame } from "@shared/contracts";
import { createDash } from "./dashTexture";
import { clamp } from "@/lib/format";

const CUE_COLORS: Record<ReplayFrame["driverCue"], string> = {
  GREEN: "#2ce489",
  YELLOW: "#f5b24a",
  RED: "#ff4d4f",
};

const WHEELBASE_M = 1.6;
const STEER_RATIO = 3.8;

/**
 * Compact FSAE steering wheel with a digital dash and the driver cue LED bar.
 *
 * The cue lives at the top centre of the rim, in the driver's foveal-to-
 * peripheral band. It is the only element on the wheel that changes state:
 * steady green, a slow amber breath, a slightly faster red breath. Colour and
 * intensity are damped, so a state change reads as a fade rather than a flash.
 */
export function SteeringWheel({ frame, lapLabel }: { frame: ReplayFrame; lapLabel: string }) {
  const wheel = useRef<THREE.Group>(null);
  const segments = useRef<Array<THREE.MeshStandardMaterial | null>>([]);

  const cueColor = useRef(new THREE.Color(CUE_COLORS[frame.driverCue]));

  const dash = useMemo(() => createDash(), []);

  useEffect(() => {
    dash.draw({
      speedKmh: frame.speedKmh,
      mode: frame.mode,
      distToBrakeM: frame.distToNextBrakeM,
      braking: frame.brakingZone === 1,
      socPct: frame.socPct,
      lapLabel,
      cue: frame.driverCue,
    });
  }, [dash, frame, lapLabel]);

  useEffect(() => {
    return () => {
      dash.texture.dispose();
      dash.canvas.remove();
    };
  }, [dash]);

  useFrame((state, delta) => {
    const target = new THREE.Color(CUE_COLORS[frame.driverCue]);
    // 0.4 s perceived transition: no abrupt colour jumps.
    const blend = 1 - Math.exp(-delta * 6);
    cueColor.current.lerp(target, blend);

    const clock = state.clock.elapsedTime;
    const phase = frame.pulsePeriodS > 0.5 ? frame.pulsePeriodS : 2.6;
    const breath = 0.5 + 0.5 * Math.sin((clock / phase) * Math.PI * 2);
    // Green is a steady glow; amber and red breathe within a smooth envelope.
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
      // Steering angle from the same curvature the strategy sees: lateral
      // acceleration at the current speed is v^2 * kappa.
      const speed = Math.max(frame.speedKmh / 3.6, 1);
      const curvature = (frame.gLat * 9.81) / (speed * speed);
      const steer = clamp(Math.atan(WHEELBASE_M * curvature) * STEER_RATIO, -0.6, 0.6);
      wheel.current.rotation.z += (steer - wheel.current.rotation.z) * (1 - Math.exp(-delta * 7));
    }
  });

  return (
    <group position={[0, 0.63, -0.31]} rotation-x={-0.42}>
      <group ref={wheel}>
        {/* Rim and hub. */}
        <mesh>
          <torusGeometry args={[0.142, 0.016, 10, 42]} />
          <meshStandardMaterial color="#11161a" roughness={0.85} metalness={0.15} />
        </mesh>
        <mesh position={[0, 0, 0.008]} rotation-x={Math.PI / 2}>
          <cylinderGeometry args={[0.052, 0.052, 0.036, 20]} />
          <meshStandardMaterial color="#232b31" metalness={0.7} roughness={0.35} />
        </mesh>
        {[0, 1, 2].map((spoke) => (
          <mesh key={spoke} rotation-z={(spoke * Math.PI * 2) / 3 + Math.PI / 2} position={[0, 0, 0.002]}>
            <boxGeometry args={[0.018, 0.1, 0.014]} />
            <meshStandardMaterial color="#2a3238" metalness={0.7} roughness={0.4} />
          </mesh>
        ))}

        {/* Mounted dash. The bezel is opaque and one millimetre proud of the
            screen so nothing behind the wheel can bleed into the display. */}
        <mesh position={[0, -0.004, 0.017]}>
          <boxGeometry args={[0.208, 0.126, 0.008]} />
          <meshStandardMaterial color="#05080a" roughness={0.75} metalness={0.2} />
        </mesh>
        <mesh position={[0, -0.004, 0.0225]}>
          <planeGeometry args={[0.196, 0.114]} />
          <meshBasicMaterial map={dash.texture} toneMapped={false} />
        </mesh>

        {/* Binnacle: closes the gap between dash and rim so nothing behind the
            wheel reads as a display element. */}
        <mesh position={[0, 0.092, 0.016]}>
          <boxGeometry args={[0.185, 0.076, 0.01]} />
          <meshStandardMaterial color="#090d10" roughness={0.9} metalness={0.1} />
        </mesh>

        {/* Cue bar: seven segments across the top of the rim. */}
        <group position={[0, 0.127, 0.02]}>
          {Array.from({ length: 7 }, (_, index) => (
            <mesh key={index} position={[(index - 3) * 0.019, 0, 0]}>
              <boxGeometry args={[0.014, 0.011, 0.006]} />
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

        {/* Buttons: torque map, regen, radio, dash page. */}
        {[
          [-0.07, -0.052],
          [-0.03, -0.066],
          [0.03, -0.066],
          [0.07, -0.052],
        ].map(([x, y], index) => (
          <mesh key={index} position={[x, y, 0.012]} rotation-x={Math.PI / 2}>
            <cylinderGeometry args={[0.009, 0.009, 0.008, 12]} />
            <meshStandardMaterial
              color={index === 0 ? "#c8393d" : index === 3 ? "#35e08a" : "#39424a"}
              emissive={index === 0 ? "#c8393d" : "#000000"}
              emissiveIntensity={index === 0 ? 0.4 : 0}
              roughness={0.6}
            />
          </mesh>
        ))}
      </group>
    </group>
  );
}
