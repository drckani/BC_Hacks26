import { useMemo, useRef } from "react";
import * as THREE from "three";
import { useFrame } from "@react-three/fiber";
import type { ReplayFrame } from "@shared/contracts";

const TUBE = "#2d353d";
const TUBE_DARK = "#1b2127";
const PANEL = "#171d22";
const ACCENT = "#35e08a";

const RADIUS = 0.011;

interface TubeProps {
  from: [number, number, number];
  to: [number, number, number];
  radius?: number;
  color?: string;
}

/** One chrome-moly tube, positioned by its endpoints. */
function Tube({ from, to, radius = RADIUS, color = TUBE }: TubeProps) {
  const transform = useMemo(() => {
    const start = new THREE.Vector3(...from);
    const end = new THREE.Vector3(...to);
    const direction = end.clone().sub(start);
    const length = direction.length();
    const midpoint = start.clone().add(end).multiplyScalar(0.5);
    const quaternion = new THREE.Quaternion().setFromUnitVectors(
      new THREE.Vector3(0, 1, 0),
      direction.clone().normalize(),
    );
    return { midpoint, quaternion, length };
  }, [from, to]);

  return (
    <mesh position={transform.midpoint} quaternion={transform.quaternion}>
      <cylinderGeometry args={[radius, radius, transform.length, 8]} />
      <meshStandardMaterial color={color} metalness={0.86} roughness={0.38} />
    </mesh>
  );
}

/**
 * Spaceframe cockpit, seen from the driver's eye.
 *
 * Proportions follow a typical FSAE chassis: a 0.6 m wide cockpit opening, a
 * main hoop just behind the driver's shoulders, a low nose and outboard front
 * suspension. Nothing here is Formula 1 sized.
 */
export function Chassis() {
  const tubes: Array<{ from: [number, number, number]; to: [number, number, number] }> = [
    // Main hoop and its bracing.
    { from: [-0.33, 0.18, 0.44], to: [-0.33, 0.84, 0.44] },
    { from: [0.33, 0.18, 0.44], to: [0.33, 0.84, 0.44] },
    { from: [-0.33, 0.84, 0.44], to: [0.33, 0.84, 0.44] },
    { from: [-0.33, 0.84, 0.44], to: [-0.18, 0.84, 0.94] },
    { from: [0.33, 0.84, 0.44], to: [0.18, 0.84, 0.94] },
    // Front hoop.
    { from: [-0.31, 0.18, -0.62], to: [-0.31, 0.68, -0.62] },
    { from: [0.31, 0.18, -0.62], to: [0.31, 0.68, -0.62] },
    { from: [-0.31, 0.68, -0.62], to: [0.31, 0.68, -0.62] },
    // Front bulkhead.
    { from: [-0.29, 0.16, -1.0], to: [-0.29, 0.58, -1.0] },
    { from: [0.29, 0.16, -1.0], to: [0.29, 0.58, -1.0] },
    { from: [-0.29, 0.58, -1.0], to: [0.29, 0.58, -1.0] },
    { from: [-0.29, 0.16, -1.0], to: [0.29, 0.16, -1.0] },
    // Side impact structure.
    { from: [-0.29, 0.16, -1.0], to: [-0.33, 0.18, 0.44] },
    { from: [0.29, 0.16, -1.0], to: [0.33, 0.18, 0.44] },
    { from: [-0.31, 0.68, -0.62], to: [-0.33, 0.62, 0.44] },
    { from: [0.31, 0.68, -0.62], to: [0.33, 0.62, 0.44] },
    { from: [-0.29, 0.16, -1.0], to: [-0.31, 0.68, -0.62] },
    { from: [0.29, 0.16, -1.0], to: [0.31, 0.68, -0.62] },
    // Dash hoop + steering column.
    { from: [-0.30, 0.54, -0.56], to: [0.30, 0.54, -0.56] },
    { from: [0, 0.56, -0.52], to: [0, 0.71, -0.31] },
    // Floor rails.
    { from: [-0.26, 0.12, -0.98], to: [-0.30, 0.12, 0.44] },
    { from: [0.26, 0.12, -0.98], to: [0.30, 0.12, 0.44] },
  ];

  return (
    <group>
      {tubes.map((tube, index) => (
        <Tube key={index} from={tube.from} to={tube.to} />
      ))}
      {/* Rear diagonal tubes give the hoop a triangulated look. */}
      <Tube from={[-0.33, 0.18, 0.44]} to={[0.33, 0.18, 0.44]} color={TUBE_DARK} />

      {/* Nose cone. */}
      <mesh position={[0, 0.3, -1.44]} rotation-x={-Math.PI / 2}>
        <cylinderGeometry args={[0.045, 0.2, 0.86, 14]} />
        <meshStandardMaterial color={PANEL} metalness={0.5} roughness={0.5} />
      </mesh>
      <mesh position={[0, 0.46, -1.2]}>
        <boxGeometry args={[0.34, 0.02, 0.5]} />
        <meshStandardMaterial color={ACCENT} metalness={0.3} roughness={0.5} />
      </mesh>

      {/* Floor pan and seat. */}
      <mesh position={[0, 0.1, -0.36]}>
        <boxGeometry args={[0.68, 0.02, 1.5]} />
        <meshStandardMaterial color={TUBE_DARK} metalness={0.4} roughness={0.7} />
      </mesh>
      {/* Nose top panel: gives the eye a surface between bulkhead and cone. */}
      <mesh position={[0, 0.43, -1.28]} rotation-x={0.03}>
        <boxGeometry args={[0.38, 0.02, 0.62]} />
        <meshStandardMaterial color="#20282e" metalness={0.45} roughness={0.55} />
      </mesh>
      <mesh position={[0, 0.44, 0.3]} rotation-x={0.22}>
        <boxGeometry args={[0.46, 0.6, 0.24]} />
        <meshStandardMaterial color="#0e1317" roughness={0.95} />
      </mesh>

      {/* Sidepods. */}
      {[-1, 1].map((side) => (
        <group key={side}>
          <mesh position={[side * 0.47, 0.25, -0.02]}>
            <boxGeometry args={[0.22, 0.22, 0.84]} />
            <meshStandardMaterial color={PANEL} metalness={0.35} roughness={0.62} />
          </mesh>
          <mesh position={[side * 0.582, 0.25, -0.02]}>
            <boxGeometry args={[0.006, 0.075, 0.74]} />
            <meshStandardMaterial color={ACCENT} emissive={ACCENT} emissiveIntensity={0.4} />
          </mesh>
        </group>
      ))}
    </group>
  );
}

const WHEEL_RADIUS = 0.229;
const WHEEL_X = 0.61;
const WHEEL_Z = -1.14;

/**
 * Outboard front suspension and wheels. The wheels spin with road speed and
 * steer with track curvature; the arms are static geometry placed from the
 * same hardpoints a real car would use.
 */
export function FrontAxle({ frame }: { frame: ReplayFrame }) {
  const left = useRef<THREE.Group>(null);
  const right = useRef<THREE.Group>(null);
  const spin = useRef(0);
  const lastTime = useRef<number | null>(null);

  useFrame((state) => {
    const elapsed = state.clock.elapsedTime;
    const delta = lastTime.current === null ? 0 : elapsed - lastTime.current;
    lastTime.current = elapsed;
    // Wheel angular velocity from road speed (rad/s = v / r).
    spin.current += ((frame.speedKmh / 3.6) / WHEEL_RADIUS) * delta;
    if (left.current) left.current.rotation.x = -spin.current;
    if (right.current) right.current.rotation.x = -spin.current;
  });

  const arms = useMemo(() => {
    const build = (side: number) => [
      {
        from: [side * 0.27, 0.2, -0.94] as [number, number, number],
        to: [side * (WHEEL_X - 0.09), 0.22, WHEEL_Z] as [number, number, number],
      },
      {
        from: [side * 0.27, 0.4, -0.97] as [number, number, number],
        to: [side * (WHEEL_X - 0.09), 0.34, WHEEL_Z] as [number, number, number],
      },
      {
        from: [side * 0.27, 0.2, -0.94] as [number, number, number],
        to: [side * (WHEEL_X - 0.09), 0.34, WHEEL_Z] as [number, number, number],
      },
      {
        from: [side * 0.27, 0.4, -0.97] as [number, number, number],
        to: [side * (WHEEL_X - 0.09), 0.22, WHEEL_Z] as [number, number, number],
      },
      // Pushrod and damper.
      {
        from: [side * (WHEEL_X - 0.1), 0.24, WHEEL_Z] as [number, number, number],
        to: [side * 0.3, 0.6, -0.72] as [number, number, number],
      },
      {
        from: [side * 0.3, 0.58, -0.74] as [number, number, number],
        to: [side * 0.24, 0.42, -0.9] as [number, number, number],
      },
      // Steering tie rod.
      {
        from: [side * 0.2, 0.34, -1.0] as [number, number, number],
        to: [side * (WHEEL_X - 0.08), 0.3, WHEEL_Z + 0.02] as [number, number, number],
      },
    ];
    return [...build(-1), ...build(1)];
  }, []);

  return (
    <group>
      {arms.map((arm, index) => (
        <Tube key={index} from={arm.from} to={arm.to} radius={0.0085} color="#4a545d" />
      ))}

      {[-1, 1].map((side) => (
        <group key={side} position={[side * WHEEL_X, WHEEL_RADIUS, WHEEL_Z]}>
          {/* Upright. */}
          <mesh>
            <boxGeometry args={[0.07, 0.2, 0.1]} />
            <meshStandardMaterial color="#5a646d" metalness={0.8} roughness={0.35} />
          </mesh>
          <group ref={side < 0 ? left : right}>
            <mesh rotation-z={Math.PI / 2}>
              <cylinderGeometry args={[WHEEL_RADIUS, WHEEL_RADIUS, 0.19, 24]} />
              <meshStandardMaterial color="#0b0d0f" roughness={0.92} metalness={0.05} />
            </mesh>
            <mesh rotation-z={Math.PI / 2}>
              <cylinderGeometry args={[0.135, 0.135, 0.2, 18]} />
              <meshStandardMaterial color="#39424a" metalness={0.9} roughness={0.3} />
            </mesh>
            {/* Three spokes, so rotation is legible. */}
            {[0, 1, 2].map((spoke) => (
              <mesh key={spoke} rotation-x={(spoke * Math.PI * 2) / 3}>
                <boxGeometry args={[0.21, 0.02, 0.05]} />
                <meshStandardMaterial color="#66727c" metalness={0.85} roughness={0.3} />
              </mesh>
            ))}
          </group>
        </group>
      ))}
    </group>
  );
}
