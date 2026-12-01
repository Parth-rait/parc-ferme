/**
 * Parc Fermé W1-e: the g-g-v CAPABILITY exporter (LLD 5.4, contracts/jsonschema/v1/ggv_capability.schema.json).
 *
 *   node --disable-warning=THREE_CJS_DEPRECATED --import tsx scripts/parc/ggv-export.ts \
 *     --out-dir <new or empty directory> [--config ../config/world/ggv_protocol.yaml] [--speeds 25,45]
 *
 * Writes into --out-dir (all deterministic, no clock, host or path in any of them except runtime.json):
 *   ggv_capability.json       the contract document: manifest, context, extraction, envelope (per_speed_pure: lateral limit
 *                             per speed plus straight-line drive and brake per speed, the friction-ellipse combined-demand
 *                             assumption declared, dropped knots with their reason, achieved mean speed per point)
 *   ggv_sidecar.json          raw diagnostic points only: the lateral search detail, and the closed-loop combined points
 *                             with the ellipse check (nothing the contract document needs lives only here)
 *   ggv_vs_builtin.json       measured values against the World's built-in GGV_TABLES row, per speed knot
 *   runtime.json              wall-clock seconds per context (NOT deterministic; excluded from the determinism proof)
 *
 * The harness drives the World's own F12026CarSim on the flat test pad, headless, with the settings of
 * config/world/ggv_protocol.yaml. It never copies the built-in table into the export: the built-in row is read only for
 * the comparison report. It modifies no inherited file and writes tyre state only as a test initial condition.
 */
import { createHash } from 'node:crypto';
import { existsSync, mkdirSync, readFileSync, readdirSync, renameSync, writeFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { F12026CarSim, F12026_SIM_PROFILE } from '../../src/lib/sim/f12026-car/F12026CarSim';
import { DEFAULT_CHASSIS_SETUP } from '../../src/lib/sim/car-setup';
import { GGV_TABLES } from '../../src/lib/sim/ai/ggv';
import { createFlatTestTrack } from '../lib/flat-track';

// ====================================================================================================================
// Config: a restricted YAML subset, parsed here (the World has no YAML dependency and none may be added)
// ====================================================================================================================

type Scalar = number | string | boolean | null;
type Node = Scalar | Scalar[] | { [k: string]: Node };
type Cfg = { [k: string]: Node };

function parseScalar(raw: string): Scalar | Scalar[] {
  const s = raw.trim();
  if (s.startsWith('[') && s.endsWith(']')) {
    const inner = s.slice(1, -1).trim();
    return inner === '' ? [] : (inner.split(',').map((x) => parseScalar(x)) as Scalar[]);
  }
  if (s.startsWith('"') && s.endsWith('"')) return JSON.parse(s) as string;
  if (s === 'true') return true;
  if (s === 'false') return false;
  if (s === 'null') return null;
  if (/^-?\d+(\.\d+)?([eE][-+]?\d+)?$/.test(s)) return Number(s);
  throw new Error(`config: cannot read value ${JSON.stringify(raw)}`);
}

export function parseConfig(text: string): Cfg {
  const root: Cfg = {};
  const stack: { indent: number; node: Cfg }[] = [{ indent: -1, node: root }];
  for (const [i, line] of text.split('\n').entries()) {
    if (line.trim() === '' || line.trim().startsWith('#')) continue;
    const indent = line.length - line.trimStart().length;
    const m = /^([A-Za-z0-9_]+):(.*)$/.exec(line.trim());
    if (!m) throw new Error(`config line ${i + 1}: cannot read ${JSON.stringify(line)}`);
    while (stack[stack.length - 1].indent >= indent) stack.pop();
    const parent = stack[stack.length - 1].node;
    if (m[2].trim() === '') {
      const child: Cfg = {};
      parent[m[1]] = child;
      stack.push({ indent, node: child });
    } else {
      parent[m[1]] = parseScalar(m[2]);
    }
  }
  for (const [name, section] of Object.entries(root)) {
    const st = (section as Cfg).status;
    if (typeof section !== 'object' || Array.isArray(section) || typeof st !== 'string' || st === '') {
      throw new Error(`config section ${name} has no status line`);
    }
  }
  return root;
}

function need<T>(cfg: Cfg, section: string, key: string): T {
  const s = cfg[section] as Cfg | undefined;
  if (!s || !(key in s)) throw new Error(`config: ${section}.${key} is missing (the code holds no fallback)`);
  return s[key] as unknown as T;
}

// ====================================================================================================================
// Canonical JSON and hashing
// ====================================================================================================================

function canon(value: unknown): string {
  if (value === null || typeof value === 'boolean' || typeof value === 'string') return JSON.stringify(value);
  if (typeof value === 'number') {
    if (!Number.isFinite(value)) throw new Error('canonical JSON: non-finite number');
    return JSON.stringify(value);
  }
  if (Array.isArray(value)) return '[' + value.map(canon).join(',') + ']';
  if (typeof value === 'object') {
    const o = value as Record<string, unknown>;
    return '{' + Object.keys(o).filter((k) => o[k] !== undefined && typeof o[k] !== 'function').sort().map((k) => JSON.stringify(k) + ':' + canon(o[k])).join(',') + '}';
  }
  throw new Error(`canonical JSON: unsupported ${typeof value}`);
}
const sha = (s: string | Buffer): string => 'sha256:' + createHash('sha256').update(s).digest('hex');

// ====================================================================================================================
// The harness
// ====================================================================================================================

const WORLD_ROOT = resolve(__dirname, '..', '..');
const args = process.argv.slice(2);
const opt = (name: string): string | undefined => {
  const i = args.indexOf(`--${name}`);
  return i >= 0 ? args[i + 1] : undefined;
};
function fail(msg: string): never {
  process.stderr.write(`ggv-export: ${msg}\n`);
  process.exit(2);
}

const outDir = opt('out-dir');
if (!outDir) fail('--out-dir is required');
const cfgPath = resolve(opt('config') ?? join(WORLD_ROOT, '..', 'config', 'world', 'ggv_protocol.yaml'));
const cfgText = readFileSync(cfgPath, 'utf8');
const cfg = parseConfig(cfgText);

const G = need<number>(cfg, 'engine', 'gravity_mps2');
const DT = 1 / need<number>(cfg, 'engine', 'step_hz');
const DEC = need<number>(cfg, 'protocol', 'decimals');
const round = (x: number): number => Number(x.toFixed(DEC));
let speedKnots = need<number[]>(cfg, 'speeds', 'knots_mps');
const speedsOpt = opt('speeds');
if (speedsOpt) speedKnots = speedsOpt.split(',').map(Number); // a subset for tests; recorded in the export's request hash

const pad = createFlatTestTrack(need<number>(cfg, 'pad', 'length_m'), need<number>(cfg, 'pad', 'width_m'));
const startS = need<number>(cfg, 'pad', 'start_s_m');
const clamp = (x: number, a: number, b: number): number => Math.min(b, Math.max(a, x));

interface Ctx {
  compoundSlot: string;
  tyreT: number;
  fuelDelta: number;
}
const ctx: Ctx = {
  compoundSlot: need<string>(cfg, 'context', 'compound_slot'),
  tyreT: need<number>(cfg, 'tyre_initial', 'temperature_c'),
  fuelDelta: need<number>(cfg, 'context', 'fuel_delta_kg'),
};

function makeCar(vMs: number, assist: string): F12026CarSim {
  const car = new F12026CarSim(pad);
  car.tireCompound = ctx.compoundSlot as never;
  if (ctx.fuelDelta !== 0) car.applyChassisSetup({ ...DEFAULT_CHASSIS_SETUP, fuelDeltaKg: ctx.fuelDelta });
  (car as unknown as { assistPreset: string }).assistPreset = assist;
  car.autoGearbox = true;
  car.setLiveTuner({ ersMode: need<string>(cfg, 'context', 'ers_mode') });
  car.teleportToDistance(startS, vMs, 0);
  // Test initial condition (never a race condition): every tyre node at the configured temperature, new tyres
  const T = ctx.tyreT;
  for (const w of car.vehicle.wheels) {
    w.bandTempsC = [T, T, T];
    w.bandCoreTempsC = [T, T, T];
    w.bandCarcassTempsC = [T, T, T];
    w.surfaceTempC = T;
    w.coreTempC = T;
    w.wear = need<number>(cfg, 'tyre_initial', 'wear_fraction');
  }
  return car;
}

class SpeedHold {
  private integ = need<number>(cfg, 'speed_hold', 'integral_start');
  private readonly kp = need<number>(cfg, 'speed_hold', 'kp');
  private readonly ki = need<number>(cfg, 'speed_hold', 'ki');
  constructor(private readonly v: number) {}
  throttle(vx: number): number {
    const e = this.v - vx;
    this.integ = clamp(this.integ + this.ki * e * DT, 0, 1);
    return clamp(this.integ + this.kp * e, 0, 1);
  }
}

const SS = {
  check: need<number>(cfg, 'steady_state', 'check_interval_s'),
  win: need<number>(cfg, 'steady_state', 'window_s'),
  tolA: need<number>(cfg, 'steady_state', 'accel_tolerance_fraction'),
  tolV: need<number>(cfg, 'steady_state', 'speed_tolerance_mps'),
  tolVd: need<number>(cfg, 'steady_state', 'speed_drift_tolerance_mps'),
  maxSettle: need<number>(cfg, 'steady_state', 'max_settle_s'),
  avg: need<number>(cfg, 'steady_state', 'average_s'),
  spin: need<number>(cfg, 'steady_state', 'spin_slip_rad'),
};
const bodySlip = (c: F12026CarSim): number => Math.abs(Math.atan2(c.vyMs, Math.max(1, Math.abs(c.vxMs))));
const ayNow = (c: F12026CarSim): number => Math.abs(c.telemetry.lateralG) * G;
const mean = (a: number[]): number => a.reduce((x, y) => x + y, 0) / Math.max(1, a.length);

interface Steady {
  status: 'steady' | 'unsteady' | 'spun';
  value: number;
  settleS: number;
  speedMean: number;
  coreTempEndC: number;
}

/** Runs `control(t)` each step until `signal` is steady (two consecutive window means within tolerance) or time is up */
function runToSteady(
  car: F12026CarSim,
  v: number,
  hold: SpeedHold,
  steerAt: (t: number) => number,
  signal: (c: F12026CarSim) => number
): Steady {
  const nWin = Math.round(SS.win / DT);
  const nCheck = Math.round(SS.check / DT);
  const nAvg = Math.round(SS.avg / DT);
  const hist: number[] = [];
  const spd: number[] = [];
  let t = 0;
  let step = 0;
  let status: Steady['status'] = 'unsteady';
  while (t < SS.maxSettle) {
    car.step(DT, { throttle: hold.throttle(car.vxMs), analogSteer: steerAt(t) });
    t += DT;
    step++;
    hist.push(signal(car));
    spd.push(car.vxMs);
    if (bodySlip(car) > SS.spin) {
      status = 'spun';
      break;
    }
    if (step % nCheck === 0 && hist.length >= 2 * nWin) {
      const a = mean(hist.slice(-nWin));
      const b = mean(hist.slice(-2 * nWin, -nWin));
      const vOk = Math.abs(mean(spd.slice(-nWin)) - v) <= SS.tolV && Math.abs(mean(spd.slice(-nWin)) - mean(spd.slice(-2 * nWin, -nWin))) <= SS.tolVd;
      if (Math.abs(a - b) <= SS.tolA * Math.max(Math.abs(a), 1e-9) && vOk) {
        status = 'steady';
        break;
      }
    }
  }
  if (status === 'steady') {
    // Average over the configured window, continuing to run so that the average is of settled running
    const sample: number[] = [];
    for (let k = 0; k < nAvg; k++) {
      car.step(DT, { throttle: hold.throttle(car.vxMs), analogSteer: steerAt(t) });
      t += DT;
      sample.push(signal(car));
      if (bodySlip(car) > SS.spin) {
        status = 'spun';
        break;
      }
    }
    if (status === 'steady') {
      const core = mean(car.vehicle.wheels.map((w) => w.coreTempC));
      return { status, value: mean(sample), settleS: t, speedMean: mean(spd.slice(-nWin)), coreTempEndC: core };
    }
  }
  const core = mean(car.vehicle.wheels.map((w) => w.coreTempC));
  return { status, value: status === 'spun' ? 0 : mean(hist.slice(-nWin)), settleS: t, speedMean: mean(spd.slice(-nWin)), coreTempEndC: core };
}

// ---- lateral limit: golden-section search of the fixed steer for the largest steady lateral acceleration ------------

const LS = {
  lo: need<number>(cfg, 'lateral_search', 'steer_lo'),
  hi: need<number>(cfg, 'lateral_search', 'steer_hi'),
  tol: need<number>(cfg, 'lateral_search', 'steer_tolerance'),
  maxEval: need<number>(cfg, 'lateral_search', 'max_evaluations'),
  rampIn: need<number>(cfg, 'lateral_search', 'ramp_in_s'),
};

interface LatPoint {
  speed: number;
  limit: number;
  steerAtLimit: number;
  evaluations: number;
  status: 'steady' | 'unsteady' | 'spun' | 'no_steady_point';
  coreTempEndC: number;
  settleS: number;
  speedMean: number;
}

function lateralAt(v: number, steer: number): Steady {
  const car = makeCar(v, need<string>(cfg, 'context', 'assist_lateral'));
  return runToSteady(car, v, new SpeedHold(v), (t) => steer * Math.min(1, t / LS.rampIn), ayNow);
}

function lateralLimit(v: number): LatPoint {
  const phi = (Math.sqrt(5) - 1) / 2;
  let a = LS.lo;
  let b = LS.hi;
  let evals = 0;
  const best = { v: -1, steer: NaN, st: 'no_steady_point' as LatPoint['status'], core: NaN, settle: 0, sp: NaN };
  const f = (steer: number): number => {
    evals++;
    const r = lateralAt(v, steer);
    // An unsteady or spun point never counts as a limit; it ranks below every steady point and worse the more steer it took,
    // so the search retreats from the spin side
    const val = r.status === 'steady' ? r.value : -1 - steer;
    if (r.status === 'steady' && val > best.v) Object.assign(best, { v: val, steer, st: r.status, core: r.coreTempEndC, settle: r.settleS, sp: r.speedMean });
    return val;
  };
  let c = b - phi * (b - a);
  let d = a + phi * (b - a);
  let fc = f(c);
  let fd = f(d);
  while (b - a > LS.tol && evals < LS.maxEval) {
    if (fc > fd) {
      b = d;
      d = c;
      fd = fc;
      c = b - phi * (b - a);
      fc = f(c);
    } else {
      a = c;
      c = d;
      fc = fd;
      d = a + phi * (b - a);
      fd = f(d);
    }
  }
  return { speed: v, limit: best.v, steerAtLimit: best.steer, evaluations: evals, status: best.v < 0 ? 'no_steady_point' : best.st, coreTempEndC: best.core, settleS: best.settle, speedMean: best.sp };
}

// ---- straight-line drive and brake ---------------------------------------------------------------------------------

const SL = {
  delay: need<number>(cfg, 'straight_line', 'pedal_delay_s'),
  brakeWin: need<number>(cfg, 'straight_line', 'brake_window_s'),
  driveWin: need<number>(cfg, 'straight_line', 'drive_window_s'),
};

interface PedalPoint {
  speed: number;
  accelMps2: number; // signed: + along the car's travel
  preStatus: Steady['status'];
  /** Mean speed over the measurement window (from the delay after the pedal to the end of the window) */
  meanSpeedMps: number;
}

function pedalRun(v: number, mode: 'brake' | 'drive', steer: (c: F12026CarSim) => number, car?: F12026CarSim, hold?: SpeedHold): PedalPoint {
  const c = car ?? makeCar(v, need<string>(cfg, 'context', 'assist_straight'));
  const h = hold ?? new SpeedHold(v);
  let pre: Steady['status'] = 'steady';
  if (!car) {
    const r = runToSteady(c, v, h, () => 0, (x) => x.vxMs);
    pre = r.status;
  }
  const win = mode === 'brake' ? SL.brakeWin : SL.driveWin;
  let v0 = c.vxMs;
  const windowSpeeds: number[] = [];
  for (let t = 0; t < SL.delay + win; t += DT) {
    if (t < SL.delay) v0 = c.vxMs;
    c.step(DT, mode === 'brake' ? { brake: 1, analogSteer: steer(c) } : { throttle: 1, analogSteer: steer(c) });
    if (t >= SL.delay) windowSpeeds.push(c.vxMs);
  }
  return { speed: v, accelMps2: (c.vxMs - v0) / win, preStatus: pre, meanSpeedMps: mean(windowSpeeds) };
}

// ---- closed-loop lateral hold (PI on achieved lateral acceleration) then full pedal ---------------------------------

const CB = {
  on: need<boolean>(cfg, 'combined', 'enabled'),
  fracs: need<number[]>(cfg, 'combined', 'lateral_fractions'),
  kp: need<number>(cfg, 'combined', 'steer_kp_per_mps2'),
  ki: need<number>(cfg, 'combined', 'steer_ki_per_mps2_s'),
  tol: need<number>(cfg, 'combined', 'tracking_tolerance_mps2'),
  steadyTol: need<number>(cfg, 'combined', 'steady_tolerance_mps2'),
  maxSettle: need<number>(cfg, 'combined', 'max_settle_s'),
  win: need<number>(cfg, 'combined', 'window_s'),
};

interface CombinedPoint {
  speed: number;
  targetFraction: number;
  mode: 'brake' | 'drive';
  held: boolean;
  achievedLateralMps2: number | null;
  achievedFraction: number | null;
  axMps2: number | null;
}

function combinedPoint(v: number, lat: LatPoint, frac: number, mode: 'brake' | 'drive'): CombinedPoint {
  const target = frac * lat.limit;
  const base: CombinedPoint = { speed: v, targetFraction: frac, mode, held: false, achievedLateralMps2: null, achievedFraction: null, axMps2: null };
  const car = makeCar(v, need<string>(cfg, 'context', 'assist_straight'));
  const hold = new SpeedHold(v);
  let integ = 0;
  let steer = frac === 0 ? 0 : lat.steerAtLimit * frac;
  const nWin = Math.round(SS.win / DT);
  const nCheck = Math.round(SS.check / DT);
  const hist: number[] = [];
  let ok = frac === 0;
  for (let t = 0, k = 0; t < CB.maxSettle && !ok; t += DT, k++) {
    const ay = ayNow(car);
    const e = target - ay;
    integ += e * DT;
    steer = clamp(lat.steerAtLimit * frac + CB.kp * e + CB.ki * integ, 0, LS.hi);
    car.step(DT, { throttle: hold.throttle(car.vxMs), analogSteer: steer * Math.min(1, t / LS.rampIn) });
    hist.push(ayNow(car));
    if (bodySlip(car) > SS.spin) return base;
    if (k % nCheck === 0 && hist.length >= 2 * nWin) {
      const a = mean(hist.slice(-nWin));
      const b = mean(hist.slice(-2 * nWin, -nWin));
      if (Math.abs(a - target) <= CB.tol && Math.abs(a - b) <= CB.steadyTol) ok = true;
    }
  }
  if (!ok) return base;
  // Pedal down with the steer held where the loop left it, and the loop kept running on the lateral acceleration
  const fixedSteer = steer;
  const ays: number[] = [];
  let v0 = car.vxMs;
  for (let t = 0; t < SL.delay + CB.win; t += DT) {
    if (t < SL.delay) v0 = car.vxMs;
    car.step(DT, mode === 'brake' ? { brake: 1, analogSteer: fixedSteer } : { throttle: 1, analogSteer: fixedSteer });
    if (t >= SL.delay) ays.push(ayNow(car));
    if (bodySlip(car) > SS.spin) return base;
  }
  const ay = mean(ays);
  return { ...base, held: true, achievedLateralMps2: ay, achievedFraction: ay / lat.limit, axMps2: (car.vxMs - v0) / CB.win };
}

// ====================================================================================================================
// Run
// ====================================================================================================================

if (existsSync(outDir) && readdirSync(outDir).length > 0) fail(`--out-dir ${outDir} is not empty`);
mkdirSync(outDir, { recursive: true });

const t0 = performance.now();
const lat: LatPoint[] = [];
const brake: PedalPoint[] = [];
const drive: PedalPoint[] = [];
const combined: CombinedPoint[] = [];
const timing: Record<string, number> = {};
const lap = (name: string, since: number): number => {
  const n = performance.now();
  timing[name] = (timing[name] ?? 0) + (n - since) / 1000;
  return n;
};
let tick = performance.now();
for (const v of speedKnots) {
  lat.push(lateralLimit(v));
  tick = lap('lateral_s', tick);
}
for (const v of speedKnots) {
  brake.push(pedalRun(v, 'brake', () => 0));
  drive.push(pedalRun(v, 'drive', () => 0));
  tick = lap('straight_line_s', tick);
}
if (CB.on) {
  for (const [i, v] of speedKnots.entries()) {
    if (lat[i].limit <= 0) continue;
    for (const f of CB.fracs) for (const mode of ['brake', 'drive'] as const) combined.push(combinedPoint(v, lat[i], f, mode));
    tick = lap('combined_s', tick);
  }
}
const totalS = (performance.now() - t0) / 1000;

const held = lat.filter((p) => p.limit > 0);
const dropped = lat.filter((p) => p.limit <= 0).map((p) => p.speed);
if (held.length < 2) fail('fewer than two speed knots had a steady lateral limit: ' + JSON.stringify(lat));
// Every knot stays on the speed axis; a value that could not be measured there is null and has a dropped point with its reason
const latArr = lat.map((p) => (p.limit > 0 ? round(p.limit) : null));

// ---- context facts read from the car, never invented ----------------------------------------------------------------
const probe = makeCar(speedKnots[0], need<string>(cfg, 'context', 'assist_lateral'));
const fuelKg = probe.telemetry.fuelKg;
const massKg = probe.vehicle.totalMassKg;
const trackTempC = probe.vehicle.trackTempC;
const airTempC = probe.vehicle.ambientC;
const ersStartJ = probe.vehicle.ersEnergyJ;

const ersMode = need<string>(cfg, 'context', 'ers_mode');
// The initial tyre state as the car has it (read from the wheel state after makeCar wrote it), never copied from the config
const wheels = probe.vehicle.wheels;
const initialSurfaceC = wheels[0].surfaceTempC;
const initialCoreC = wheels[0].coreTempC;
const initialWear = wheels[0].wear;
if (!wheels.every((w) => w.surfaceTempC === initialSurfaceC && w.coreTempC === initialCoreC && w.wear === initialWear)) fail('the four wheels do not start in the same tyre state');
// The contract's context (parc.world.contracts.GgvContext): every key pinned. context_hash is the hash of this object's
// canonical JSON, so every key below is covered by it.
const contractContext = {
  track_id: need<string>(cfg, 'pad', 'id'),
  car_id: need<string>(cfg, 'context', 'car_id'),
  compound_id: need<string>(cfg, 'context', 'compound_id'),
  setup_id: `${need<string>(cfg, 'context', 'setup_id')}+fuel_${fuelKg}kg`,
  aero_mode: need<string>(cfg, 'context', 'aero_mode'),
  track_temperature_c: trackTempC,
  air_temperature_c: airTempC,
  tyre_temperature_c: ctx.tyreT,
  dry: need<boolean>(cfg, 'context', 'dry'),
  fuel_mass_kg: fuelKg,
  vehicle_mass_kg: round(massKg),
  tyre_wear_fraction: initialWear,
  tyre_initial_surface_temperature_c: initialSurfaceC,
  tyre_initial_core_temperature_c: initialCoreC,
  ers_mode: ersMode,
  ers_store_start_mj: round(ersStartJ / 1e6),
  driver_aid_lateral: need<string>(cfg, 'context', 'assist_lateral'),
  driver_aid_straight: need<string>(cfg, 'context', 'assist_straight'),
  wake: need<string>(cfg, 'context', 'wake'),
  straight_mode: need<string>(cfg, 'context', 'straight_mode'),
};
const contextHash = sha(canon(contractContext));
const fullContext = contractContext; // (kept as the name the rest of this file uses)

// ---- hashes ---------------------------------------------------------------------------------------------------------
const upstream = JSON.parse(readFileSync(join(WORLD_ROOT, 'UPSTREAM.json'), 'utf8')) as { pinned_sha: string };
const manifestHash = sha(readFileSync(join(WORLD_ROOT, 'MANIFEST.sha256')));
const carCfg = F12026_SIM_PROFILE.config as unknown as { tyreCompounds: Record<string, unknown>; compoundSlots: Record<string, string> };
const carHash = sha(canon(F12026_SIM_PROFILE.config));
const compoundHash = sha(canon(carCfg.tyreCompounds[carCfg.compoundSlots[ctx.compoundSlot]]));
const trackHash = sha(canon({ id: need<string>(cfg, 'pad', 'id'), length_m: need<number>(cfg, 'pad', 'length_m'), width_m: need<number>(cfg, 'pad', 'width_m'), kind: 'createFlatTestTrack' }));
const avail = { status: 'available', reason: null };
const protocolHash = sha(cfgText);
const requestHash = sha(canon({ protocol_sha256: protocolHash, speeds_mps: speedKnots, context_hash: contextHash }));

const EXTRACT_METHOD =
  'Steady-state lateral limit: per speed knot, a golden-section search over a fixed normalised steer for the largest lateral acceleration the car holds steady at that speed (PI throttle holding speed), on the pinned World physics (F12026CarSim) on a flat level pad.';
const speedList = speedKnots.join(', ');
const TEST_PROTOCOL =
  `Protocol ${need<string>(cfg, 'protocol', 'id')} (config/world/ggv_protocol.yaml, sha256 ${protocolHash}). Speed knots ${speedList} m/s. ` +
  `Steady = two consecutive ${SS.win} s means of lateral acceleration within ${SS.tolA} m/s^2 and speed within ${SS.tolV} m/s; averaged over ${SS.avg} s; a spin (body slip over ${SS.spin} rad) or an unsteady point never counts. ` +
  `Context: flat level pad ${need<number>(cfg, 'pad', 'length_m')} by ${need<number>(cfg, 'pad', 'width_m')} m, no wind, grip multiplier 1; ${fullContext.compound_id} compound, all tyre nodes written to ${ctx.tyreT} deg C at the start as a TEST INITIAL CONDITION (never a race condition), new tyres; ${fuelKg} kg fuel; driver aids ${fullContext.driver_aid_lateral} (lateral) and ${fullContext.driver_aid_straight} (straight line); ERS ${ersMode}; ${fullContext.wake}; ${fullContext.aero_mode} (Straight Mode ${fullContext.straight_mode}). ` +
  `Straight-line drive and brake at zero lateral demand: from the same steady speed hold, full pedal after the pre-roll; brake is the mean deceleration over ${SL.brakeWin} s starting ${SL.delay} s after the pedal with ABS on (${fullContext.driver_aid_straight}); drive is the mean acceleration over ${SL.driveWin} s starting ${SL.delay} s after the pedal with traction control on and ERS ${ersMode} with a full store, so it is conditional on that electrical state; drive is the net acceleration and is negative where drag exceeds drive. ` +
  `Drive or brake combined with lateral demand is NOT measured as a 2-D table here: it is taken as the planner's friction ellipse (exponent ${need<number>(cfg, 'ellipse', 'exponent')}), declared in envelope.combined_demand as an ASSUMPTION. The closed-loop combined points that were run are raw diagnostics in the sidecar, with the ellipse check against them. ` +
  `A point's achieved mean speed is the mean over its measurement window; the knot is nominal to the speed tolerance.`;
const UNCERTAINTY =
  (dropped.length ? `Lateral limit at ${dropped.join(', ')} m/s is null: no steady lateral point was found there (the car cannot hold the knot speed at its lateral limit within tolerance); the dropped point says so, and the straight-line values at that knot are still measured. ` : '') + 'Deterministic (no random draw): the same inputs give byte-identical output. Lateral limits are steady-state maxima on one context only; sensitivity to tyre temperature, fuel and compound (2 to 4 percent per key in the W1 draft) is not carried, and the unit of uncertainty from the search is the steer tolerance. The model is MODELLED and not validated against real cars. Tyre temperature drifts during a run; the end-of-point core temperature is in the sidecar.';

const DROPPED_LATERAL = 'no steady lateral point: the car cannot hold the knot speed at its lateral limit within tolerance';
const droppedStraight = (status: string): string => `the speed-hold pre-roll did not reach a steady state (${status}), so the straight-line figure is not trusted`;
const point = (component: string, speed: number, meanSpeed: number | null, reason: string | null) => ({
  component,
  speed_mps: speed,
  target_lateral_fraction: null,
  achieved_lateral_fraction: null,
  achieved_mean_speed_mps: meanSpeed === null ? null : round(meanSpeed),
  status: reason === null ? 'measured' : 'dropped',
  reason,
});
const straightOk = (p: PedalPoint): boolean => p.preStatus === 'steady';
const points = [
  ...lat.map((p) => (p.limit > 0 ? point('lateral_max_mps2', p.speed, p.speedMean, null) : point('lateral_max_mps2', p.speed, null, DROPPED_LATERAL))),
  ...drive.map((p) => (straightOk(p) ? point('straight_drive_ax_mps2', p.speed, p.meanSpeedMps, null) : point('straight_drive_ax_mps2', p.speed, null, droppedStraight(p.preStatus)))),
  ...brake.map((p) => (straightOk(p) ? point('straight_brake_ax_mps2', p.speed, p.meanSpeedMps, null) : point('straight_brake_ax_mps2', p.speed, null, droppedStraight(p.preStatus)))),
];

const envelope = {
  dimensionality: 'per_speed_pure',
  speed_mps: speedKnots,
  lateral_max_mps2: latArr,
  lateral_fraction: null,
  drive_ax_mps2: null,
  brake_ax_mps2: null,
  straight_drive_ax_mps2: drive.map((p) => (straightOk(p) ? round(p.accelMps2) : null)),
  straight_brake_ax_mps2: brake.map((p) => (straightOk(p) ? round(-p.accelMps2) : null)),
  components: {
    lateral_max_mps2: avail,
    drive_ax_mps2: { status: 'unavailable_in_world', reason: 'the pinned World exposes no drive authority as a function of lateral demand; see straight_drive_ax_mps2 and combined_demand' },
    brake_ax_mps2: { status: 'unavailable_in_world', reason: 'the pinned World exposes no brake authority as a function of lateral demand; see straight_brake_ax_mps2 and combined_demand' },
    straight_drive_ax_mps2: avail,
    straight_brake_ax_mps2: avail,
  },
  points,
  combined_demand: {
    kind: 'friction_ellipse',
    exponent: need<number>(cfg, 'ellipse', 'exponent'),
    status: 'ASSUMED',
    note: 'Drive or brake authority at lateral fraction r is taken as the straight-line value times (1 - r^e)^(1/e) with e the exponent, the World planner\'s own assumption (src/lib/sim/ai/speed-plan.ts:37-45). It is not measured here; closed-loop combined points are raw diagnostics in the sidecar.',
  },
  lateral_load_trend_note: null,
};

const doc = {
  manifest: {
    schema_version: '1.0',
    conventions_version: need<string>(cfg, 'protocol', 'conventions_version'),
    export_kind: 'capability',
    provenance: { label: 'MODELLED', origin: 'world', caveat: need<string>(cfg, 'provenance', 'caveat') },
    world_commit: upstream.pinned_sha,
    world_manifest_hash: { hash: manifestHash, availability: avail },
    config_hashes: {
      car: { hash: carHash, availability: avail },
      track: { hash: trackHash, availability: avail },
      rules: { hash: null, availability: { status: 'not_yet_exported', reason: 'the pinned World reads no rules bundle; W2 adds it' } },
      compound: { hash: compoundHash, availability: avail },
      driver_style: { hash: null, availability: { status: 'unavailable_in_world', reason: 'a capability sweep has no driver' } },
    },
    seed: null,
    timestep_s: round(DT),
    trace_sample_interval_s: null,
    exporter: { id: need<string>(cfg, 'protocol', 'exporter_id'), version: need<string>(cfg, 'protocol', 'exporter_version') },
    run_linkage: { run_id: null, request_hash: requestHash, reason: 'a W1 capability sweep has no run record yet; it is linked by request_hash only' },
    race_id: null,
    track_id: fullContext.track_id,
    tables: null,
    resource_channels: [],
    replay: null,
  },
  context: contractContext,
  conservative_context_free: false,
  context_free_statement: null,
  context_hash: contextHash,
  extraction: { method: EXTRACT_METHOD, test_protocol: TEST_PROTOCOL, uncertainty_coverage_note: UNCERTAINTY },
  envelope,
};

const sidecar = {
  kind: 'ggv_sidecar',
  note: 'Not part of the contract: raw diagnostic points only (the lateral search detail and the closed-loop combined points with the ellipse check). Everything the contract document states, including straight-line drive and brake, dropped knots and achieved mean speeds, is in ggv_capability.json. MODELLED, same context hash.',
  context_hash: contextHash,
  speed_mps: speedKnots,
  straight_line_pre_roll_status: brake.map((p, i) => `${p.preStatus}/${drive[i].preStatus}`),
  lateral: lat.map((p) => ({ speed_mps: p.speed, limit_mps2: round(p.limit), steer_at_limit: round(p.steerAtLimit), evaluations: p.evaluations, status: p.status, at_steer_bound: p.steerAtLimit >= LS.hi - LS.tol, mean_speed_mps: round(p.speedMean), settle_s: round(p.settleS), core_temp_end_c: round(p.coreTempEndC) })),
  combined: combined.map((p) => ({ speed_mps: p.speed, mode: p.mode, target_fraction: p.targetFraction, held: p.held, achieved_lateral_mps2: p.achievedLateralMps2 === null ? null : round(p.achievedLateralMps2), achieved_fraction: p.achievedFraction === null ? null : round(p.achievedFraction), ax_mps2: p.axMps2 === null ? null : round(p.axMps2) })),
  ellipse_check: {
    note: 'The friction ellipse is declared as an ASSUMPTION in ggv_capability.json (envelope.combined_demand). This is the prediction of that assumption against the measured combined points, to show how far it holds.',
    exponent: need<number>(cfg, 'ellipse', 'exponent'),
    formula: 'longitudinal capacity at lateral fraction r = straight-line capacity * (1 - r^e)^(1/e)',
    ellipse_prediction_mps2: combined.filter((p) => p.held && p.achievedFraction !== null).map((p) => {
      const i = speedKnots.indexOf(p.speed);
      const straight = p.mode === 'brake' ? -brake[i].accelMps2 : drive[i].accelMps2;
      const e = need<number>(cfg, 'ellipse', 'exponent');
      const pred = straight * Math.pow(Math.max(0, 1 - Math.pow(p.achievedFraction as number, e)), 1 / e);
      return { speed_mps: p.speed, mode: p.mode, achieved_fraction: round(p.achievedFraction as number), predicted_mps2: round(pred), measured_mps2: round(p.mode === 'brake' ? -(p.axMps2 as number) : (p.axMps2 as number)) };
    }),
  },
};

// ---- comparison with the World's built-in row (a finding, never copied into the export) -----------------------------
const builtin = GGV_TABLES['f12026-car'];
function builtinAt(arr: readonly number[], v: number): number {
  const xs = builtin.speedsMs;
  if (v <= xs[0]) return arr[0];
  if (v >= xs[xs.length - 1]) return arr[arr.length - 1];
  let i = 1;
  while (xs[i] < v) i++;
  return arr[i - 1] + ((arr[i] - arr[i - 1]) * (v - xs[i - 1])) / (xs[i] - xs[i - 1]);
}
const pct = (m: number, b: number): number | null => (b === 0 ? null : round(((m - b) / b) * 100));
const comparison = {
  kind: 'ggv_vs_builtin',
  note: "A World finding: the built-in GGV_TABLES['f12026-car'] row (src/lib/sim/ai/ggv.ts:28) read at run time against what this harness measured at the same knots, same code. The built-in row is not used in the export.",
  context_hash: contextHash,
  builtin_row_sha256: sha(canon(builtin)),
  builtin_row_header: 'src/lib/sim/ai/ggv.ts:27 says measured 2026-11-07, warm tyres, half fuel, default setup',
  knots: speedKnots.map((v, i) => {
    const bl = builtinAt(builtin.latG, v) * G;
    const bb = builtinAt(builtin.brakeG, v) * G;
    const ba = builtinAt(builtin.accelG, v) * G;
    return {
      speed_mps: v,
      lateral: lat[i].limit > 0 ? { measured_mps2: round(lat[i].limit), builtin_mps2: round(bl), difference_pct: pct(lat[i].limit, bl) } : { measured_mps2: null, builtin_mps2: round(bl), difference_pct: null },
      brake: { measured_mps2: round(-brake[i].accelMps2), builtin_mps2: round(bb), difference_pct: pct(-brake[i].accelMps2, bb) },
      drive: { measured_mps2: round(drive[i].accelMps2), builtin_mps2: round(ba), difference_pct: pct(drive[i].accelMps2, ba) },
    };
  }),
};

function write(name: string, body: unknown): void {
  const p = join(outDir as string, name);
  writeFileSync(p + '.tmp', JSON.stringify(body, null, 1) + '\n');
  renameSync(p + '.tmp', p);
}
write('ggv_capability.json', doc);
write('ggv_sidecar.json', sidecar);
write('ggv_vs_builtin.json', comparison);
write('runtime.json', { note: 'wall-clock seconds on this machine; not deterministic; one context', context_hash: contextHash, total_s: Number(totalS.toFixed(2)), by_part_s: Object.fromEntries(Object.entries(timing).map(([k, v]) => [k, Number(v.toFixed(2))])) });
for (const f of ['ggv_capability.json', 'ggv_sidecar.json', 'ggv_vs_builtin.json']) {
  process.stdout.write(`${sha(readFileSync(join(outDir as string, f)))}  ${f}\n`);
}
process.stdout.write(`runtime ${totalS.toFixed(1)} s for 1 context (${speedKnots.length} speeds)\n`);
