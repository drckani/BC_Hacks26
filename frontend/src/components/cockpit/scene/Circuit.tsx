import { useLayoutEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import type { TrackZone } from "@shared/contracts";
import { TrackPath } from "@/simulation/trackPath";

/**
 * Static circuit, built once from the smoothed path.
 *
 * Everything here is geometry that never changes during playback: the world
 * moves under the car, not the other way round, so this subtree is created once
 * and only ever transformed. Widths are Formula SAE: a 4.6 m wide autocross
 * course with 0.12 m painted edges, a half-metre kerb on the corner insides and
 * marker cones around every braking zone.
 */

const ROAD_WIDTH_M = 6.4;
const EDGE_WIDTH_M = 0.12;
const KERB_WIDTH_M = 0.5;
const KERB_GAP_M = 0.08;
const CONE_OFFSET_M = ROAD_WIDTH_M / 2 + 0.9;
const ASPHALT = "#4a4e50";
const GRASS = "#46603a";

function makeCanvas(size: number): [HTMLCanvasElement, CanvasRenderingContext2D] {
  const canvas = document.createElement("canvas");
  canvas.width = size;
  canvas.height = size;
  const context = canvas.getContext("2d");
  if (!context) throw new Error("2D canvas unavailable");
  return [canvas, context];
}

/** Coarse aggregate plus a few darker patches: asphalt at arm's length. */
function createAsphaltTexture(): THREE.CanvasTexture {
  const size = 256;
  const [canvas, context] = makeCanvas(size);
  context.fillStyle = ASPHALT;
  context.fillRect(0, 0, size, size);
  for (let index = 0; index < 9000; index += 1) {
    const value = 55 + Math.random() * 55;
    context.fillStyle = `rgba(${value},${value + 2},${value + 3},0.5)`;
    const radius = Math.random() < 0.85 ? 1 : 2;
    context.fillRect(Math.random() * size, Math.random() * size, radius, radius);
  }
  for (let patch = 0; patch < 12; patch += 1) {
    context.fillStyle = `rgba(38,40,42,${0.05 + Math.random() * 0.08})`;
    context.beginPath();
    context.ellipse(
      Math.random() * size,
      Math.random() * size,
      12 + Math.random() * 40,
      6 + Math.random() * 22,
      Math.random() * Math.PI,
      0,
      Math.PI * 2,
    );
    context.fill();
  }
  const texture = new THREE.CanvasTexture(canvas);
  texture.wrapS = THREE.RepeatWrapping;
  texture.wrapT = THREE.RepeatWrapping;
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.anisotropy = 4;
  texture.repeat.set(1, 1);
  return texture;
}

export function createGrassTexture(): THREE.CanvasTexture {
  const size = 256;
  const [canvas, context] = makeCanvas(size);
  context.fillStyle = GRASS;
  context.fillRect(0, 0, size, size);
  for (let index = 0; index < 26000; index += 1) {
    const shade = Math.random();
    context.fillStyle =
      shade < 0.5
        ? `rgba(58,84,46,${0.25 + Math.random() * 0.4})`
        : shade < 0.85
          ? `rgba(92,116,62,${0.2 + Math.random() * 0.35})`
          : `rgba(120,124,74,${0.15 + Math.random() * 0.3})`;
    context.fillRect(Math.random() * size, Math.random() * size, 1, 1 + Math.random() * 2);
  }
  const texture = new THREE.CanvasTexture(canvas);
  texture.wrapS = THREE.RepeatWrapping;
  texture.wrapT = THREE.RepeatWrapping;
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.repeat.set(220, 220);
  return texture;
}

function createKerbTexture(): THREE.CanvasTexture {
  const size = 64;
  const [canvas, context] = makeCanvas(size);
  context.fillStyle = "#e8e8e2";
  context.fillRect(0, 0, size, size);
  context.fillStyle = "#c8322f";
  context.fillRect(0, 0, size / 2, size);
  const texture = new THREE.CanvasTexture(canvas);
  texture.wrapS = THREE.RepeatWrapping;
  texture.wrapT = THREE.RepeatWrapping;
  texture.colorSpace = THREE.SRGBColorSpace;
  return texture;
}

interface RibbonOptions {
  offset: number;
  width: number;
  /** Height above the asphalt at each sample (metres). */
  height: number;
  /** Texture repeats per metre along the ribbon. */
  repeatPerMetre: number;
  mask?: boolean[];
}

/**
 * A strip that follows the centreline. Vertices are shared per sample and the
 * loop is closed across the seam, so there is no wedge of missing asphalt at
 * the start line.
 */
function buildRibbon(path: TrackPath, options: RibbonOptions): THREE.BufferGeometry {
  const { offset, width, height, repeatPerMetre, mask } = options;
  const count = path.count;
  const half = width / 2;
  const positions = new Float32Array(count * 2 * 3);
  const uvs = new Float32Array(count * 2 * 2);
  const indices: number[] = [];

  for (let index = 0; index < count; index += 1) {
    const x = path.xs[index];
    const z = path.zs[index];
    const nx = path.nx[index];
    const nz = path.nz[index];
    const cx = x + nx * offset;
    const cz = z + nz * offset;
    const base = index * 6;
    positions[base] = cx + nx * half;
    positions[base + 1] = height;
    positions[base + 2] = cz + nz * half;
    positions[base + 3] = cx - nx * half;
    positions[base + 4] = height;
    positions[base + 5] = cz - nz * half;
    const uv = index * 4;
    uvs[uv] = 0;
    uvs[uv + 1] = index * repeatPerMetre;
    uvs[uv + 2] = 1;
    uvs[uv + 3] = index * repeatPerMetre;

    const next = (index + 1) % count;
    if (mask && (!mask[index] || !mask[next])) continue;
    const a = index * 2;
    const b = a + 1;
    const c = next * 2;
    const d = c + 1;
    indices.push(a, b, c, b, d, c);
  }

  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.BufferAttribute(positions, 3));
  geometry.setAttribute("uv", new THREE.BufferAttribute(uvs, 2));
  geometry.setIndex(indices);
  geometry.computeVertexNormals();
  return geometry;
}

function coneMatrices(path: TrackPath, zones: TrackZone[]): THREE.Matrix4[] {
  const matrices: THREE.Matrix4[] = [];
  const matrix = new THREE.Matrix4();
  const transform = new THREE.Matrix4();
  const offset = new THREE.Vector3();
  const rotation = new THREE.Quaternion();
  const scale = new THREE.Vector3(1, 1, 1);
  // A marker every 24 m down both edges, then a tighter cluster into each
  // braking zone, which is how an FSAE course is pegged out.
  for (let distance = 0; distance < path.count; distance += 24) {
    const index = distance % path.count;
    for (const side of [-1, 1]) {
      offset.set(
        path.xs[index] + path.nx[index] * CONE_OFFSET_M * side,
        0.15,
        path.zs[index] + path.nz[index] * CONE_OFFSET_M * side,
      );
      transform.compose(offset, rotation, scale);
      matrices.push(matrix.clone().copy(transform));
    }
  }
  for (const zone of zones) {
    for (let back = 0; back <= 2; back += 1) {
      const distance = (zone.startM - back * 4 + path.count) % path.count;
      const index = Math.round(distance) % path.count;
      for (const side of [-1, 1]) {
        offset.set(
          path.xs[index] + path.nx[index] * CONE_OFFSET_M * side,
          0.15,
          path.zs[index] + path.nz[index] * CONE_OFFSET_M * side,
        );
        transform.compose(offset, rotation, scale);
        matrices.push(matrix.clone().copy(transform));
      }
    }
  }
  return matrices;
}

export function Circuit({ path, zones }: { path: TrackPath; zones: TrackZone[] }) {
  const asphalt = useMemo(createAsphaltTexture, []);
  const kerb = useMemo(createKerbTexture, []);

  const road = useMemo(
    () => buildRibbon(path, { offset: 0, width: ROAD_WIDTH_M, height: 0.01, repeatPerMetre: 0.25 }),
    [path],
  );
  const edgeLeft = useMemo(
    () =>
      buildRibbon(path, {
        offset: ROAD_WIDTH_M / 2 - EDGE_WIDTH_M / 2,
        width: EDGE_WIDTH_M,
        height: 0.014,
        repeatPerMetre: 0.1,
      }),
    [path],
  );
  const edgeRight = useMemo(
    () =>
      buildRibbon(path, {
        offset: -(ROAD_WIDTH_M / 2 - EDGE_WIDTH_M / 2),
        width: EDGE_WIDTH_M,
        height: 0.014,
        repeatPerMetre: 0.1,
      }),
    [path],
  );

  const kerbMask = useMemo(() => {
    const mask: boolean[] = [];
    for (let index = 0; index < path.count; index += 1) {
      mask.push(Math.abs(path.curvature[index]) > 0.011);
    }
    return mask;
  }, [path]);

  const kerbInner = useMemo(
    () =>
      buildRibbon(path, {
        offset: ROAD_WIDTH_M / 2 + KERB_GAP_M + KERB_WIDTH_M / 2,
        width: KERB_WIDTH_M,
        height: 0.008,
        repeatPerMetre: 0.5,
        mask: kerbMask,
      }),
    [path, kerbMask],
  );
  const kerbOuter = useMemo(
    () =>
      buildRibbon(path, {
        offset: -(ROAD_WIDTH_M / 2 + KERB_GAP_M + KERB_WIDTH_M / 2),
        width: KERB_WIDTH_M,
        height: 0.008,
        repeatPerMetre: 0.5,
        mask: kerbMask,
      }),
    [path, kerbMask],
  );

  const cones = useMemo(() => coneMatrices(path, zones), [path, zones]);
  const coneRef = useRef<THREE.InstancedMesh>(null);
  useLayoutEffect(() => {
    const mesh = coneRef.current;
    if (!mesh) return;
    cones.forEach((matrix, index) => mesh.setMatrixAt(index, matrix));
    mesh.instanceMatrix.needsUpdate = true;
    mesh.computeBoundingSphere();
  }, [cones]);

  const startPose = path.poseAt(0);

  return (
    <group>
      <mesh geometry={road} frustumCulled={false}>
        <meshStandardMaterial map={asphalt} color="#ffffff" roughness={0.95} metalness={0.02} side={THREE.DoubleSide} polygonOffset polygonOffsetFactor={-2} polygonOffsetUnits={-2} />
      </mesh>
      <mesh geometry={edgeLeft} frustumCulled={false}>
        <meshStandardMaterial color="#e6e9e6" roughness={0.65} side={THREE.DoubleSide} polygonOffset polygonOffsetFactor={-4} polygonOffsetUnits={-4} />
      </mesh>
      <mesh geometry={edgeRight} frustumCulled={false}>
        <meshStandardMaterial color="#e6e9e6" roughness={0.65} side={THREE.DoubleSide} polygonOffset polygonOffsetFactor={-4} polygonOffsetUnits={-4} />
      </mesh>
      <mesh geometry={kerbInner} frustumCulled={false}>
        <meshStandardMaterial map={kerb} color="#ffffff" roughness={0.7} side={THREE.DoubleSide} polygonOffset polygonOffsetFactor={-4} polygonOffsetUnits={-4} />
      </mesh>
      <mesh geometry={kerbOuter} frustumCulled={false}>
        <meshStandardMaterial map={kerb} color="#ffffff" roughness={0.7} side={THREE.DoubleSide} polygonOffset polygonOffsetFactor={-4} polygonOffsetUnits={-4} />
      </mesh>

      {/* Start / finish line. */}
      <mesh
        position={[startPose.x, 0.016, startPose.z]}
        rotation-y={startPose.yaw}
        frustumCulled={false}
      >
        <boxGeometry args={[ROAD_WIDTH_M - 0.2, 0.008, 0.6]} />
        <meshStandardMaterial color="#eceee8" roughness={0.6} />
      </mesh>

      {/* Braking-zone marker cones, one draw call for the whole circuit. */}
      <instancedMesh ref={coneRef} args={[undefined, undefined, Math.max(1, cones.length)]} frustumCulled={false}>
        <coneGeometry args={[0.11, 0.3, 10]} />
        <meshStandardMaterial color="#e8621f" roughness={0.75} metalness={0} />
      </instancedMesh>
    </group>
  );
}
