/**
 * Parc Fermé diagnostic: why do AI cars spin and crash in a long World race, and does the rules profile cause it?
 *
 *   node --disable-warning=THREE_CJS_DEPRECATED --import tsx scripts/parc/diag-stability.ts \
 *     [--track rwanda_official_short] [--laps 5] [--cars 12] [--seed 2] [--rules off|on] [--revert caps,hooks,fuel,compounds,ers_lap] \
 *     [--out FILE.json] [--history-s 5]
 *
 * Runs the same race as race-export.ts (SKILL 70, learning off, damage reduced, f12026-car, pace grid) but writes no replay. It only
 * reads: after each field update it samples every car at 20 Hz into a ring buffer, and when a car's AI control enters `spinning`
 * it saves the 5 s before (and 2 s after) with the cause it can see (a knock/contact first, or the driver's own slide).
 *
 * `--rules on` is rules_2026_v1 exactly as race-export installs it. `--revert` undoes parts of it to bisect (this file only; the
 * profile is not edited): caps (MGU-K deploy tables and torque clip), ers_lap (per-lap deploy/harvest limits), compounds (the
 * ASSUMED tyre profiles), hooks (DC-bus cap, bus efficiencies, extra-is-recharge), fuel (the race start fuel offset).
 *
 * The stability counts (spins, contacts, wall hits, marshal recoveries, retirements) are the World's own counters; see `summary`.
 * Every number written is MODELLED (World output); the thresholds in this file are ASSUMED diagnostics, not rules.
 */
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { DEFAULT_TRACK_ID, getActiveTrackData, setActiveTrack, type BuiltTrackData, type RawTrackJson } from '../../src/lib/track-data';
import { F12026CarSim, F12026_SIM_PROFILE, type CarSimProfile } from '../../src/lib/sim/f12026-car/F12026CarSim';
import { AI_DRIVERS, AiOpponentField, aiDriversFor, type AiDriverDef } from '../../src/lib/sim/ai-opponents';
import { TrackEnvironment } from '../../src/lib/sim/track-environment';
import { DEFAULT_SESSION_CONDITIONS } from '../../src/lib/sim/weather';
import { FUEL_LOAD } from '../../src/lib/sim/car-setup';
import { loadGlbGeometry } from '../lib/glb-geometry';
import { loadRulesProfile } from './rules-profile';
import { planGripScale } from './plan-grip';
import { createTrafficSafety, loadTrafficSafetyTuning } from './traffic-safety';

const argv = process.argv.slice(2);
const opt = (name: string, d: string): string => {
  const i = argv.indexOf(`--${name}`);
  return i >= 0 && argv[i + 1] !== undefined ? argv[i + 1] : d;
};
const trackId = opt('track', DEFAULT_TRACK_ID);
const laps = Math.max(1, Number(opt('laps', '5')));
const nCars = Math.max(1, Math.min(12, Number(opt('cars', '12'))));
const seed = Number(opt('seed', '2'));
const rulesMode = opt('rules', 'off');
/** `--fuel KG`: the rules profile's race start fuel replaced by this (bisect; the profile's own is the ASSUMED 84 kg) */
const fuelOverride = argv.includes('--fuel') ? Number(opt('fuel', 'NaN')) : null;
/**
 * `--plan-aware`: a runtime emulation (this file only, nothing in world/src is edited) of the proposed fix in .parc/handoff/PROPOSED_SPIN_FIX.diff:
 * the AI's drive plan is built on the grip the car has now, not the new-tyre, 35 kg grip of src/lib/sim/ai/ggv.ts. The plan grip is
 * scaled by `planGripScale` (plan-grip.ts: the compound's wear curve at the tyre's wear, and the fuel above 35 kg).
 */
const planAware = argv.includes('--plan-aware');
/** `--learning`: the AI's per-corner learning on (the game's default and race-headless's; race-export.ts runs it off) */
const learning = argv.includes('--learning');
/** `--traffic-safety on|off` (default off): the hook of traffic-safety.ts on `field.raceEvents` */
const trafficSafety = opt('traffic-safety', 'off') === 'on';
/** `--grid pace|qualifying` (race-export.ts: pace; the game's default AI grid: qualifying) and `--aggression clean|normal|hard` (the race setup's offset, `AiOpponentField.aggressionAdd`; game default normal = 0) */
const gridOrder = opt('grid', 'pace') as 'pace' | 'qualifying';
const aggressionName = opt('aggression', 'normal');
const AGGR: Record<string, number> = { clean: -0.5, normal: 0, hard: 0.4 };
if (!(aggressionName in AGGR) || (gridOrder !== 'pace' && gridOrder !== 'qualifying')) throw new Error('--grid is pace|qualifying and --aggression clean|normal|hard');
const revert = new Set(opt('revert', '').split(',').filter(Boolean));
const outPath = opt('out', '');
/** `invented`: race-export.ts's field (the 5 upstream drivers, then made-up ones down to pace 0.898); `upstream`: aiDriversFor (the game's own field, at most 11 cars) */
const fieldKind = opt('field', 'invented');
if (fieldKind !== 'invented' && fieldKind !== 'upstream') throw new Error('--field is invented or upstream');
if (fieldKind === 'upstream' && nCars > 11) throw new Error('the upstream field has 11 AI drivers at most');
const historyS = Number(opt('history-s', '5'));
const SKILL = 70; // as race-export.ts
const DT = 1 / 120;
const SAMPLE_EVERY = 6; // 20 Hz
if (rulesMode !== 'off' && rulesMode !== 'on') throw new Error('--rules is off or on');
for (const r of revert) if (!['caps', 'hooks', 'fuel', 'compounds', 'ers_lap'].includes(r)) throw new Error(`--revert ${r} is not caps|hooks|fuel|compounds|ers_lap`);

process.chdir(resolve(__dirname, '..', '..'));
setActiveTrack(trackId, JSON.parse(readFileSync(`public/tracks/${trackId}/track_data.json`, 'utf8')) as RawTrackJson);
const track: BuiltTrackData = getActiveTrackData(1200);
const L = track.totalLengthM;
const root = loadGlbGeometry(`public${track.meshUrl}`);

// ---- the car profile: stock, the full rules profile, or the rules profile with some parts undone
const rp = rulesMode === 'on' ? loadRulesProfile() : null;
let profile: CarSimProfile | undefined;
let install: ((s: F12026CarSim) => void) | null = null;
if (rp) {
  if (revert.size === 0 && fuelOverride === null) {
    profile = rp.profile;
    install = (s) => rp.install(s);
  } else {
    const stock = structuredClone(F12026_SIM_PROFILE.config) as CarSimProfile['config'];
    const cfg = structuredClone(rp.profile.config) as CarSimProfile['config'];
    if (revert.has('caps')) {
      for (const k of Object.keys(cfg.performanceModes) as Array<keyof typeof cfg.performanceModes>) cfg.performanceModes[k] = stock.performanceModes[k];
      cfg.ers.torqueLut = stock.ers.torqueLut;
      cfg.ers.coastLut = stock.ers.coastLut;
    }
    if (revert.has('compounds')) cfg.tyreCompounds = stock.tyreCompounds;
    if (revert.has('ers_lap')) {
      cfg.ers.deployPerLapJ = stock.ers.deployPerLapJ;
      cfg.ers.harvestPerLapJ = stock.ers.harvestPerLapJ;
    }
    profile = { ...F12026_SIM_PROFILE, config: cfg } as CarSimProfile;
    const f = rp.facts as Record<string, number | string | boolean | null>;
    const busF = { motorDeploy: Number(f.ers_motor_deploy_efficiency_fraction), storeDeploy: Number(f.ers_store_deploy_efficiency_fraction), motorHarvest: Number(f.ers_motor_harvest_efficiency_fraction), storeHarvest: Number(f.ers_store_harvest_efficiency_fraction), controllerFactor: Number(f.ers_bus_controller_factor) };
    const minSpeed = Number(f.ers_min_speed_standing_start_kph);
    const startFuel = fuelOverride ?? Number(f.race_start_fuel_kg);
    install = (sim) => {
      const v = sim.vehicle;
      if (!revert.has('hooks')) {
        let latched = false;
        v.ersCapDcW = (speedKmh, _p, mode) => {
          if (!latched) {
            if (speedKmh < minSpeed) return 0;
            latched = true;
          }
          return 1000 * rp.rules.capKw(speedKmh, { overtake: mode === 'PSH' });
        };
        v.ersBus = { ...busF };
        v.extraEnergyIsRecharge = true;
      }
      if (!revert.has('fuel')) {
        const chassis = (sim as unknown as { chassis: Parameters<F12026CarSim['applyChassisSetup']>[0] }).chassis;
        sim.applyChassisSetup({ ...chassis, fuelDeltaKg: startFuel - FUEL_LOAD['f12026-car'].defaultKg });
      }
    };
  }
}
const template = new F12026CarSim(track, root, profile);
if (planAware) {
  interface PlanCar { pace: number; ai: F12026CarSim | null }
  const proto = AiOpponentField.prototype as unknown as { refreshPlan: (car: PlanCar) => void };
  const orig = proto.refreshPlan;
  proto.refreshPlan = function (this: unknown, car: PlanCar): void {
    const k = car.ai instanceof F12026CarSim ? planGripScale(car.ai) : 1;
    const p = car.pace;
    car.pace = p * Math.sqrt(k); // the plan's grip is planGrip x pace^2 x ...
    try {
      orig.call(this, car);
    } finally {
      car.pace = p;
    }
  };
}

function drivers(n: number): AiDriverDef[] {
  const out = AI_DRIVERS.slice(0, n);
  const palette = ['#52e252', '#ff87bc', '#6692ff', '#ffd700', '#c0c0c0', '#00a19c', '#9b0000'];
  for (let i = out.length; i < n; i++) out.push({ code: `A${String(i + 1).padStart(2, '0')}`, teamColorHex: palette[i % palette.length], pace: 0.947 - 0.007 * (i - 4), aggression: ((i * 37) % 10) / 10 - 0.5 });
  return out;
}

const env = new TrackEnvironment(track, { ...DEFAULT_SESSION_CONDITIONS, weather: 'clear' });
const field = new AiOpponentField(track, template, fieldKind === 'upstream' ? aiDriversFor(nCars) : drivers(nCars), env, { skill: SKILL, seed, learning, spectate: true, trackId, gridOrder, damage: 'reduced' });
field.aggressionAdd = AGGR[aggressionName];
const tsHook = trafficSafety ? createTrafficSafety(loadTrafficSafetyTuning(), L) : null;
if (tsHook) (field as unknown as { raceEvents: unknown }).raceEvents = tsHook;
field.raceLaps = laps;
field.startRace(true);
if (install) for (const s of field.sims()) install(s as F12026CarSim);

// ---- read-only views (bracket access, as race-export.ts does)
interface CarView {
  code: string;
  sim: F12026CarSim;
  clock: { distM: number; lapsDone: number; finishTimeS: number | null };
  stats: { spins: number; contacts: number; wallHits: number; marshalRecoveries: number; stuckRecoveries: number; offTracks: number; lapTimesMs: number[] };
  control: { mode: string } | null;
  contact: boolean;
  retired: boolean;
  retiredAtS?: number | null;
  removed: boolean;
  damage: { suspension: number[]; terminal: boolean };
  biasM: number;
}
const cars = field['cars'] as unknown as CarView[];
if (!Array.isArray(cars) || cars.length !== nCars) throw new Error('diag: cannot read the field cars');

interface Sample {
  t: number;
  lap: number;
  s: number;
  v: number;
  vy: number;
  capMs: number;
  thr: number;
  brk: number;
  steer: number;
  yawRate: number;
  roadYawRate: number;
  mguKw: number;
  aero: string;
  gear: number;
  tyreC: number[];
  wearPct: number[];
  gripF: number[];
  slip: number[];
  brakeC: number;
  mode: string;
  contact: boolean;
  gapAheadM: number | null;
  gapBehindM: number | null;
  lateralM: number;
  biasM: number;
  latG: number;
  lonG: number;
}
const wrapHalf = (d: number): number => ((((d + L / 2) % L) + L) % L) - L / 2;
const r2 = (x: number): number => Math.round(x * 100) / 100;
const r1 = (x: number): number => Math.round(x * 10) / 10;

function sampleOf(k: number, t: number): Sample {
  const c = cars[k];
  const sim = c.sim;
  const tel = sim.telemetry;
  const smp = track.getSampleAtDistance(sim.sMeters);
  let ahead: number | null = null;
  let behind: number | null = null;
  for (let j = 0; j < cars.length; j++) {
    if (j === k || cars[j].removed) continue;
    const d = wrapHalf(cars[j].sim.sMeters - sim.sMeters);
    if (d >= 0 && (ahead === null || d < ahead)) ahead = d;
    if (d < 0 && (behind === null || -d < behind)) behind = -d;
  }
  return {
    t: r2(t),
    lap: c.clock.lapsDone + 1,
    s: r1(((sim.sMeters % L) + L) % L),
    v: r2(sim.vxMs),
    vy: r2(sim.vyMs),
    capMs: Number.isFinite(sim.aiSpeedCapMs ?? Infinity) ? r1(sim.aiSpeedCapMs as number) : -1,
    thr: r2(tel.throttle),
    brk: r2(tel.brake),
    steer: r2(tel.steering),
    yawRate: r2(sim.yawRateRadS),
    roadYawRate: r2(sim.vxMs * smp.curvature),
    mguKw: r1(tel.mgukPowerKw),
    aero: tel.activeAeroMode,
    gear: tel.gear,
    tyreC: tel.tireTempsC.map(r1),
    wearPct: tel.tireWearPct.map(r2),
    gripF: tel.tireGripFactor.map(r2),
    slip: tel.tireSlipRatio.map(r2),
    brakeC: r1(Math.max(...tel.brakeTempsC)),
    mode: c.control?.mode ?? 'none',
    contact: c.contact,
    gapAheadM: ahead === null ? null : r1(ahead),
    gapBehindM: behind === null ? null : r1(behind),
    lateralM: r2(sim.lateralOffsetM),
    biasM: r2(c.biasM ?? 0),
    latG: r2(tel.lateralG),
    lonG: r2(tel.longitudinalG),
  };
}

const ringLen = Math.ceil(historyS * 20);
const ring: Sample[][] = cars.map(() => []);
interface SpinEvent {
  code: string;
  atS: number;
  lap: number;
  lapDistM: number;
  speedMps: number;
  /** What the control was doing just before: `racing` = the driver's own slide, `startled` = after a knock (contact or wall) */
  priorMode: string;
  contactWithin1S: boolean;
  before: Sample[];
  after: Sample[];
  pendingAfter: number;
}
const spinEvents: SpinEvent[] = [];
const pending: SpinEvent[] = [];
const prevMode: string[] = cars.map(() => 'racing');
const lastContactT: number[] = cars.map(() => -Infinity);
const prevContacts: number[] = cars.map(() => 0);
const speedBins: number[][] = Array.from({ length: Math.ceil(L / 10) }, () => []);
const retiredAt = new Map<string, number>();
/** One row per contact a car's own counter takes: who, where, how fast the two were closing, and what the other car was doing (read-only) */
const contactLog: { t: number; code: string; other: string | null; lap: number; lapDistM: number; closingMps: number; dsM: number | null; dLatM: number | null; selfV: number; otherV: number | null; selfMode: string; otherMode: string | null }[] = [];
const ownYawSpin: { code: string; atS: number; lapDistM: number; kind: string }[] = [];
const ownYawActive = cars.map(() => false);

let t = 0;
const limitS = 30 + laps * 180;
const raceOver = (): boolean => cars.every((c) => c.clock.finishTimeS !== null || c.retired);
let step = 0;
while (field.phase !== 'finished' && t < limitS && !(field.phase !== 'lights' && raceOver())) {
  env.update(DT, field.sims());
  field.update(DT);
  t += DT;
  if (field.phase === 'lights') continue;
  step++;
  const now = field.timeS;
  for (let k = 0; k < cars.length; k++) {
    const c = cars[k];
    if (c.retired && !retiredAt.has(c.code)) retiredAt.set(c.code, now);
    if (c.stats.contacts > prevContacts[k]) {
      let best = -1;
      let bestD = 1e9;
      for (let j = 0; j < cars.length; j++) {
        if (j === k || cars[j].removed) continue;
        const dd = Math.abs(wrapHalf(cars[j].sim.sMeters - c.sim.sMeters));
        if (dd < bestD) {
          bestD = dd;
          best = j;
        }
      }
      const o = best >= 0 && bestD < 12 ? cars[best] : null;
      contactLog.push({ t: r1(now), code: c.code, other: o?.code ?? null, lap: c.clock.lapsDone + 1, lapDistM: r1(((c.sim.sMeters % L) + L) % L), closingMps: o ? r1(c.sim.vxMs - o.sim.vxMs) : 0, dsM: o ? r1(wrapHalf(o.sim.sMeters - c.sim.sMeters)) : null, dLatM: o ? r1(o.sim.lateralOffsetM - c.sim.lateralOffsetM) : null, selfV: r1(c.sim.vxMs), otherV: o ? r1(o.sim.vxMs) : null, selfMode: c.control?.mode ?? 'none', otherMode: o?.control?.mode ?? null });
      lastContactT[k] = now;
      prevContacts[k] = c.stats.contacts;
    }
    const mode = c.control?.mode ?? 'none';
    // the same independent slide test as a driver's own spin, written here: reverse motion or a yaw rate far from the road's
    const sim = c.sim;
    const yawErr = Math.abs(sim.yawRateRadS - sim.vxMs * track.getSampleAtDistance(sim.sMeters).curvature);
    const speed = Math.hypot(sim.vxMs, sim.vyMs);
    const slipRad = speed > 5 ? Math.abs(Math.atan2(sim.vyMs, Math.max(0.1, Math.abs(sim.vxMs)))) + (sim.vxMs < 0 ? Math.PI / 2 : 0) : 0;
    const off = speed > 12 && (slipRad > 0.42 || yawErr > 1.6 || sim.vxMs < 0);
    if (off && !ownYawActive[k]) ownYawSpin.push({ code: c.code, atS: r1(now), lapDistM: r1(((sim.sMeters % L) + L) % L), kind: sim.vxMs < 0 ? 'reverse' : slipRad > 0.42 ? 'slip>0.42' : 'yawErr>1.6' });
    ownYawActive[k] = off;
    if (step % SAMPLE_EVERY === 0 && !c.retired && c.clock.finishTimeS === null) {
      const smp = sampleOf(k, now);
      const rg = ring[k];
      rg.push(smp);
      if (rg.length > ringLen) rg.shift();
      if (c.clock.lapsDone >= 1 && mode === 'racing' && speed > 5) speedBins[Math.floor(smp.s / 10) % speedBins.length].push(smp.v);
      for (const p of pending) if (p.code === c.code && p.pendingAfter > 0) {
        p.after.push(smp);
        p.pendingAfter--;
      }
    }
    if (mode === 'spinning' && prevMode[k] !== 'spinning') {
      const smp = sampleOf(k, now);
      const ev: SpinEvent = {
        code: c.code,
        atS: r1(now),
        lap: c.clock.lapsDone + 1,
        lapDistM: smp.s,
        speedMps: smp.v,
        priorMode: prevMode[k],
        contactWithin1S: now - lastContactT[k] < 1,
        before: [...ring[k]],
        after: [],
        pendingAfter: 40,
      };
      spinEvents.push(ev);
      pending.push(ev);
    }
    prevMode[k] = mode;
  }
}
const report = field.report();

// ---- analysis
const median = (a: number[]): number => {
  if (a.length === 0) return NaN;
  const s = [...a].sort((x, y) => x - y);
  return s[Math.floor(s.length / 2)];
};
const normal = (sM: number): number => median(speedBins[Math.floor(sM / 10) % speedBins.length]);
const own = spinEvents.filter((e) => e.priorMode === 'racing' && !e.contactWithin1S);
const clusters = new Map<number, number>();
for (const e of spinEvents) clusters.set(Math.floor(e.lapDistM / 100) * 100, (clusters.get(Math.floor(e.lapDistM / 100) * 100) ?? 0) + 1);
const brief = (e: SpinEvent) => {
  const pre = e.before;
  const first = pre[0];
  const last = pre[pre.length - 1];
  const nrm = normal(e.lapDistM);
  const aeroSwitches = pre.reduce((n, s, i) => n + (i > 0 && s.aero !== pre[i - 1].aero ? 1 : 0), 0);
  const peakOver = Math.max(...pre.map((s) => s.v - normal(s.s)).filter(Number.isFinite), -999);
  const overCap = Math.max(...pre.filter((s) => s.capMs > 0).map((s) => s.v - s.capMs), -999);
  return {
    code: e.code,
    atS: e.atS,
    lap: e.lap,
    lapDistM: e.lapDistM,
    speedAtSpin: e.speedMps,
    normalSpeedHere: r1(nrm),
    priorMode: e.priorMode,
    contactWithin1S: e.contactWithin1S,
    maxOverNormalMps: r1(peakOver),
    maxOverAiCapMps: r1(overCap),
    aeroSwitchesInWindow: aeroSwitches,
    aeroFirstLast: [first?.aero, last?.aero],
    meanThrottle: r2(pre.reduce((a, s) => a + s.thr, 0) / Math.max(1, pre.length)),
    maxDeployKw: Math.max(...pre.map((s) => s.mguKw)),
    tyreC: last?.tyreC,
    wearPct: last?.wearPct,
    minGrip: last ? Math.min(...last.gripF) : null,
    gapAheadM: last?.gapAheadM ?? null,
    gapBehindM: last?.gapBehindM ?? null,
    biasM: last?.biasM,
    lateralM: last?.lateralM,
  };
};
const summary = {
  inputs: { field: fieldKind, track: trackId, laps, cars: nCars, seed, skill: SKILL, rules: rulesMode, revert: [...revert], fuelKg: fuelOverride, planAware, trafficSafety, grid: gridOrder, aggression: aggressionName, damage: 'reduced', learning, label: 'MODELLED (World run); thresholds ASSUMED diagnostics' },
  raceTimeS: r1(field.timeS),
  perCar: report.cars.map((c) => ({ code: c.code, pace: c.pace, retired: c.retired, retiredAtS: retiredAt.get(c.code) ?? null, distM: Math.round(c.distM), finishTimeS: c.finishTimeS, spins: c.stats.spins, contacts: c.stats.contacts, wallHits: c.stats.wallHits, marshal: c.stats.marshalRecoveries, stuck: c.stats.stuckRecoveries, offTracks: c.stats.offTracks, mistakes: c.stats.mistakes, damagePct: Math.round(c.damage * 100) })),
  totals: {
    spins: report.cars.reduce((n, c) => n + c.stats.spins, 0),
    spinsAfterKnock: spinEvents.filter((e) => e.priorMode === 'startled' || e.contactWithin1S).length,
    spinsOwn: own.length,
    contacts: report.cars.reduce((n, c) => n + c.stats.contacts, 0),
    wallHits: report.cars.reduce((n, c) => n + c.stats.wallHits, 0),
    marshalRecoveries: report.cars.reduce((n, c) => n + c.stats.marshalRecoveries, 0),
    stuckRecoveries: report.cars.reduce((n, c) => n + c.stats.stuckRecoveries, 0),
    retired: report.cars.filter((c) => c.retired).length,
    passes: report.cars.reduce((n, c) => n + c.stats.passes, 0),
    trafficSafety: tsHook ? tsHook.stats() : null,
    penalties: report.raceControl.filter((m) => m.kind === 'penalty').length,
    independentSlideEvents: ownYawSpin.length,
  },
  contactLog,
  spinClusters100m: [...clusters.entries()].sort((a, b) => a[0] - b[0]).map(([m, n]) => ({ fromM: m, n })),
  spinBriefs: spinEvents.map(brief),
  independentSlides: ownYawSpin.slice(0, 80),
  raceControlSample: report.raceControl.filter((m) => m.kind === 'penalty' || m.kind === 'retired').slice(0, 40),
};
const full = { ...summary, spinTraces: spinEvents.slice(0, 40).map((e) => ({ code: e.code, atS: e.atS, lapDistM: e.lapDistM, before: e.before, after: e.after })) };
if (outPath) {
  mkdirSync(dirname(resolve(outPath)), { recursive: true });
  writeFileSync(outPath, JSON.stringify(full));
  writeFileSync(outPath.replace(/\.json$/, '') + '.summary.json', JSON.stringify(summary, null, 1));
}
console.log(JSON.stringify({ inputs: summary.inputs, raceTimeS: summary.raceTimeS, totals: summary.totals, spinClusters100m: summary.spinClusters100m }));
