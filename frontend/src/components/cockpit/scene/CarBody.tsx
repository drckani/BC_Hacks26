import { useMemo, useRef } from "react";
import * as THREE from "three";
import { useFrame } from "@react-three/fiber";
import type { ReplayFrame } from "@shared/contracts";

const CARBON = "#15191d";
const CARBON_LIGHT = "#1d2329";
const TRIM_WHITE = "#eef2f4";
const TRIM_YELLOW = "#f0b429";
const RUBBER = "#0c0e10";

/**
 * Carbon monocoque cockpit, modelled from the reference car: high side walls
 * with white and yellow trim running forward, a bulkhead and nose ahead of the
 * driver's feet, a headrest and harness behind, and a stalk-mounted dash.
 *
 * The proportions are Formula SAE (0.6-0.7 m cockpit opening, 16-inch wheels),
 * not Formula 1.
 */
export function Chassis() {
  return (
    <group>
      {/* Floor and outer tub. */}
      <mesh position={[0, 0.08, -0.34]}>
        <boxGeometry args={[0.62, 0.05, 1.65]} />
        <meshStandardMaterial color="#0b0e10" roughness={0.8} metalness={0.1} />
      </mesh>

      {/* Carbon side walls, flared outward toward the top. */}
      {[-1, 1].map((side) => (
        <group key={side} rotation-z={side * -0.075}>
          <mesh position={[side * 0.285, 0.34, -0.2]}>
            <boxGeometry args={[0.035, 0.47, 1.32]} />
            <meshStandardMaterial color={CARBON} roughness={0.42} metalness={0.35} />
          </mesh>
          {/* Top edge: white pinstripe over the yellow accent band. */}
          <mesh position={[side * 0.301, 0.568, -0.2]}>
            <boxGeometry args={[0.006, 0.007, 1.32]} />
            <meshStandardMaterial color={TRIM_WHITE} roughness={0.4} metalness={0.2} />
          </mesh>
          <mesh position={[side * 0.299, 0.552, -0.2]}>
            <boxGeometry args={[0.006, 0.018, 1.32]} />
            <meshStandardMaterial color={TRIM_YELLOW} roughness={0.45} metalness={0.2} />
          </mesh>
          {/* Lower chassis rail. */}
          <mesh position={[side * 0.3, 0.16, -0.2]}>
            <boxGeometry args={[0.03, 0.1, 1.32]} />
            <meshStandardMaterial color={CARBON_LIGHT} roughness={0.5} metalness={0.3} />
          </mesh>
        </group>
      ))}

      {/* Front bulkhead: low enough that the nose and track are visible over
          it, as on a real FSAE car where the driver sees the front wheels. */}
      <mesh position={[0, 0.34, -0.88]}>
        <boxGeometry args={[0.62, 0.38, 0.05]} />
        <meshStandardMaterial color={CARBON} roughness={0.45} metalness={0.3} />
      </mesh>
      <mesh position={[0, 0.5, -0.86]}>
        <boxGeometry args={[0.34, 0.08, 0.06]} />
        <meshStandardMaterial color={CARBON_LIGHT} roughness={0.4} metalness={0.35} />
      </mesh>

      {/* Nose cone and front cover. */}
      <mesh position={[0, 0.3, -1.34]} rotation-x={-Math.PI / 2}>
        <cylinderGeometry args={[0.06, 0.24, 0.9, 16]} />
        <meshStandardMaterial color={CARBON_LIGHT} roughness={0.4} metalness={0.3} />
      </mesh>
      <mesh position={[0, 0.44, -1.2]} rotation-x={0.04}>
        <boxGeometry args={[0.36, 0.02, 0.66]} />
        <meshStandardMaterial color={CARBON} roughness={0.35} metalness={0.4} />
      </mesh>

      {/* Seat, headrest and harness. */}
      <mesh position={[0, 0.44, 0.31]} rotation-x={0.2}>
        <boxGeometry args={[0.42, 0.55, 0.16]} />
        <meshStandardMaterial color="#0c0f12" roughness={0.95} />
      </mesh>
      <mesh position={[0, 0.62, 0.42]}>
        <boxGeometry args={[0.3, 0.18, 0.1]} />
        <meshStandardMaterial color="#101417" roughness={0.9} />
      </mesh>
      {[-1, 1].map((side) => (
        <mesh key={side} position={[side * 0.09, 0.52, 0.16]} rotation-x={0.5} rotation-z={side * 0.16}>
          <boxGeometry args={[0.055, 0.4, 0.016]} />
          <meshStandardMaterial color="#1a1f24" roughness={0.95} />
        </mesh>
      ))}

      {/* Wing mirrors: FSAE cars run them on the cockpit sides, not a halo. */}
      {[-1, 1].map((side) => (
        <group key={`mirror-${side}`} position={[side * 0.33, 0.71, -0.42]} rotation-y={side * 0.5}>
          <mesh position={[0, -0.05, 0]} rotation-z={side * 0.16}>
            <cylinderGeometry args={[0.006, 0.006, 0.1, 8]} />
            <meshStandardMaterial color="#20262b" metalness={0.8} roughness={0.35} />
          </mesh>
          <mesh position={[0, 0.005, 0]}>
            <boxGeometry args={[0.105, 0.062, 0.022]} />
            <meshStandardMaterial color="#0f1418" roughness={0.5} metalness={0.4} />
          </mesh>
          <mesh position={[0, 0.005, 0.0125]}>
            <planeGeometry args={[0.095, 0.052]} />
            <meshStandardMaterial color="#8299a8" metalness={1} roughness={0.03} />
          </mesh>
        </group>
      ))}

      {/* Steering column with rose joint. */}
      <mesh position={[0, 0.5, -0.53]} rotation-x={0.72}>
        <cylinderGeometry args={[0.013, 0.013, 0.3, 10]} />
        <meshStandardMaterial color="#585f66" metalness={0.9} roughness={0.3} />
      </mesh>
      <mesh position={[0, 0.43, -0.66]}>
        <sphereGeometry args={[0.024, 12, 10]} />
        <meshStandardMaterial color="#6c757d" metalness={0.9} roughness={0.3} />
      </mesh>
    </group>
  );
}

const WHEEL_RADIUS = 0.232;
const WHEEL_X = 0.64;
const WHEEL_Z = -1.08;

/** Outboard front suspension and slicks, visible either side of the tub. */
export function FrontAxle({ frame }: { frame: ReplayFrame }) {
  const left = useRef<THREE.Group>(null);
  const right = useRef<THREE.Group>(null);
  const spin = useRef(0);
  const lastTime = useRef<number | null>(null);

  useFrame((state) => {
    const elapsed = state.clock.elapsedTime;
    const delta = lastTime.current === null ? 0 : elapsed - lastTime.current;
    lastTime.current = elapsed;
    spin.current += ((frame.speedKmh / 3.6) / WHEEL_RADIUS) * delta;
    if (left.current) left.current.rotation.x = -spin.current;
    if (right.current) right.current.rotation.x = -spin.current;
  });

  const arms = useMemo(() => {
    const build = (side: number) => {
      const upright: [number, number, number] = [side * (WHEEL_X - 0.1), 0.24, WHEEL_Z];
      return [
        { from: [side * 0.24, 0.2, -0.82] as [number, number, number], to: [upright[0] - side * 0.04, 0.19, WHEEL_Z] as [number, number, number] },
        { from: [side * 0.24, 0.36, -0.84] as [number, number, number], to: [upright[0] - side * 0.04, 0.33, WHEEL_Z] as [number, number, number] },
        { from: [side * 0.24, 0.2, -0.82] as [number, number, number], to: [upright[0] - side * 0.04, 0.33, WHEEL_Z] as [number, number, number] },
        { from: [side * 0.24, 0.36, -0.84] as [number, number, number], to: [upright[0] - side * 0.04, 0.19, WHEEL_Z] as [number, number, number] },
        { from: [side * (WHEEL_X - 0.1), 0.26, WHEEL_Z] as [number, number, number], to: [side * 0.26, 0.5, -0.72] as [number, number, number] },
        { from: [side * 0.24, 0.3, -0.9] as [number, number, number], to: [side * (WHEEL_X - 0.09), 0.27, WHEEL_Z + 0.02] as [number, number, number] },
      ];
    };
    return [...build(-1), ...build(1)];
  }, []);

  return (
    <group>
      {arms.map((arm, index) => (
        <SuspensionTube key={index} from={arm.from} to={arm.to} />
      ))}

      {[-1, 1].map((side) => (
        <group key={side} position={[side * WHEEL_X, WHEEL_RADIUS, WHEEL_Z]}>
          <mesh>
            <boxGeometry args={[0.07, 0.19, 0.1]} />
            <meshStandardMaterial color="#4a545c" metalness={0.85} roughness={0.3} />
          </mesh>
          <group ref={side < 0 ? left : right}>
            <mesh rotation-z={Math.PI / 2}>
              <cylinderGeometry args={[WHEEL_RADIUS, WHEEL_RADIUS, 0.21, 28]} />
              <meshStandardMaterial color={RUBBER} roughness={0.95} metalness={0.02} />
            </mesh>
            <mesh rotation-z={Math.PI / 2}>
              <cylinderGeometry args={[0.14, 0.14, 0.215, 20]} />
              <meshStandardMaterial color="#2f373d" metalness={0.9} roughness={0.28} />
            </mesh>
            {[0, 1, 2, 3, 4].map((spoke) => (
              <mesh key={spoke} rotation-x={(spoke * Math.PI * 2) / 5}>
                <boxGeometry args={[0.215, 0.024, 0.05]} />
                <meshStandardMaterial color="#5b656e" metalness={0.85} roughness={0.3} />
              </mesh>
            ))}
          </group>
        </group>
      ))}
    </group>
  );
}

function SuspensionTube({ from, to }: { from: [number, number, number]; to: [number, number, number] }) {
  const transform = useMemo(() => {
    const start = new THREE.Vector3(...from);
    const end = new THREE.Vector3(...to);
    const direction = end.clone().sub(start);
    return {
      midpoint: start.clone().add(end).multiplyScalar(0.5),
      quaternion: new THREE.Quaternion().setFromUnitVectors(
        new THREE.Vector3(0, 1, 0),
        direction.clone().normalize(),
      ),
      length: direction.length(),
    };
  }, [from, to]);

  return (
    <mesh position={transform.midpoint} quaternion={transform.quaternion}>
      <cylinderGeometry args={[0.009, 0.009, transform.length, 8]} />
      <meshStandardMaterial color="#3f4850" metalness={0.85} roughness={0.35} />
    </mesh>
  );
}
