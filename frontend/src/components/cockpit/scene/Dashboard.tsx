import { useEffect, useMemo } from "react";
import type { ReplayFrame } from "@shared/contracts";
import { createDash } from "./dashTexture";

/**
 * The car's own dash: a small screen on a stalk above the steering wheel, as on
 * the reference car, with a switch panel to its left.
 *
 * It is chassis-mounted, so it does not turn with the wheel. That is deliberate:
 * a driver can read speed and brake distance mid-corner without the numbers
 * rotating away from them.
 */
export function Dashboard({ frame, lapLabel }: { frame: ReplayFrame; lapLabel: string }) {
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

  useEffect(() => () => dash.texture.dispose(), [dash]);

  return (
    <group>
      {/* Stalk and mounting bracket. */}
      <mesh position={[0, 0.735, -0.54]} rotation-x={0.12}>
        <boxGeometry args={[0.032, 0.2, 0.012]} />
        <meshStandardMaterial color="#20262b" metalness={0.7} roughness={0.4} />
      </mesh>

      <group position={[0, 0.848, -0.47]} rotation-x={-0.12}>
        {/* Housing, screen and bezel. */}
        <mesh>
          <boxGeometry args={[0.226, 0.112, 0.058]} />
          <meshStandardMaterial color="#0d1114" roughness={0.55} metalness={0.35} />
        </mesh>
        <mesh position={[0, 0, 0.0305]}>
          <planeGeometry args={[0.196, 0.083]} />
          <meshBasicMaterial map={dash.texture} toneMapped={false} />
        </mesh>
        <mesh position={[0, 0.062, 0]}>
          <boxGeometry args={[0.23, 0.006, 0.06]} />
          <meshStandardMaterial color="#161c21" metalness={0.6} roughness={0.4} />
        </mesh>

        {/* Status LED on the housing. */}
        <mesh position={[0.099, -0.048, 0.032]}>
          <sphereGeometry args={[0.004, 8, 8]} />
          <meshStandardMaterial color="#2ce489" emissive="#2ce489" emissiveIntensity={1.4} toneMapped={false} />
        </mesh>
      </group>

      {/* Switch panel to the left of the dash. */}
      <group position={[-0.183, 0.772, -0.48]} rotation-x={-0.1} rotation-y={0.26}>
        <mesh>
          <boxGeometry args={[0.088, 0.058, 0.016]} />
          <meshStandardMaterial color="#10151a" roughness={0.6} metalness={0.3} />
        </mesh>
        {[
          { x: -0.026, y: 0.012, color: "#cf3b3b" },
          { x: 0, y: 0.012, color: "#e9edf0" },
          { x: 0.026, y: 0.012, color: "#e9edf0" },
          { x: -0.026, y: -0.013, color: "#1c2228" },
          { x: 0, y: -0.013, color: "#e9edf0" },
          { x: 0.026, y: -0.013, color: "#cf3b3b" },
        ].map((button, index) => (
          <mesh key={index} position={[button.x, button.y, 0.009]} rotation-x={Math.PI / 2}>
            <cylinderGeometry args={[0.0062, 0.0062, 0.006, 12]} />
            <meshStandardMaterial color={button.color} roughness={0.5} />
          </mesh>
        ))}
      </group>
    </group>
  );
}
