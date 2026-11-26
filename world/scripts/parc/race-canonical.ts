/**
 * Parc Fermé: the headless AI race (scripts/race-headless.ts) with learning forced off, written as one canonical JSON
 * file whose bytes can be hashed. Same allowlisted arguments as race-headless, plus --out.
 *
 *   node --disable-warning=THREE_CJS_DEPRECATED --import tsx scripts/parc/race-canonical.ts \
 *     [--track rwanda_official_short] [--car f12026-car] [--laps 5] [--cars 5] [--seed 1] [--damage off|reduced|full] \
 *     --out <race.json> --audit-out <audit.json>
 *
 * --out gets the race: simulation inputs and results only. --audit-out gets the entropy probe's counts (Math.random,
 * clocks, crypto, three.js generateUUID) as its own canonical JSON, so the race file stays free of anything but the
 * simulation. Stdout ends with two lines: `audit-sha256:<hex of the audit file bytes>` then, last,
 * `sha256:<hex of the race file bytes>`.
 *
 * race-headless.ts runs its race at the top level of the script and exports nothing, so it cannot be imported. This is
 * the thin runner that calls the same library functions it calls: AiOpponentField (src/lib/sim/ai-opponents.ts) with the
 * same options, TrackEnvironment, and the same 1/120 s loop. It holds no physics. The few lines of glue it has to
 * repeat (makeTemplate, drivers, the loop) are guarded by verify-race-canonical.ts, which fails if race-headless.ts
 * changes them.
 *
 * The file holds no wall-clock, timestamp, host name, path or duration. Keys are sorted recursively, there is no
 * whitespace, and numbers print as JavaScript prints them.
 */
import { entropyCounts, setEntropyPhase, PROBE_VERSION } from './determinism-probe';
import { createHash } from 'node:crypto';
import { existsSync, readFileSync, renameSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { DEFAULT_TRACK_ID, getActiveTrackData, setActiveTrack, type BuiltTrackData, type RawTrackJson } from '../../src/lib/track-data';
import { vehicleModelSpec } from '../../src/lib/cars/vehicle-models';
import { lc26OnRigidBody } from '../../src/lib/cars/lc26-engine';
import { F12026CarSim } from '../../src/lib/sim/f12026-car/F12026CarSim';
import { createAmgGt3Sim } from '../../src/lib/sim/gt3/AmgGt3Sim';
import { createSuzukiLianaSim } from '../../src/lib/sim/road/SuzukiLianaSim';
import { createMtr496rSim } from '../../src/lib/sim/proto/Mtr496rSim';
import { AI_DRIVERS, AiOpponentField, type AiDriverDef } from '../../src/lib/sim/ai-opponents';
import type { SimulatorCar } from '../../src/lib/sim/simulator-car';
import { TrackEnvironment } from '../../src/lib/sim/track-environment';
import { DEFAULT_SESSION_CONDITIONS } from '../../src/lib/sim/weather';
import { setSettleMemoEnabled, settleMemoStats } from '../../src/lib/sim/f12026-car/settle-memo';
import { loadGlbGeometry } from '../lib/glb-geometry';

const SCHEMA_VERSION = 'parc.race-canonical/1';
const AUDIT_SCHEMA_VERSION = 'parc.race-canonical-audit/1';

const CAR_KINDS = ['lc26', 'f12026-car', 'amg-gt3', 'liana', 'mtr-496r', 'lc-lmdh', 'nissan-r33-jgtc', 'nissan-r32-jtcc'] as const;
type CarKind = (typeof CAR_KINDS)[number];
const DAMAGE_LEVELS = ['off', 'reduced', 'full'] as const;
type Damage = (typeof DAMAGE_LEVELS)[number];

// ---- Canonical JSON: keys sorted recursively, no whitespace, numbers as JS prints them

export function canonicalJson(value: unknown, path = '$'): string {
  if (value === null) return 'null';
  switch (typeof value) {
    case 'string':
    case 'boolean':
      return JSON.stringify(value);
    case 'number':
      if (!Number.isFinite(value)) throw new Error(`canonical JSON: ${path} is ${value}; JSON cannot hold it`);
      return JSON.stringify(value);
    case 'object': {
      if (Array.isArray(value)) return `[${value.map((v, i) => canonicalJson(v === undefined ? null : v, `${path}[${i}]`)).join(',')}]`;
      const o = value as Record<string, unknown>;
      const parts: string[] = [];
      for (const k of Object.keys(o).sort()) {
        if (o[k] === undefined) continue;
        parts.push(`${JSON.stringify(k)}:${canonicalJson(o[k], `${path}.${k}`)}`);
      }
      return `{${parts.join(',')}}`;
    }
    default:
      throw new Error(`canonical JSON: ${path} is a ${typeof value}`);
  }
}

// ---- Arguments: the race-headless ones that Parc Fermé allows, plus --out and --audit-out. Anything else is refused.

const ALLOWED = ['track', 'car', 'laps', 'cars', 'seed', 'damage', 'out', 'audit-out'] as const;

function fail(message: string): never {
  console.error(`race-canonical: ${message}`);
  console.error(`usage: race-canonical.ts [--track ID] [--car ${CAR_KINDS.join('|')}] [--laps N] [--cars N] [--seed S] [--damage ${DAMAGE_LEVELS.join('|')}] --out PATH --audit-out PATH`);
  process.exit(2);
}

function parseArgs(argv: string[]): Record<(typeof ALLOWED)[number], string | undefined> {
  const out: Record<string, string | undefined> = {};
  for (let i = 0; i < argv.length; i += 2) {
    const token = argv[i];
    const name = token.startsWith('--') ? token.slice(2) : '';
    if (!(ALLOWED as readonly string[]).includes(name)) fail(`unknown argument ${token}`);
    if (name in out) fail(`--${name} given twice`);
    const v = argv[i + 1];
    if (v === undefined || v.startsWith('--')) fail(`--${name} needs a value`);
    out[name] = v;
  }
  return out as Record<(typeof ALLOWED)[number], string | undefined>;
}

const callerCwd = process.cwd();
const a = parseArgs(process.argv.slice(2));
if (!a.out) fail('--out is required');
if (!a['audit-out']) fail('--audit-out is required');
const outPath = resolve(callerCwd, a.out);
const auditPath = resolve(callerCwd, a['audit-out']);
if (auditPath === outPath) fail('--out and --audit-out must be different files');

const trackId = a.track ?? DEFAULT_TRACK_ID;
if (!/^[a-z0-9_]+$/.test(trackId)) fail(`--track ${trackId} is not a track id`);
const carKind = (a.car ?? 'lc26') as CarKind;
if (!(CAR_KINDS as readonly string[]).includes(carKind)) fail(`unknown --car ${carKind}`);
const damage = (a.damage ?? 'reduced') as Damage;
if (!(DAMAGE_LEVELS as readonly string[]).includes(damage)) fail(`unknown --damage ${damage}`);
const intArg = (name: string, v: string | undefined, fallback: number, min: number, max: number): number => {
  if (v === undefined) return fallback;
  if (!/^\d+$/.test(v)) fail(`--${name} ${v} is not a non-negative integer`);
  const n = Number(v);
  if (n < min || n > max) fail(`--${name} ${v} is outside ${min}..${max}`);
  return n;
};
const laps = intArg('laps', a.laps, 5, 1, 1000);
// race-headless clamps --cars to 1..12 (the roster); the clamped value is the one recorded
const nCars = Math.max(1, Math.min(12, intArg('cars', a.cars, 5, 1, 1_000_000)));
// A seed the field would wrap (>>> 0) is refused, so the recorded seed is the one used
const seed = intArg('seed', a.seed, 1, 0, 2 ** 32 - 1);

// The World's own files are read relative to world/, whatever directory this is started from
const WORLD_ROOT = resolve(__dirname, '..', '..');
process.chdir(WORLD_ROOT);
const trackFile = `public/tracks/${trackId}/track_data.json`;
if (!existsSync(trackFile)) fail(`no track ${trackId} (${trackFile} is missing)`);

// Fixed by race-headless's defaults and not allowlisted here
const SKILL = 70;
const weather = 'clear' as const;
const gridOrder = 'pace' as const;
const learning = false;
const DT = 1 / 120;

// Test-only: PARC_PROBE_SETTLE_MEMO=off turns off the car-settle reuse (settle-memo.ts, a documented exported switch), so
// verify-race-canonical can show that the reuse does not change a byte. It is not an argument and is not recorded.
if (process.env.PARC_PROBE_SETTLE_MEMO === 'off') setSettleMemoEnabled(false);

// ---- Track and colliders (as race-headless). From here to the report counts as "the race" for the entropy probe;
// only the loading of the modules before it counts as "load"
setEntropyPhase('race');
setActiveTrack(trackId, JSON.parse(readFileSync(trackFile, 'utf8')) as RawTrackJson);
const track: BuiltTrackData = getActiveTrackData(1200);
// (the LC26's older engine laps the track data alone, as it always has here)
const root = carKind === 'lc26' && !lc26OnRigidBody() ? null : loadGlbGeometry(`public${track.meshUrl}`);

function makeTemplate(): SimulatorCar {
  if (carKind === 'amg-gt3') return createAmgGt3Sim(track, root);
  if (carKind === 'liana') return createSuzukiLianaSim(track, root);
  if (carKind === 'mtr-496r') return createMtr496rSim(track, root);
  if (carKind === 'f12026-car') return new F12026CarSim(track, root);
  if (carKind !== 'lc26') return vehicleModelSpec(carKind).createSim(track, root);
  return vehicleModelSpec('lc26').createSim(track, root);
}

/** The five named drivers, then made-up ones further down the order */
function drivers(n: number): AiDriverDef[] {
  const out = AI_DRIVERS.slice(0, n);
  const palette = ['#52e252', '#ff87bc', '#6692ff', '#ffd700', '#c0c0c0', '#00a19c', '#9b0000'];
  for (let i = out.length; i < n; i++) {
    out.push({ code: `A${String(i + 1).padStart(2, '0')}`, teamColorHex: palette[i % palette.length], pace: 0.947 - 0.007 * (i - 4), aggression: ((i * 37) % 10) / 10 - 0.5 });
  }
  return out;
}

// ---- The race (race-headless's race(), with learning off and without its wall-clock timing)
const template = makeTemplate();
// The field is handed the environment (and so no longer updates it): the loop below does, as the simulator does
const env = new TrackEnvironment(track, { ...DEFAULT_SESSION_CONDITIONS, weather });
const field = new AiOpponentField(track, template, drivers(nCars), env, {
  skill: SKILL,
  seed,
  learning: false,
  spectate: true,
  trackId,
  gridOrder,
  damage,
});
field.raceLaps = laps;
field.startRace(true);
let t = 0;
// Time limit: ~3 min a lap plus the start
const limitS = 30 + laps * 180;
while (field.phase !== 'finished' && t < limitS) {
  env.update(DT, field.sims());
  field.update(DT);
  t += DT;
}
const report = field.report();
const sims = field.sims();
const entropyAfterRace = entropyCounts('race');
const entropyAtModuleLoad = entropyCounts('load');
if (process.env.PARC_ENTROPY_TRACE === '1') process.stderr.write(`[entropy] at module load: ${JSON.stringify(entropyCounts('load'))}; during the race: ${JSON.stringify(entropyAfterRace)}; settle memo: ${JSON.stringify(settleMemoStats())}\n`);

// ---- The canonical document

const upstream = JSON.parse(readFileSync('UPSTREAM.json', 'utf8')) as { pinned_sha: string };
const L = track.totalLengthM;

// With spectate on, the field holds only its AI cars, in roster order, and sims() lists them in that order
if (sims.length !== nCars || report.cars.length !== nCars) throw new Error('race-canonical: the field does not list one car per roster driver');

const cars = report.cars.map((c, i) => {
  const sim = sims[i];
  const tel = sim.telemetry;
  const s = c.stats;
  return {
    code: c.code,
    grid_position: c.gridPos,
    position: c.position,
    retired: c.retired,
    race_time_s: c.finishTimeS,
    best_lap_ms: c.bestLapMs,
    lap_times_ms: s.lapTimesMs,
    lap_positions: s.lapPositions,
    penalty_s: c.penaltyS,
    damage: c.damage,
    incidents: {
      off_tracks: s.offTracks,
      barrier_hits: s.wallHits,
      stuck_recoveries: s.stuckRecoveries,
      contacts: s.contacts,
      mistakes: s.mistakes,
      spins: s.spins,
      marshal_recoveries: s.marshalRecoveries,
      passes: s.passes,
    },
    end_state: {
      distance_m: c.distM,
      lap_position_m: sim.sMeters,
      lateral_offset_m: sim.lateralOffsetM,
      speed_ms: tel.speedMs,
      gear: tel.gear,
      tyre_compound: sim.tireCompound,
      tyre_wear_pct: [...tel.tireWearPct],
      tyre_temp_c: [...tel.tireTempsC],
      fuel_kg: tel.fuelKg,
      battery_pct: tel.ersBatteryPercent,
      ers_energy_j: sim.ersEnergyJ,
    },
  };
});

const doc = {
  schema_version: SCHEMA_VERSION,
  world_commit: upstream.pinned_sha,
  inputs: {
    track: trackId,
    car: carKind,
    laps,
    cars: nCars,
    seed,
    damage,
    learning,
    tuning_id: report.tuningSources,
    skill: SKILL,
    weather,
    grid_order: gridOrder,
    lc26_on_rigid_body: lc26OnRigidBody(),
    step_s: DT,
    track_length_m: L,
  },
  final_order: [...report.cars].sort((x, y) => x.position - y.position).map((c) => c.code),
  sim_end_time_s: t,
  finished: field.phase === 'finished',
  cars,
  race_control: report.raceControl.map((m) => ({ kind: m.kind, text: m.text, detail: m.detail, at_s: m.atS })),
  // What the headless race does not track, so no counter is invented for it
  not_tracked: ['pit_stops', 'tyre_changes'],
};

// The probe's counts, in a file of their own. At module load the system clock reads are left out: they are the TypeScript
// loader's cache reads (tsx), which depend on its cache state, not on the race
const { system_clock_reads: _loaderClockReads, ...entropyAtLoad } = entropyAtModuleLoad;
const UUID_DRAWS = 4; // generateUUID draws Math.random four times (node_modules/three/build/three.core.js 2313 to 2316)
const auditDoc = {
  schema_version: AUDIT_SCHEMA_VERSION,
  probe_version: PROBE_VERSION,
  world_commit: upstream.pinned_sha,
  race_inputs: { track: trackId, car: carKind, laps, cars: nCars, seed, damage },
  entropy_probe: {
    at_module_load: entropyAtLoad,
    during_race: entropyAfterRace,
    // Reads of Math.random by three.js's generateUUID (an unseeded id for each Object3D and BufferGeometry), as calls of it
    three_generate_uuid: {
      math_random_calls_per_invocation: UUID_DRAWS,
      invocations_at_module_load: entropyAtLoad.math_random_three_uuid / UUID_DRAWS,
      invocations_during_race: entropyAfterRace.math_random_three_uuid / UUID_DRAWS,
    },
  },
  not_hashed: ['system_clock_reads at module load (the TypeScript loader\'s cache; not the race)'],
};

/** Writes a file atomically (a temporary file beside it, then a rename) and returns the sha256 of its bytes */
function writeCanonical(path: string, value: unknown): string {
  const text = canonicalJson(value);
  const tmp = join(dirname(path), `.${process.pid}.${createHash('sha256').update(path).digest('hex').slice(0, 8)}.race-canonical.tmp`);
  writeFileSync(tmp, text);
  renameSync(tmp, path);
  return createHash('sha256').update(Buffer.from(text, 'utf8')).digest('hex');
}
const auditSha = writeCanonical(auditPath, auditDoc);
const sha = writeCanonical(outPath, doc);
console.log(`race-canonical: ${trackId} · ${carKind} · ${laps} laps · ${nCars} cars · seed ${seed} · damage ${damage} · learning off · order ${doc.final_order.join(' ')}`);
console.log(`audit-sha256:${auditSha}`);
console.log(`sha256:${sha}`);
