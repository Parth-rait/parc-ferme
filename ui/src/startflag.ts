// The start/finish line of the 3D replay: a crisp chequered band painted across the road where the leader's
// lap 1 crossed the line (the outline's last sample), turned perpendicular to the road, and a slim gantry over
// it. Display elements only; they show no number (invariant 1).
import * as THREE from "three";
import type { Vec3 } from "./replay3d";

/** Chequer columns across the road and rows along it. */
const COLS = 8;
const ROWS = 2;
const CELL_PX = 16;

function chequerCanvas(): HTMLCanvasElement {
  const canvas = document.createElement("canvas");
  canvas.width = COLS * CELL_PX;
  canvas.height = ROWS * CELL_PX;
  const ctx = canvas.getContext("2d");
  if (!ctx) return canvas;
  for (let r = 0; r < ROWS; r++)
    for (let c = 0; c < COLS; c++) {
      ctx.fillStyle = (r + c) % 2 === 0 ? "#eef0f4" : "#07080a";
      ctx.fillRect(c * CELL_PX, r * CELL_PX, CELL_PX, CELL_PX);
    }
  return canvas;
}

export interface StartLineSpec {
  /** Centre of the line on the road, the direction of travel and the left normal (ground plane x, z). */
  centre: Vec3;
  tangent: [number, number];
  normal: [number, number];
  /** Half the road's width, in scene units. The band's depth follows from square chequers. */
  halfWidth: number;
  /** How far above the road the band is painted. */
  lift: number;
}

/** The chequered band across the road: square chequers, COLS across the road's width, ROWS deep, painted on
 * the road (nearest-filtered so it stays crisp). */
export function createStartLine(s: StartLineSpec): THREE.Mesh {
  const cell = (2 * s.halfWidth) / COLS;
  const hd = (cell * ROWS) / 2;
  const [tx, tz] = s.tangent;
  const [nx, nz] = s.normal;
  const v = (lat: number, along: number): number[] => [s.centre[0] + nx * lat + tx * along, s.centre[1] + s.lift, s.centre[2] + nz * lat + tz * along];
  const geo = new THREE.BufferGeometry();
  geo.setAttribute("position", new THREE.Float32BufferAttribute([...v(-s.halfWidth, -hd), ...v(s.halfWidth, -hd), ...v(s.halfWidth, hd), ...v(-s.halfWidth, hd)], 3));
  geo.setAttribute("uv", new THREE.Float32BufferAttribute([0, 0, 1, 0, 1, 1, 0, 1], 2));
  geo.setIndex([0, 1, 2, 0, 2, 3]);
  const texture = new THREE.CanvasTexture(chequerCanvas());
  texture.magFilter = THREE.NearestFilter;
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.anisotropy = 4;
  // dimmed so the bloom pass only softens its edge; drawn with the road so scenery in front of it hides it
  const mesh = new THREE.Mesh(
    geo,
    new THREE.MeshBasicMaterial({ map: texture, color: new THREE.Color(0.55, 0.55, 0.55), side: THREE.DoubleSide, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -2 }),
  );
  mesh.renderOrder = 4;
  mesh.name = "start-line";
  return mesh;
}

/** A slim gantry over the line: two posts beside the road and a double beam across it, as faint lit lines. */
export function createGantry(s: StartLineSpec & { height: number; postOut: number }): THREE.LineSegments {
  const [nx, nz] = s.normal;
  const p = (lat: number, up: number): number[] => [s.centre[0] + nx * lat, s.centre[1] + up, s.centre[2] + nz * lat];
  const w = s.halfWidth + s.postOut;
  const h = s.height;
  const pos = [...p(-w, 0), ...p(-w, h), ...p(w, 0), ...p(w, h), ...p(-w, h), ...p(w, h), ...p(-w, h * 0.82), ...p(w, h * 0.82)];
  const geo = new THREE.BufferGeometry();
  geo.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
  const line = new THREE.LineSegments(geo, new THREE.LineBasicMaterial({ color: new THREE.Color(0.62, 0.66, 0.76), transparent: true, opacity: 0.75, depthWrite: false }));
  line.renderOrder = 2;
  line.name = "start-gantry";
  return line;
}

/** Free the geometry, material and texture of a start line or gantry. */
export function disposeStartLine(obj: THREE.Mesh | THREE.LineSegments): void {
  obj.geometry.dispose();
  const m = obj.material as THREE.Material & { map?: THREE.Texture | null };
  m.map?.dispose();
  m.dispose();
}
