import { memo, useMemo, useRef } from "react";
import * as THREE from "three";
import { useFrame } from "@react-three/fiber";
import type { ReplayFrame } from "@shared/contracts";

/**
 * Formula SAE chassis and front axle, modelled to the class's proportions.
 *
 * The reference is a 1.6 m wheelbase single-seater on 18-inch (457 mm) slicks
 * running a 1.20 m front track: the driver sits low with the tops of the front
 * tyres and the pushrod rockers in view, the nose and front wing fill the gap
 * between them, and the cockpit side walls come up to the driver's elbows.
 * Nothing here is Formula 1 sized - a 2 m wide car would put the wheels outside
 * the camera frustum entirely.
 */

const CARBON = "#39414a";
const CARBON_DARK = "#262c33";
const CARBON_LIGHT = "#48525c";
const TRIM_WHITE = "#e9ece9";
const TRIM_YELLOW = "#e7b52c";
const RUBBER = "#3c4044";
const METAL = "#a7b0b8";
const DARK_METAL = "#6a747d";

const WHEEL_RADIUS_M = 0.228;
const WHEEL_WIDTH_M = 0.2;
const TRACK_HALF_M = 0.68;
const FRONT_AXLE_Z = -0.98;

export const Chassis = memo(function Chassis() {
  const wishbones = useMemo(() => buildWishbones(), []);

  return (
    <group>
      {/* Floor pan. */}
      <mesh position={[0, 0.055, -0.25]}>
        <boxGeometry args={[0.7, 0.03, 1.9]} />
        <meshStandardMaterial color={CARBON_DARK} roughness={0.85} metalness={0.12} />
      </mesh>

      {/* Cockpit side walls: they define the aperture the driver looks through. */}
      {[-1, 1].map((side) => (
        <group key={side}>
          <mesh position={[side * 0.335, 0.22, 0.04]} rotation-z={side * -0.06}>
            <boxGeometry args={[0.032, 0.33, 1.0]} />
            <meshStandardMaterial color={CARBON} roughness={0.38} metalness={0.42} />
          </mesh>
          {/* Livery: white pinstripe over a yellow band, as on the reference car. */}
          <mesh position={[side * 0.352, 0.377, 0.04]} rotation-z={side * -0.06}>
            <boxGeometry args={[0.006, 0.012, 1.0]} />
            <meshStandardMaterial color={TRIM_WHITE} roughness={0.35} metalness={0.2} />
          </mesh>
          <mesh position={[side * 0.35, 0.357, 0.04]} rotation-z={side * -0.06}>
            <boxGeometry args={[0.007, 0.03, 1.0]} />
            <meshStandardMaterial color={TRIM_YELLOW} roughness={0.4} metalness={0.2} />
          </mesh>
          {/* Shoulder rail. */}
          <mesh position={[side * 0.348, 0.368, 0.36]}>
            <boxGeometry args={[0.05, 0.028, 0.3]} />
            <meshStandardMaterial color={CARBON_LIGHT} roughness={0.5} metalness={0.3} />
          </mesh>
        </group>
      ))}

      {/* Sidepods between the cockpit and the front axle. Kept below the
          driver's line of sight so the front tyres stay visible. */}
      {[-1, 1].map((side) => (
        <mesh key={`sidepod-${side}`} position={[side * 0.265, 0.19, -0.62]}>
          <boxGeometry args={[0.15, 0.28, 0.66]} />
          <meshStandardMaterial color={CARBON} roughness={0.45} metalness={0.35} />
        </mesh>
      ))}

      {/* Firewall / dashboard bulkhead ahead of the wheel. */}
      <mesh position={[0, 0.2, -0.62]}>
        <boxGeometry args={[0.62, 0.3, 0.03]} />
        <meshStandardMaterial color={CARBON_DARK} roughness={0.6} metalness={0.2} />
      </mesh>
      <mesh position={[0, 0.36, -0.62]}>
        <boxGeometry args={[0.34, 0.02, 0.16]} />
        <meshStandardMaterial color={CARBON_LIGHT} roughness={0.45} metalness={0.35} />
      </mesh>

      {/* Nose cone: tapers away between the front wheels. */}
      <mesh position={[0, 0.24, -1.16]} rotation-x={-Math.PI / 2}>
        <cylinderGeometry args={[0.09, 0.22, 0.8, 20]} />
        <meshStandardMaterial color={CARBON} roughness={0.35} metalness={0.45} />
      </mesh>
      {/* Nose top deck: the one part of the car the driver looks straight over,
          so it is wide and high enough to read like the reference car. */}
      <mesh position={[0, 0.475, -0.98]} rotation-x={-0.1}>
        <boxGeometry args={[0.46, 0.05, 0.62]} />
        <meshStandardMaterial color={CARBON} roughness={0.34} metalness={0.42} />
      </mesh>
      <mesh position={[0, 0.504, -0.99]} rotation-x={-0.1}>
        <boxGeometry args={[0.17, 0.008, 0.4]} />
        <meshStandardMaterial color="#e9ebe6" roughness={0.42} metalness={0.15} />
      </mesh>
      {/* Livery: white panel with red flashes running down the nose, as on the
          reference car. Team colour, not data. */}
      {[-1, 1].map((side) => (
        <mesh key={`stripe-${side}`} position={[side * 0.135, 0.506, -0.98]} rotation-x={-0.1}>
          <boxGeometry args={[0.022, 0.008, 0.46]} />
          <meshStandardMaterial color="#c8322f" roughness={0.45} metalness={0.1} />
        </mesh>
      ))}
      {/* Front wing and end plates. */}
      <mesh position={[0, 0.16, -1.44]}>
        <boxGeometry args={[1.02, 0.03, 0.3]} />
        <meshStandardMaterial color={CARBON} roughness={0.35} metalness={0.4} />
      </mesh>
      {[-1, 1].map((side) => (
        <mesh key={`endplate-${side}`} position={[side * 0.53, 0.2, -1.44]}>
          <boxGeometry args={[0.014, 0.16, 0.34]} />
          <meshStandardMaterial color={CARBON_LIGHT} roughness={0.4} metalness={0.35} />
        </mesh>
      ))}

      {/* Seat, headrest, harness. */}
      <mesh position={[0, 0.42, 0.36]} rotation-x={0.16}>
        <boxGeometry args={[0.42, 0.6, 0.1]} />
        <meshStandardMaterial color="#242a30" roughness={0.95} />
      </mesh>
      <mesh position={[0, 0.66, 0.42]}>
        <boxGeometry args={[0.32, 0.16, 0.12]} />
        <meshStandardMaterial color="#191d22" roughness={0.9} />
      </mesh>
      {[-1, 1].map((side) => (
        <mesh
          key={`harness-${side}`}
          position={[side * 0.1, 0.52, 0.2]}
          rotation-x={0.42}
          rotation-z={side * 0.12}
        >
          <boxGeometry args={[0.055, 0.44, 0.012]} />
          <meshStandardMaterial color="#22272d" roughness={0.95} />
        </mesh>
      ))}

      {/* Mirrors on the cockpit sides (no halo in FSAE). */}
      {[-1, 1].map((side) => (
        <group key={`mirror-${side}`} position={[side * 0.36, 0.66, -0.46]} rotation-y={side * 0.42}>
          <mesh position={[0, -0.04, 0]} rotation-z={side * 0.14}>
            <cylinderGeometry args={[0.006, 0.006, 0.09, 8]} />
            <meshStandardMaterial color={DARK_METAL} metalness={0.8} roughness={0.35} />
          </mesh>
          <mesh position={[0, 0.012, 0]}>
            <boxGeometry args={[0.085, 0.05, 0.02]} />
            <meshStandardMaterial color="#12161a" roughness={0.5} metalness={0.4} />
          </mesh>
          <mesh position={[0, 0.012, 0.0115]}>
            <planeGeometry args={[0.076, 0.04]} />
            <meshStandardMaterial color="#93a4ae" metalness={1} roughness={0.04} />
          </mesh>
        </group>
      ))}

      {/* Steering column and its support. */}
      <mesh position={[0, 0.6, -0.46]} rotation-x={1.16}>
        <cylinderGeometry args={[0.012, 0.012, 0.28, 10]} />
        <meshStandardMaterial color={METAL} metalness={0.9} roughness={0.25} />
      </mesh>

      {/* Front suspension: double wishbones with pushrods, both sides. */}
      {wishbones.map((arm, index) => (
        <mesh key={index} position={arm.midpoint} quaternion={arm.quaternion}>
          <cylinderGeometry args={[arm.radius, arm.radius, arm.length, 7]} />
          <meshStandardMaterial color={DARK_METAL} metalness={0.85} roughness={0.32} />
        </mesh>
      ))}
      {[-1, 1].map((side) => (
        <group key={`rocker-${side}`} position={[side * 0.22, 0.44, -0.82]}>
          <mesh rotation-z={side * 0.3}>
            <boxGeometry args={[0.09, 0.028, 0.05]} />
            <meshStandardMaterial color={METAL} metalness={0.85} roughness={0.3} />
          </mesh>
        </group>
      ))}
      {[-1, 1].map((side) => (
        <group key={`damper-${side}`} position={[side * 0.3, 0.36, -0.83]} rotation={[0.42, 0, side * 0.5]}>
          <mesh>
            <cylinderGeometry args={[0.028, 0.028, 0.19, 12]} />
            <meshStandardMaterial color="#c8a137" metalness={0.9} roughness={0.28} />
          </mesh>
          <mesh position={[0, 0.11, 0]}>
            <cylinderGeometry args={[0.011, 0.011, 0.12, 10]} />
            <meshStandardMaterial color={METAL} metalness={0.95} roughness={0.2} />
          </mesh>
        </group>
      ))}
    </group>
  );
});

function buildWishbones() {
  const build = (side: number) => {
    const uprightX = side * (TRACK_HALF_M - 0.08);
    const points: Array<[[number, number, number], [number, number, number], number]> = [
      [[side * 0.2, 0.2, -0.7], [uprightX, 0.17, FRONT_AXLE_Z], 0.011],
      [[side * 0.2, 0.38, -0.7], [uprightX, 0.34, FRONT_AXLE_Z], 0.01],
      [[side * 0.2, 0.2, -0.9], [uprightX, 0.17, FRONT_AXLE_Z], 0.011],
      [[side * 0.2, 0.38, -0.9], [uprightX, 0.34, FRONT_AXLE_Z], 0.01],
      // Pushrod from the lower outboard joint up to the rocker.
      [[uprightX - side * 0.03, 0.18, FRONT_AXLE_Z], [side * 0.23, 0.44, -0.82], 0.009],
      // Track rod.
      [[side * 0.21, 0.29, -0.78], [uprightX - side * 0.02, 0.29, FRONT_AXLE_Z + 0.06], 0.008],
    ];
    return points.map(([from, to, radius]) => {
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
        radius,
      };
    });
  };
  return [...build(-1), ...build(1)];
}

interface FrontAxleProps {
  frames: ReplayFrame[];
  positionRef: React.MutableRefObject<number>;
}

/**
 * Front wheels. Speed is read from the replay position inside the frame loop, so
 * the wheel keeps spinning at 60 FPS even though props only change at 10 Hz.
 */
export const FrontAxle = memo(function FrontAxle({ frames, positionRef }: FrontAxleProps) {
  const left = useRef<THREE.Group>(null);
  const right = useRef<THREE.Group>(null);
  const spin = useRef(0);
  const last = useRef<number | null>(null);

  useFrame((state) => {
    const elapsed = state.clock.elapsedTime;
    const delta = last.current === null ? 0 : Math.min(0.05, elapsed - last.current);
    last.current = elapsed;
    const index = Math.max(0, Math.min(frames.length - 1, Math.round(positionRef.current)));
    const speed = frames[index]?.speedKmh ?? 0;
    spin.current += ((speed / 3.6) / WHEEL_RADIUS_M) * delta;
    if (left.current) left.current.rotation.x = -spin.current;
    if (right.current) right.current.rotation.x = -spin.current;
  });

  return (
    <group>
      {[-1, 1].map((side) => (
        <group key={side} position={[side * TRACK_HALF_M, WHEEL_RADIUS_M, FRONT_AXLE_Z]}>
          {/* Upright. */}
          <mesh>
            <boxGeometry args={[0.06, 0.17, 0.09]} />
            <meshStandardMaterial color={DARK_METAL} metalness={0.85} roughness={0.3} />
          </mesh>
          <group ref={side < 0 ? left : right}>
            <mesh rotation-z={Math.PI / 2}>
              <cylinderGeometry args={[WHEEL_RADIUS_M, WHEEL_RADIUS_M, WHEEL_WIDTH_M, 30]} />
              <meshStandardMaterial color={RUBBER} roughness={0.92} metalness={0.03} />
            </mesh>
            <mesh rotation-z={Math.PI / 2}>
              <cylinderGeometry args={[0.142, 0.142, WHEEL_WIDTH_M + 0.004, 22]} />
              <meshStandardMaterial color="#3a4248" metalness={0.88} roughness={0.3} />
            </mesh>
            {[0, 1, 2].map((spoke) => (
              <mesh key={spoke} rotation-x={(spoke * Math.PI) / 3}>
                <boxGeometry args={[WHEEL_WIDTH_M + 0.01, 0.03, 0.05]} />
                <meshStandardMaterial color="#5c666d" metalness={0.85} roughness={0.32} />
              </mesh>
            ))}
            <mesh rotation-z={Math.PI / 2} position={[0, 0, 0]}>
              <cylinderGeometry args={[0.045, 0.045, WHEEL_WIDTH_M + 0.02, 12]} />
              <meshStandardMaterial color={METAL} metalness={0.9} roughness={0.25} />
            </mesh>
          </group>
        </group>
      ))}
    </group>
  );
});
