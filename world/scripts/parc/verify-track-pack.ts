/**
 * W4: loads a generated (or inherited) track pack the way the World does and checks what the Python tests cannot.
 *   node --disable-warning=THREE_CJS_DEPRECATED --import tsx scripts/parc/verify-track-pack.ts <track_id> [official_length_m]
 * Prints one JSON line {id, ok, checks:[{name, ok, detail}]}; exit code 1 when a check fails.
 *  - the built spline length matches `lengthMeters` (0.2 %) and the official length (1 %);
 *  - the World's right-hand frame (sample.binormal) points to the gate's right edge;
 *  - the GLB loads and gives a road collider: ground under the centreline, the road edge and the run-off, walls beyond;
 *  - the pit lane reads through derivePitConfig (the per-track wiring pit-stop.ts already has).
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import * as THREE from 'three';
import { getActiveTrackData, setActiveTrack, type RawTrackJson } from '../../src/lib/track-data';
import { trackColliders } from '../../src/lib/sim/track-colliders';
import { createGroundHit } from '../../src/lib/sim/f12026-car/TrackColliderQuery';
import { loadGlbGeometry } from '../lib/glb-geometry';
import { derivePitConfig, laneTimeS, loadPitDefaults } from './pit-stop';

process.chdir(resolve(__dirname, '..', '..'));
const id = process.argv[2];
const official = process.argv[3] ? Number(process.argv[3]) : undefined;
if (!id || !/^[a-z0-9_]+$/.test(id)) throw new Error('usage: verify-track-pack.ts <track_id> [official_length_m]');

const checks: { name: string; ok: boolean; detail: string }[] = [];
const check = (name: string, ok: boolean, detail = ''): void => {
  checks.push({ name, ok, detail });
};

const raw = JSON.parse(readFileSync(`public/tracks/${id}/track_data.json`, 'utf8')) as RawTrackJson & {
  pitLane: { entryS: number; exitS: number; laneLengthM?: number };
  checkpoints: { s: number; left: number[]; right: number[] }[];
};
setActiveTrack(id, raw);
const track = getActiveTrackData(1200);
const L = raw.metadata.lengthMeters;

// length
track.spline.arcLengthDivisions = 20000; // three.js default is 200 (about 30 m chords)
track.spline.updateArcLengths();
const splineLen = track.spline.getLength();
check('built spline length within 0.3 % of lengthMeters', Math.abs(splineLen - L) / L < 0.003, `${splineLen.toFixed(1)} vs ${L}`);
if (official) check('built spline length within 1 % of the official length', Math.abs(splineLen - official) / official < 0.01, `${splineLen.toFixed(1)} vs ${official}`);
check('World lap length is lengthMeters', Math.abs(track.totalLengthM - L) < 1e-6);

// frame: the World's binormal at each checkpoint points from the centre to the gate's right edge
let frameOk = 0;
for (const cp of raw.checkpoints) {
  const smp = track.getSampleAtDistance(cp.s);
  const right = new THREE.Vector3(cp.right[0] - smp.position.x, 0, cp.right[2] - smp.position.z);
  const b = new THREE.Vector3(smp.binormal.x, 0, smp.binormal.z).normalize();
  if (right.dot(b) > 0.4 * right.length()) frameOk++;
}
check('binormal (World right) points to the gate right edge', frameOk === raw.checkpoints.length, `${frameOk}/${raw.checkpoints.length}`);

// colliders
const root = loadGlbGeometry(`public${track.meshUrl}`);
const { ground, walls } = trackColliders(root);
check('GLB has a road collider', !!ground);
check('GLB has wall colliders', walls.segmentCount > 100, `${walls.segmentCount} segments`);
if (ground) {
  const hit = createGroundHit();
  let probeY = 5;
  const probe = (x: number, z: number): boolean => ground.query(x, z, probeY, hit);
  let centre = 0, roadKind = 0, edgeIn = 0, outside = 0, n = 0, maxH = 0;
  for (let s = 0; s < L; s += 25) {
    const smp = track.getSampleAtDistance(s);
    const half = smp.width / 2;
    const bx = smp.binormal.x, bz = smp.binormal.z;
    const bl = Math.hypot(bx, bz);
    const at = (lat: number): [number, number] => [smp.position.x + (bx / bl) * lat, smp.position.z + (bz / bl) * lat];
    n++;
    probeY = smp.position.y + 5;
    if (probe(...at(0))) { centre++; maxH = Math.max(maxH, Math.abs(hit.height - smp.position.y)); if (hit.surface === 'road') roadKind++; }
    if (probe(...at(half - 0.4)) && probe(...at(-(half - 0.4)))) edgeIn++;
    if (probe(...at(half + 2.5))) outside++;
  }
  check('ground under every centreline probe', centre === n, `${centre}/${n}`);
  check('centreline probes read as road', roadKind === n, `${roadKind}/${n}`);
  check('ground at both road edges', edgeIn === n, `${edgeIn}/${n}`);
  check('ground beside the road (run-off or kerb)', outside >= 0.95 * n, `${outside}/${n}`);
  check('collider height matches the sample height (< 0.5 m)', maxH < 0.5, `${maxH}`);
}

// pit lane through the World's own config reader
const defaults = loadPitDefaults();
const cfg = derivePitConfig({ totalLengthM: track.totalLengthM, pitLane: raw.pitLane }, defaults, 80);
check('pit config: lane 150-1200 m', cfg.laneLengthM > 150 && cfg.laneLengthM < 1200, `${cfg.laneLengthM}`);
if (raw.pitLane.laneLengthM !== undefined) check('pit config: the lane length is the pack\'s laneLengthM (ASSUMED, derived)', cfg.laneLengthM === raw.pitLane.laneLengthM, `${cfg.laneLengthM} vs ${raw.pitLane.laneLengthM}`);
check('pit config: lane time at 80 km/h is positive', laneTimeS(cfg) > 5, `${laneTimeS(cfg).toFixed(1)} s`);

const ok = checks.every((c) => c.ok);
console.log(JSON.stringify({ id, ok, lengthMeters: L, splineLengthM: Number(splineLen.toFixed(2)), wallSegments: walls.segmentCount, bypassLaneM: cfg.laneLengthM, checks }));
process.exit(ok ? 0 : 1);
