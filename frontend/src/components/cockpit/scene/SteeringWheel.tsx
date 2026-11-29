import { useEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { useFrame } from "@react-three/fiber";
import type { ReplayFrame } from "@shared/contracts";
import { createDash, createDial, createStrip, type DriverMode } from "./dashTexture";
import { clamp } from "@/lib/format";

/**
 * The wheel from the reference photograph: a flat-bottomed carbon face plate
 * with two oval cut-outs, suede grips and shoulders, a shift-light strip over
 * the display, the driver's display in the middle, a yellow cue lamp above the
 * red button on the left, PIT and RADIO on the right, and numbered REGEN and
 * MAP rotaries underneath.
 *
 * The cue lamp is that yellow LED and nothing else: it blinks when the lift
 * point arrives and goes out the instant the brakes are used.
 *
 * No hands: they cost draw calls and sat exactly where the driver needs to
 * read the road.
 */

const CARBON = "#22282d";
const CARBON_EDGE = "#2f373d";
const SUEDE = "#1d1e21";
const TRIM = "#3a4349";

const WHEELBASE_M = 1.6;
const STEER_RATIO = 3.4;
const MAX_STEER_RAD = 0.6;

const LAMP_ON = new THREE.Color("#ffc21f");
const LAMP_OFF = new THREE.Color("#2a2412");

/** Strategy mode as the driver sees it, from the strategy's own verdict. */
function driverMode(frame: ReplayFrame): DriverMode {
  if (frame.mode === "ENERGY_CRITICAL" || frame.finishVerdict === "CRITICAL") return "RECOVER";
  if (frame.drivePhase === "LIFT") return "LIFT";
  if (frame.saveRequired || frame.mode === "LIFT_COAST") return "SAVE";
  return "PUSH";
}

/** Face plate outline: flat bottom, rounded shoulders, two oval cut-outs. */
function buildPlate(): THREE.ExtrudeGeometry {
  const shape = new THREE.Shape();
  shape.moveTo(-0.15, 0.05);
  shape.lineTo(-0.15, -0.096);
  shape.lineTo(-0.104, -0.125);
  shape.lineTo(0.104, -0.125);
  shape.lineTo(0.15, -0.096);
  shape.lineTo(0.15, 0.05);
  shape.quadraticCurveTo(0.15, 0.125, 0.082, 0.125);
  shape.lineTo(-0.082, 0.125);
  shape.quadraticCurveTo(-0.15, 0.125, -0.15, 0.05);

  for (const side of [-1, 1]) {
    const hole = new THREE.Path();
    hole.absellipse(side * 0.104, 0.0, 0.033, 0.058, 0, Math.PI * 2, true, 0);
    shape.holes.push(hole);
  }

  const geometry = new THREE.ExtrudeGeometry(shape, {
    depth: 0.013,
    bevelEnabled: true,
    bevelThickness: 0.0018,
    bevelSize: 0.0018,
    bevelSegments: 2,
    curveSegments: 18,
  });
  geometry.translate(0, 0, -0.0065);
  geometry.computeVertexNormals();
  return geometry;
}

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
  const dash = useMemo(() => createDash(), []);
  const strip = useMemo(() => createStrip(), []);
  const regenDial = useMemo(() => createDial(4, "#4a9fe0", "REGEN"), []);
  const mapDial = useMemo(() => createDial(5, "#e04a4a", "MAP"), []);
  const plate = useMemo(buildPlate, []);
  const steer = useRef({ angle: 0, velocity: 0 });
  const lighting = useRef({ on: false, since: 0 });

  const lifting = frame.drivePhase === "LIFT";
  const mode = driverMode(frame);
  const batteryWarning =
    frame.mode === "ENERGY_CRITICAL" || frame.finishVerdict === "CRITICAL";
  // Nothing worth showing in this car: leave the cell blank rather than fake a ratio.
  const gear = "";
  const distToLiftM = lifting ? 0 : Math.max(0, frame.distToLiftPointM);
  const distToBrakeM = Math.max(0, frame.distToNextBrakeM);

  useEffect(() => {
    dash.draw({
      speedKmh: frame.speedKmh,
      lapLabel,
      gear,
      mode,
      distToLiftM,
      distToBrakeM,
      batteryWarning,
      lifting,
    });
    // Shift lights track the same speed the display shows.
    strip.draw(Math.round(clamp(frame.speedKmh / 95, 0, 1) * 8));
  }, [dash, strip, frame.speedKmh, lapLabel, mode, distToLiftM, distToBrakeM, batteryWarning, lifting, gear]);

  useEffect(
    () => () => {
      dash.texture.dispose();
      strip.texture.dispose();
      regenDial.texture.dispose();
      mapDial.texture.dispose();
      plate.dispose();
    },
    [dash, strip, regenDial, mapDial, plate],
  );

  useFrame((state, delta) => {
    const dt = Math.min(delta, 0.05);
    const elapsed = state.clock.elapsedTime;

    // Cue lamp: one blink burst the moment the lift point arrives, then steady
    // until the brakes are used. Never before the point, never repeated.
    if (lifting && !lighting.current.on) {
      lighting.current.on = true;
      lighting.current.since = elapsed;
    } else if (!lifting && lighting.current.on) {
      lighting.current.on = false;
    }
    if (lamp.current) {
      if (!lifting) {
        lamp.current.color.copy(LAMP_OFF);
        lamp.current.emissive.copy(LAMP_OFF);
        lamp.current.emissiveIntensity = 0;
      } else {
        const age = elapsed - lighting.current.since;
        const blinking = age < 0.8;
        const bright = blinking ? Math.floor(age / 0.11) % 2 === 0 : true;
        lamp.current.color.copy(LAMP_ON);
        lamp.current.emissive.copy(LAMP_ON);
        lamp.current.emissiveIntensity = bright ? 4.2 : 0.15;
      }
    }

    if (wheel.current) {
      const target = clamp(
        Math.atan(WHEELBASE_M * curvature) * STEER_RATIO,
        -MAX_STEER_RAD,
        MAX_STEER_RAD,
      );
      const stiffness = 58;
      const damping = 13;
      const acceleration = (target - steer.current.angle) * stiffness - steer.current.velocity * damping;
      steer.current.velocity += acceleration * dt;
      steer.current.angle += steer.current.velocity * dt;
      const tremor = Math.sin(elapsed * 23) * 0.0015 * clamp(frame.speedKmh / 90, 0, 1);
      wheel.current.rotation.z = steer.current.angle + tremor;
    }
  });

  return (
    <group position={[0, 0.595, -0.185]} rotation-x={-0.56} scale={1.06}>
      <group ref={wheel}>
        {/* Carbon face plate. */}
        <mesh geometry={plate}>
          <meshStandardMaterial color={CARBON} roughness={0.42} metalness={0.36} />
        </mesh>

        {/* Suede grips and shoulders. */}
        {[-1, 1].map((side) => (
          <group key={`grip-${side}`}>
            <mesh position={[side * 0.166, -0.008, 0]} rotation-z={side * 0.04}>
              <capsuleGeometry args={[0.027, 0.15, 8, 18]} />
              <meshStandardMaterial color={SUEDE} roughness={0.99} metalness={0} />
            </mesh>
            <mesh position={[side * 0.126, 0.098, 0]} rotation-z={side * 0.9}>
              <capsuleGeometry args={[0.022, 0.075, 6, 14]} />
              <meshStandardMaterial color={SUEDE} roughness={0.99} metalness={0} />
            </mesh>
          </group>
        ))}

        {/* Display bezel and screen. */}
        <mesh position={[0, 0.012, 0.008]}>
          <boxGeometry args={[0.156, 0.1, 0.008]} />
          <meshStandardMaterial color={CARBON_EDGE} roughness={0.5} metalness={0.3} />
        </mesh>
        <mesh position={[0, 0.012, 0.0126]}>
          <planeGeometry args={[0.143, 0.0895]} />
          <meshBasicMaterial map={dash.texture} toneMapped={false} />
        </mesh>

        {/* Shift lights. */}
        <mesh position={[0, 0.083, 0.0126]}>
          <planeGeometry args={[0.108, 0.0185]} />
          <meshBasicMaterial map={strip.texture} transparent toneMapped={false} />
        </mesh>

        {/* Cue lamp, above the red button on the left. */}
        <group position={[-0.098, 0.056, 0.0138]}>
          <mesh position={[0, 0, -0.004]}>
            <boxGeometry args={[0.028, 0.02, 0.006]} />
            <meshStandardMaterial color="#0a0d10" roughness={0.85} />
          </mesh>
          <mesh>
            <sphereGeometry args={[0.0074, 14, 14]} />
            <meshStandardMaterial
              ref={lamp}
              color={LAMP_OFF}
              emissive={LAMP_OFF}
              emissiveIntensity={0}
              toneMapped={false}
              roughness={0.28}
            />
          </mesh>
        </group>

        {/* Red button under it. */}
        <mesh position={[-0.098, 0.008, 0.012]} rotation-x={Math.PI / 2}>
          <cylinderGeometry args={[0.0125, 0.0125, 0.01, 18]} />
          <meshStandardMaterial color="#c0272d" roughness={0.45} metalness={0.15} />
        </mesh>

        {/* PIT (yellow) and RADIO (white) on the right. */}
        <mesh position={[0.098, 0.056, 0.012]} rotation-x={Math.PI / 2}>
          <cylinderGeometry args={[0.0125, 0.0125, 0.01, 18]} />
          <meshStandardMaterial color="#e7c020" roughness={0.45} metalness={0.15} />
        </mesh>
        <mesh position={[0.098, 0.008, 0.012]} rotation-x={Math.PI / 2}>
          <cylinderGeometry args={[0.0125, 0.0125, 0.01, 18]} />
          <meshStandardMaterial color="#d8dde0" roughness={0.45} metalness={0.15} />
        </mesh>

        {/* REGEN and MAP rotaries with their printed scales. */}
        {[
          { x: -0.062, dial: regenDial },
          { x: 0.062, dial: mapDial },
        ].map(({ x, dial }) => (
          <group key={x} position={[x, -0.058, 0.0126]}>
            <mesh>
              <planeGeometry args={[0.082, 0.082]} />
              <meshBasicMaterial map={dial.texture} transparent toneMapped={false} />
            </mesh>
            <mesh position={[0, 0.008, 0.006]} rotation-x={Math.PI / 2}>
              <cylinderGeometry args={[0.0155, 0.0165, 0.018, 16]} />
              <meshStandardMaterial color="#15191d" roughness={0.55} metalness={0.35} />
            </mesh>
            <mesh position={[0, 0.008, 0.0165]}>
              <boxGeometry args={[0.0034, 0.011, 0.002]} />
              <meshStandardMaterial color="#eef2f4" emissive="#eef2f4" emissiveIntensity={0.2} />
            </mesh>
          </group>
        ))}

        {/* Fasteners. */}
        {[
          [-0.128, 0.096],
          [0.128, 0.096],
          [-0.128, -0.1],
          [0.128, -0.1],
        ].map(([x, y]) => (
          <mesh key={`${x}:${y}`} position={[x, y, 0.0072]} rotation-x={Math.PI / 2}>
            <cylinderGeometry args={[0.0042, 0.0042, 0.004, 10]} />
            <meshStandardMaterial color={TRIM} roughness={0.35} metalness={0.75} />
          </mesh>
        ))}
      </group>
    </group>
  );
}
