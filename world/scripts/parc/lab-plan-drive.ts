/**
 * Parc Fermé W5: drive a Lab control plan (src/parc/lab/plan.py, plan_to_json) on a track pack and report how the World car tracked it.
 *
 *   node --disable-warning=THREE_CJS_DEPRECATED --import tsx scripts/parc/lab-plan-drive.ts \
 *     --plan <plan.json> --track <pack dir under public/tracks> --ggv <ggv_capability.json> [--rules-hash-file ../config/world/rules_compiled.sha256]
 *     [--grip 0.97] [--out report.json] [--check-only]
 *
 * 1. Validates the plan's world_compatibility against THIS World: world commit (UPSTREAM.json), car config hash (as the g-g-v
 *    exporter computes it), track hash (sha256 of the pack's track_data.json bytes), rules hash (the compiled-rules file) and
 *    the g-g-v export hash (sha256 of the capability file bytes). A null or differing hash rejects the plan (exit 3), as does a
 *    solver status other than Solve_Succeeded or an AI-grid array that does not match the track's AI grid.
 * 2. Otherwise sets the plan's offsets and speeds as the car's drive plan (makeDrivePlanFromTargets, the W5 hook) and drives a
 *    flying lap on the full physics (as scripts/ai/lib/physics-lap.ts does for the World's own plans).
 * 3. Reports, SEPARATELY and never combined: path error (max, rms, m), speed error (rms, m/s) and lap-time gap (s and fraction
 *    of the Lab's planned lap time), plus off-track frames and wall hits. MODELLED (simulated World).
 */
import { createHash } from 'node:crypto';
import { readFileSync, writeFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { getActiveTrackData, setActiveTrack, type RawTrackJson } from '../../src/lib/track-data';
import { F12026CarSim, F12026_SIM_PROFILE } from '../../src/lib/sim/f12026-car/F12026CarSim';
import { aiTrackFor } from '../../src/lib/sim/ai/ai-track';
import { carLimitsFor } from '../../src/lib/sim/ai/ggv';
import { makeDrivePlanFromTargets } from '../../src/lib/sim/ai/drive-plan';
import { loadGlbGeometry } from '../lib/glb-geometry';

const WORLD_ROOT = resolve(__dirname, '..', '..');
const argv = process.argv.slice(2);
const opt = (name: string, fallback?: string): string | undefined => {
  const i = argv.indexOf(`--${name}`);
  return i >= 0 && argv[i + 1] !== undefined ? argv[i + 1] : fallback;
};
const sha = (b: string | Buffer): string => 'sha256:' + createHash('sha256').update(b).digest('hex');
function canon(value: unknown): string {
  if (value === null || typeof value === 'boolean' || typeof value === 'string') return JSON.stringify(value);
  if (typeof value === 'number') return JSON.stringify(value);
  if (Array.isArray(value)) return '[' + value.map(canon).join(',') + ']';
  const o = value as Record<string, unknown>;
  return '{' + Object.keys(o).filter((k) => o[k] !== undefined && typeof o[k] !== 'function').sort().map((k) => JSON.stringify(k) + ':' + canon(o[k])).join(',') + '}';
}

interface LabPlan {
  plan_hash: string;
  world_compatibility: Record<string, string | null>;
  solver: { status: string };
  style: string;
  planned_lap_time_s?: number | null;
  ai_grid: { n_points: number; offsets_right_m: number[]; speeds_mps: number[] };
}

/** The World's own values for every hash a plan carries. Null where the World cannot state one. */
export function worldHashes(trackDir: string, ggvFile: string, rulesFile: string): Record<string, string | null> {
  const upstream = JSON.parse(readFileSync(join(WORLD_ROOT, 'UPSTREAM.json'), 'utf8')) as { pinned_sha: string };
  let rules: string | null = null;
  try {
    rules = readFileSync(rulesFile, 'utf8').trim().split(/\s+/)[0] || null;
  } catch {
    rules = null;
  }
  return {
    world_commit: upstream.pinned_sha,
    car_config_hash: sha(canon(F12026_SIM_PROFILE.config)),
    rules_config_hash: rules,
    track_config_hash: sha(readFileSync(join(WORLD_ROOT, 'public', 'tracks', trackDir, 'track_data.json'))),
    ggv_export_hash: sha(readFileSync(ggvFile)),
  };
}

/** Every reason the World refuses the plan (empty when it may run it). A null hash on either side never matches. */
export function planProblems(plan: LabPlan, world: Record<string, string | null>, gridN: number): string[] {
  const reasons: string[] = [];
  for (const f of ['world_commit', 'car_config_hash', 'rules_config_hash', 'track_config_hash', 'ggv_export_hash']) {
    const a = plan.world_compatibility?.[f] ?? null;
    const b = world[f] ?? null;
    if (a === null || b === null) reasons.push(`${f}: null on ${a === null ? 'plan' : 'World'} side never matches`);
    else if (a !== b) reasons.push(`${f}: plan ${a.slice(0, 19)}... does not match World ${b.slice(0, 19)}...`);
  }
  if (plan.solver?.status !== 'Solve_Succeeded') reasons.push(`solver status ${JSON.stringify(plan.solver?.status)} is not Solve_Succeeded`);
  const g = plan.ai_grid;
  if (!g || g.n_points !== gridN || g.offsets_right_m?.length !== gridN || g.speeds_mps?.length !== gridN) {
    reasons.push(`AI grid: plan has ${g?.n_points} points, this World's grid has ${gridN}`);
  } else if (![...g.offsets_right_m, ...g.speeds_mps].every(Number.isFinite) || g.speeds_mps.some((v) => v <= 0)) {
    reasons.push('AI grid arrays must be finite with positive speeds');
  }
  return reasons;
}

if (require.main === module) {
  const planPath = opt('plan');
  const trackDir = opt('track');
  const ggv = opt('ggv');
  if (!planPath || !trackDir || !ggv) {
    process.stderr.write('lab-plan-drive: --plan, --track and --ggv are required\n');
    process.exit(2);
  }
  const rulesFile = resolve(opt('rules-hash-file', join(WORLD_ROOT, '..', 'config', 'world', 'rules_compiled.sha256')) as string);
  const plan = JSON.parse(readFileSync(planPath, 'utf8')) as LabPlan;
  setActiveTrack(trackDir, JSON.parse(readFileSync(join(WORLD_ROOT, 'public', 'tracks', trackDir, 'track_data.json'), 'utf8')) as RawTrackJson);
  const track = getActiveTrackData(1200);
  const at = aiTrackFor(track);
  const reasons = planProblems(plan, worldHashes(trackDir, resolve(ggv), rulesFile), at.n);
  if (reasons.length) {
    console.log(JSON.stringify({ accepted: false, reasons }, null, 1));
    process.exit(3);
  }
  if (argv.includes('--check-only')) {
    console.log(JSON.stringify({ accepted: true }));
    process.exit(0);
  }
  const grip = Number(opt('grip', '0.97'));
  const dplan = makeDrivePlanFromTargets(at, plan.ai_grid.offsets_right_m, plan.ai_grid.speeds_mps, carLimitsFor('f12026-car', grip));
  const car = new F12026CarSim(track, loadGlbGeometry(`public${track.meshUrl}`));
  car.assistPreset = 'pro';
  car.aiAutopilot = true;
  car.aiPaceScale = 1;
  car.aiPlan = dplan;
  car.resetToStartGrid(true, 0);
  car.teleportToDistance(car.sMeters, car.vxMs, dplan.n[((Math.round(car.sMeters / at.ds) % at.n) + at.n) % at.n]);
  const L = track.totalLengthM;
  const dt = 1 / 120;
  let laps = 0, prev = car.sMeters, lapStart = 0, time = 0, off = 0, walls = 0, lastWallMs = 0;
  let pathMax = 0, pathSq = 0, speedSq = 0, cnt = 0;
  // W5 diagnostic: optional per-station trace of lap 1 (car offset vs commanded offset, steer, speed); --trace <file>
  const traceRows: Array<Record<string, number>> = [];
  const traceFile = opt('trace');
  while (laps < 2 && time < 600) {
    car.step(dt, {});
    time += dt;
    const s = car.sMeters;
    if (s < prev - L / 2) {
      laps++;
      if (laps === 1) lapStart = time;
    }
    prev = s;
    const wall = car.telemetry.f12026?.wallImpact;
    if (laps === 1 && !!wall && wall.atMs !== lastWallMs && wall.speedMs > 2) walls++;
    lastWallMs = wall?.atMs ?? lastWallMs;
    if (laps === 1) {
      const i = ((Math.round(s / at.ds) % at.n) + at.n) % at.n;
      const e = car.lateralOffsetM - dplan.n[i];
      pathMax = Math.max(pathMax, Math.abs(e));
      pathSq += e * e;
      speedSq += (car.vxMs - dplan.v[i]) ** 2;
      if (car.telemetry.offTrack) off++;
      if (traceFile) traceRows.push({ s_m: s, lateral_offset_m: car.lateralOffsetM, commanded_offset_m: dplan.n[i], offset_error_m: e, steer_norm: car.steerAngleNorm, speed_mps: car.vxMs, commanded_speed_mps: dplan.v[i], time_s: time });
      cnt++;
    }
  }
  const lapS = laps >= 2 ? time - lapStart : null;
  if (traceFile) writeFileSync(traceFile, JSON.stringify({ label: 'MODELLED (simulated World) per-station trace, lap 1; offset error = car lateral offset minus commanded offset', rows: traceRows }) + '\n');
  const planned = plan.planned_lap_time_s ?? null;
  const report = {
    label: 'MODELLED (simulated World, f12026-car, flying lap 2; no traffic)',
    plan_hash: plan.plan_hash,
    style: plan.style,
    track: trackDir,
    grip_for_limits: grip,
    world_lap_time_s: lapS,
    planned_lap_time_s: planned,
    path_error_max_m: pathMax,
    path_error_rms_m: cnt ? Math.sqrt(pathSq / cnt) : null,
    speed_error_rms_mps: cnt ? Math.sqrt(speedSq / cnt) : null,
    lap_time_gap_s: lapS !== null && planned !== null ? lapS - planned : null,
    lap_time_gap_fraction: lapS !== null && planned ? (lapS - planned) / planned : null,
    plan_targets_time_s: dplan.lapS,
    off_track_frames: off,
    wall_hits: walls,
    note: 'path, speed and lap-time gap are reported separately (D31); the plan targets time is sum(segment / target speed), not the Lab lap',
  };
  const out = opt('out');
  if (out) writeFileSync(out, JSON.stringify(report, null, 1) + '\n');
  console.log(JSON.stringify(report, null, 1));
}
