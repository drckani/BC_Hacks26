import * as THREE from "three";
import type { TrackPoint, TrackZone } from "@shared/contracts";
import { useMemo } from "react";

const ASPHALT = "#3b434a";
const GRASS = "#16281c";
const EDGE = "#c9d4da";
const KERB_RED = "#c8393d";

/**
 * Static circuit meshes. Built once per track: the world moves under the car,
 * so nothing here is rebuilt during playback.
 */
export function Circuit({ points, zones }: { points: TrackPoint[]; zones: TrackZone[] }) {
  const flat = useMemo(() => points.map((point) => ({ x: point.xM, z: point.zM })), [points]);

  const ribbon = useMemo(() => buildRibbon(flat, 0, 7.2, 0.02), [flat]);
  const leftEdge = useMemo(() => buildRibbon(flat, 3.35, 0.16, 0.03), [flat]);
  const rightEdge = useMemo(() => buildRibbon(flat, -3.35, 0.16, 0.03), [flat]);

  const markers = useMemo(() => buildMarkers(flat, zones), [flat, zones]);

  return (
    <group>
      <mesh rotation-x={-Math.PI / 2} position={[0, -0.03, 0]} receiveShadow>
        <planeGeometry args={[900, 900]} />
        <meshStandardMaterial color={GRASS} roughness={1} metalness={0} />
      </mesh>

      <mesh geometry={ribbon}>
        <meshStandardMaterial color={ASPHALT} roughness={0.92} metalness={0.04} />
      </mesh>
      <mesh geometry={leftEdge}>
        <meshStandardMaterial color={EDGE} roughness={0.7} metalness={0} />
      </mesh>
      <mesh geometry={rightEdge}>
        <meshStandardMaterial color={EDGE} roughness={0.7} metalness={0} />
      </mesh>

      {/* Start / finish line. */}
      {flat.length > 2 && (
        <mesh position={[flat[0].x, 0.035, flat[0].z]} rotation-y={headingAt(flat, 0)}>
          <boxGeometry args={[7.0, 0.01, 0.5]} />
          <meshStandardMaterial color="#e9eef1" roughness={0.6} />
        </mesh>
      )}

      {markers.map((marker, index) => (
        <group key={index} position={[marker.x, 0, marker.z]} rotation-y={marker.yaw}>
          <mesh position={[0, 0.55, 0]}>
            <boxGeometry args={[1.5, 0.55, 0.04]} />
            <meshStandardMaterial color={KERB_RED} emissive={KERB_RED} emissiveIntensity={0.35} />
          </mesh>
          <mesh position={[0, 0.2, 0]}>
            <boxGeometry args={[0.06, 0.4, 0.06]} />
            <meshStandardMaterial color="#8d969c" />
          </mesh>
          {[-2.4, 2.4].map((offset) => (
            <mesh key={offset} position={[offset, 0.16, 0.4]}>
              <coneGeometry args={[0.12, 0.32, 10]} />
              <meshStandardMaterial color="#f4a63a" roughness={0.6} />
            </mesh>
          ))}
        </group>
      ))}
    </group>
  );
}

function headingAt(points: { x: number; z: number }[], index: number): number {
  const a = points[index];
  const b = points[(index + 1) % points.length];
  return Math.PI - Math.atan2(b.x - a.x, b.z - a.z);
}

function buildRibbon(
  points: { x: number; z: number }[],
  lateralOffset: number,
  width: number,
  height: number,
): THREE.BufferGeometry {
  const half = width / 2;
  const positions: number[] = [];
  const indices: number[] = [];
  const count = points.length;
  for (let index = 0; index < count; index += 1) {
    const previous = points[(index - 1 + count) % count];
    const next = points[(index + 1) % count];
    const dx = next.x - previous.x;
    const dz = next.z - previous.z;
    const length = Math.hypot(dx, dz) || 1;
    const nx = -dz / length;
    const nz = dx / length;
    const point = points[index];
    const cx = point.x + nx * lateralOffset;
    const cz = point.z + nz * lateralOffset;
    positions.push(cx + nx * half, height, cz + nz * half);
    positions.push(cx - nx * half, height, cz - nz * half);
    if (index > 0) {
      const a = (index - 1) * 2;
      const b = a + 1;
      const c = index * 2;
      const d = c + 1;
      // Counter-clockwise from above so the surface faces the sky.
      indices.push(a, c, b, b, c, d);
    }
  }
  // The loop is left open by one quad: closing it across the seam folds the
  // strip and renders as a black wedge on the start line.

  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
  geometry.setIndex(indices);
  geometry.computeVertexNormals();
  return geometry;
}

function buildMarkers(points: { x: number; z: number }[], zones: TrackZone[]) {
  return zones.map((zone) => {
    const index = Math.min(points.length - 1, Math.max(0, Math.round(zone.startM)));
    const point = points[index];
    const next = points[(index + 4) % points.length];
    const dx = next.x - point.x;
    const dz = next.z - point.z;
    const length = Math.hypot(dx, dz) || 1;
    return {
      x: point.x + (-dz / length) * 4.6,
      z: point.z + (dx / length) * 4.6,
      yaw: Math.PI - Math.atan2(dx, dz) + Math.PI / 2,
    };
  });
}
