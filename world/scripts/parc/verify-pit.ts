/**
 * Checks the abstract pit stop (pit-stop.ts), the plan (pit-plan.ts) and the tyre-set legality (tyre-sets.ts), W3 stream 2.
 *
 *   npx tsx scripts/parc/verify-pit.ts                  run every check, exit 1 on a failure
 *   npx tsx scripts/parc/verify-pit.ts --cases <file>   print the legality findings of a fixture (parity with tyre_legality.py)
 *
 * Expected numbers are worked out by hand: lane 5340 - 5086 + 346 = 600 m; 600 m at 80 km/h = 27.0 s; stationary 2.5 s ASSUMED.
 * The cars here are synthetic (position, speed, lap clock): no World physics. The end-to-end run needs the hook diff applied.
 */
import { readFileSync } from 'node:fs';
import { checkUsage, type TyreRules } from './tyre-sets';
import { PitPlanRefusal, validatePlan } from './pit-plan';
import { PitController, lapBoundaryM, counterfactualFromMarks, derivePitConfig, laneSamples, laneTimeS, loadPitDefaults, mergeBlockers, type CarPlan, type PitCarView, type PitConfig } from './pit-stop';
import type { RaceControlView } from './race-control-types';

const argv = process.argv.slice(2);
if (argv[0] === '--cases') {
  const doc = JSON.parse(readFileSync(argv[1], 'utf8'));
  const run = (rules: TyreRules, cases: { name: string; used: string[]; finished: boolean }[]) => cases.map((c) => ({ name: c.name, findings: checkUsage(rules, c.used, c.finished) }));
  console.log(JSON.stringify({ main: run(doc.rules, doc.cases), small: run(doc.rules_small, doc.cases_small) }));
  process.exit(0);
}

let failed = 0;
const check = (name: string, ok: boolean, detail = ''): void => {
  if (!ok) failed++;
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${ok ? '' : ' ' + detail}`);
};
const near = (a: number | null, b: number, tol: number): boolean => a !== null && Math.abs(a - b) <= tol;

const L = 5340;
const track = JSON.parse(readFileSync(new URL('../../public/tracks/rwanda_official_short/track_data.json', import.meta.url), 'utf8')) as { metadata: { lengthMeters: number }; pitLane: { entryS: number; exitS: number } };
const defaults = loadPitDefaults();
const cfg: PitConfig = derivePitConfig({ totalLengthM: track.metadata.lengthMeters, pitLane: track.pitLane }, defaults, 80);
const rules: TyreRules = { hard: 2, medium: 3, soft: 8, max_dry_sets_used: 13, min_distinct_dry_specs: 2 };

// ---- 1. lane geometry and time
check('track pitLane is 5086 -> 346 on 5340 m', cfg.entryS === 5086 && cfg.exitS === 346 && cfg.trackLengthM === L, JSON.stringify(cfg));
check('lane length 600 m derived from the pitLane', cfg.laneLengthM === 600);
check('lane time 600 m at 80 km/h = 27.0 s exactly', laneTimeS(cfg) === 27.0, String(laneTimeS(cfg)));
check('defaults: catch-up acceleration 8 m/s^2 (ASSUMED)', defaults.merge_exit_accel_mps2 === 8);
check('defaults: stationary 2.5, headway 1.0 (ASSUMED values)', defaults.stationary_s === 2.5 && defaults.merge_headway_s === 1.0 && defaults.stationary_spread_s === 0);
const samples = laneSamples(cfg, 2.5);
check('lane samples never exceed the limit and end at the lane length', Math.max(...samples.map((s) => s.speed_kph)) <= 80 && near(samples[samples.length - 1].lane_m, 600, 1e-9) && near(samples[samples.length - 1].t_s, 29.5, 1e-9));

// ---- synthetic field harness
const DT = 1 / 120;
const view = (mode: string, factor = 1): RaceControlView => ({ mode, speedFactor: factor, laneSpeedKph: 80, pitEntryOpen: true, overtakingAllowed: mode === 'GREEN', scInThisLap: false } as unknown as RaceControlView);
interface Stub extends PitCarView { v: number; teleports: { s: number; speed: number }[]; resets: number; compound: string }
function makeCar(code: string, s: number, v: number, lapsDone = 1): Stub {
  const car = {
    id: code, code, v, teleports: [] as { s: number; speed: number }[], resets: 0, compound: 'soft',
    removed: false, retired: false, prevS: s, biasM: 5, stuckS: 2,
    clock: { distM: lapsDone * L + s, prevS: s, lapsDone, finishTimeS: null as number | null },
    sim: {
      sMeters: s, vxMs: v, tireCompound: 'soft',
      teleportToDistance(ns: number, sp?: number) { car.teleports.push({ s: ns, speed: sp ?? 0 }); car.sim.sMeters = ns; car.sim.vxMs = sp ?? 0; },
      vehicle: { fuelMassKg: 50, ersEnergyJ: 2e6, lapDeployJ: 1e6, lapHarvestJ: 5e5, resetLapEnergy() { car.resets++; car.sim.vehicle!.lapDeployJ = 0; car.sim.vehicle!.lapHarvestJ = 0; } },
      telemetry: { tireWearPct: [10, 10, 12, 12] },
    },
  } as unknown as Stub;
  return car;
}
/** one field update of the synthetic world: moving cars advance, the clock follows the position as LapClock does */
function advance(cars: Stub[], t: number, dt: number, onTrack: (c: Stub) => boolean = () => true): void {
  for (const c of cars) {
    if (!c.removed && onTrack(c) && c.v > 0) {
      c.sim.sMeters = (c.sim.sMeters + c.v * dt) % L;
      c.sim.vxMs = c.v;
      c.clock.distM += c.v * dt;
    }
    c.clock.lapsDone = Math.floor(c.clock.distM / L);
    c.clock.prevS = c.sim.sMeters;
  }
  void t;
}
function run(ctl: PitController, cars: Stub[], seconds: number, v: RaceControlView, hook?: (t: number) => void): void {
  for (let i = 0; i * DT < seconds; i++) {
    const t = i * DT;
    hook?.(t);
    ctl.beforeFrame(t, cars, v);
    advance(cars, t, DT);
  }
}
const plan = (lap: number, set = 'H1'): ReadonlyMap<string, CarPlan> => new Map([['AAA', { startSet: 'S1', stops: [{ lap, setId: set }] }]]);

// ---- 2. a free stop: 27.0 + 2.5, no hold, exact sum, lap ends at entry, physics frozen
{
  const a = makeCar('AAA', 4900, 70, 3); // lap 4 of the car's own count; stop planned on lap 4
  const ctl = new PitController(cfg, { plans: plan(4), rules, raceLaps: 58, seed: 1 });
  run(ctl, [a], 45, view('GREEN'));
  const r = ctl.records[0];
  check('free stop recorded once', ctl.records.length === 1 && r !== undefined);
  check('lane 27.0 s and stationary 2.5 s', r.lane_time_s === 27.0 && r.stationary_s === 2.5);
  check('no hold on an empty road (less than one frame)', r.merge_hold_s >= 0 && r.merge_hold_s < DT + 1e-9 && r.hold_reasons.length === 0 && !r.hold_capped, JSON.stringify(r.hold_reasons));
  check('lane + stationary + hold = pit time = release - entry, to 1e-9', near(r.lane_time_s + r.stationary_s + r.merge_hold_s, r.pit_time_s, 1e-9) && near(r.t_release_s - r.t_entry_s, r.pit_time_s, 1e-9));
  check('entered within one frame of the line, left at 346 at 80 km/h', r.entry_s_actual_m >= 5086 && r.entry_s_actual_m < 5086 + 70 * DT + 1e-9 && a.teleports.length === 1 && a.teleports[0].s === 346 && near(a.teleports[0].speed, 80 / 3.6, 1e-12));
  check('lap clock: lap ends at entry (lap boundary), then exit adds 346: the lane counts once', r.entry_progress_m < 4 * L && r.exit_progress_m === 4 * L + 346 && a.clock.lapsDone === 4, `${r.exit_progress_m} ${a.clock.lapsDone}`);
  check('car removed in the lane and back after', !a.removed && a.prevS === 346 && a.biasM === 0 && a.stuckS === 0);
  check('fuel and ERS frozen across the stop; new set wears from the stub', r.frozen.entry.fuel_kg === r.frozen.exit.fuel_kg && r.frozen.entry.ers_j === r.frozen.exit.ers_j);
  check('energy counters reset once, after the entry frame (not before the lap was read)', a.resets === 1 && r.frozen.entry.lap_deploy_j === 1e6);
  check('new compound fitted at the exit', a.sim.tireCompound === 'hard' && r.set_out === 'S1' && r.set_in === 'H1' && r.spec_in === 'hard');
  check('no stop on other laps (one record only after 45 s)', ctl.setHistory.size === 0 || (ctl.setHistory.get('AAA') ?? []).length === 2);
}

// ---- 3. merge: hold for a car arriving within 1.0 s, none for a stopped one
{
  const a = makeCar('AAA', 4900, 70, 3);
  const b = makeCar('BBB', 346 - 140, 70, 4); // would pass the exit point 2.0 s from now and keeps coming round
  b.v = 0; // parked: a stopped car never blocks
  b.sim.vxMs = 0;
  const ctl = new PitController(cfg, { plans: plan(4), rules, raceLaps: 58, seed: 1 });
  run(ctl, [a, b], 40, view('GREEN'));
  check('a stopped car near the exit does not block (deadlock guard)', ctl.records.length === 1 && ctl.records[0].hold_reasons.length === 0);
}
{
  const a = makeCar('AAA', 4900, 70, 3);
  const b = makeCar('BBB', 0, 70, 3);
  b.clock.distM = 3 * L + 100; // somewhere behind a, around the lap
  const ctl = new PitController(cfg, { plans: plan(4), rules, raceLaps: 58, seed: 1 });
  // put b so that it reaches the exit point (346) about 0.5 s after a is ready: a ready at entry + 29.5 s
  let placed = false;
  run(ctl, [a, b], 45, view('GREEN'), () => {
    if (!placed && a.removed) {
      placed = true;
      const readyIn = 29.5 + 0.5;
      b.sim.sMeters = (346 - 70 * readyIn + 10 * L) % L; // b arrives 0.5 s after a's ready time
    }
  });
  const r = ctl.records[0];
  // b arrives at the exit at ready + 0.5 s, so a must wait until b is within-headway-clear: b passes, then a is released
  check('a car arriving within the 1.0 s headway holds the stop, reason recorded', r !== undefined && r.merge_hold_s > 0.5 && r.hold_reasons.includes('behind_arriving') && !r.hold_capped, JSON.stringify(r));
  check('hold released once the car is past (about 0.5 s plus nothing more)', r !== undefined && r.merge_hold_s < 1.6, String(r?.merge_hold_s));
}
// a stream of cars keeps the exit busy: the hold is capped and recorded
{
  const a = makeCar('AAA', 4900, 70, 3);
  const stream = [0, 1, 2, 3, 4, 5, 6, 7].map((i) => makeCar(`C0${i}`, 0, 70, 3));
  const small: PitConfig = { ...cfg, maxMergeHoldS: 5 };
  const ctl = new PitController(small, { plans: plan(4), rules, raceLaps: 58, seed: 1 });
  run(ctl, [a, ...stream], 45, view('GREEN'), () => {
    if (!a.removed) return;
    // every car is held exactly 0.6 s before the exit point, forever: a permanent stream
    stream.forEach((c, i) => {
      c.sim.sMeters = 346 - 70 * 0.6 - i * 0.0;
      c.sim.vxMs = 70;
    });
  });
  const r = ctl.records[0];
  check('a permanent stream hits max hold: released at the cap, hold_capped recorded', r !== undefined && r.hold_capped && near(r.merge_hold_s, 5, DT + 1e-9) && r.hold_reasons.includes('behind_arriving'), JSON.stringify(r?.hold_reasons) + ' ' + r?.merge_hold_s);
}
// no re-entry ahead of a car that was ahead in race progress (pure)
{
  const q = { exitS: 346, trackLengthM: L, headwayS: 1, exitSpeedMs: 22.2, exitAccelMps2: 8, ourExitProgressM: 4 * L + 346, aheadAtEntry: new Set(['X']) };
  check('never re-enter ahead of a car that was ahead and has not got there (no_leapfrog)', mergeBlockers(q, [{ id: 'X', sM: 4000, speedMs: 20, progressM: 4 * L + 100 }]).includes('no_leapfrog'));
  check('once that car is past our re-entry progress it no longer blocks', mergeBlockers(q, [{ id: 'X', sM: 1000, speedMs: 70, progressM: 5 * L + 1000 }]).length === 0);
  check('a car just ahead pulling away blocks; a slower car ahead does not', mergeBlockers(q, [{ id: 'Y', sM: 350, speedMs: 70, progressM: 9e9 }]).includes('ahead_pulling_away') && mergeBlockers(q, [{ id: 'Y', sM: 350, speedMs: 10, progressM: 9e9 }]).length === 0);
}
// the W3 gate case: a car 212 m behind the exit at 74 m/s (2.9 s away) caught the released car (A12 spun, then RUB hit it)
{
  const q = { exitS: 346, trackLengthM: L, headwayS: 1, exitSpeedMs: 80 / 3.6, exitAccelMps2: 8, ourExitProgressM: 4 * L + 346, aheadAtEntry: new Set<string>() };
  check('a fast car 212 m behind at 74 m/s (2.9 s) blocks the release (catch-up rule)', mergeBlockers(q, [{ id: 'R', sM: 346 - 212, speedMs: 74, progressM: 0 }]).includes('behind_arriving'));
  check('the same car 300 m behind (4 s) does not', mergeBlockers(q, [{ id: 'R', sM: 346 - 300, speedMs: 74, progressM: 0 }]).length === 0);
  check('a slower car 100 m behind at 15 m/s needs only the plain headway', mergeBlockers(q, [{ id: 'R', sM: 346 - 100, speedMs: 15, progressM: 0 }]).length === 0);
  check('with the catch-up off (accel 0) the old rule is the plain 1.0 s headway', mergeBlockers({ ...q, exitAccelMps2: 0 }, [{ id: 'R', sM: 346 - 212, speedMs: 74, progressM: 0 }]).length === 0);
}
// two stops share the lane: one headway apart
{
  const a = makeCar('AAA', 4900, 70, 3);
  const b = makeCar('BBB', 4900, 70, 3);
  b.sim.sMeters = 4895; // 5 m behind a: enters 0.07 s later
  b.clock.distM = 3 * L + 4895;
  const p = new Map<string, CarPlan>([['AAA', { startSet: 'S1', stops: [{ lap: 4, setId: 'H1' }] }], ['BBB', { startSet: 'S2', stops: [{ lap: 4, setId: 'H2' }] }]]);
  const ctl = new PitController(cfg, { plans: p, rules, raceLaps: 58, seed: 1 });
  run(ctl, [a, b], 45, view('GREEN'));
  const [r1, r2] = ctl.records;
  check('two cars in the lane leave one headway apart (lane_queue)', ctl.records.length === 2 && r2.t_release_s - r1.t_release_s >= 1.0 - 1e-9 && r2.hold_reasons.includes('lane_queue'));
}

// ---- 4. pit loss: local counterfactual
{
  const mk = (kind: 'entry' | 'exit', lap: number, t: number, mode = 'GREEN') => ({ kind, lap, t, mode });
  const green = [mk('entry', 2, 100), mk('exit', 3, 108)];
  const cf = counterfactualFromMarks(green, 4, 'GREEN', 1);
  check('counterfactual: own previous lap over the same 600 m, same mode', cf.method === 'own_previous_lap_same_mode' && cf.time_s === 8 && cf.from_lap === 2);
  const sc = counterfactualFromMarks(green, 4, 'SC', 0.625);
  check('under SC the counterfactual is slower (green / factor), so the loss is smaller', sc.method === 'own_green_lap_scaled_by_speed_factor' && near(sc.time_s, 12.8, 1e-12) && (sc.time_s as number) > (cf.time_s as number));
  const pit = 27 + 2.5;
  check('loss green 21.5 s, loss under SC 16.7 s', near(pit - (cf.time_s as number), 21.5, 1e-12) && near(pit - (sc.time_s as number), 16.7, 1e-12));
  check('no matched lap: unavailable, never invented', counterfactualFromMarks([], 4, 'GREEN', 1).method === 'unavailable');
  // controller on a car with a prior lap: loss decomposes, total = lane_vs_cf + stationary + hold
  const a = makeCar('AAA', 4900, 70, 1);
  const ctl = new PitController(cfg, { plans: plan(3), rules, raceLaps: 58, seed: 1 });
  run(ctl, [a], 140, view('GREEN'));
  const r = ctl.records[0];
  check('controller measures the counterfactual from the car own marks', r !== undefined && r.counterfactual.method === 'own_previous_lap_same_mode' && near(r.counterfactual.time_s, 600 / 70, 0.05), JSON.stringify(r?.counterfactual));
  check('loss total = lane_vs_counterfactual + stationary + merge hold, to 1e-9', r !== undefined && near(r.loss.total_s, (r.loss.lane_vs_counterfactual_s as number) + r.loss.stationary_s + r.loss.merge_hold_s, 1e-9));
}

// ---- 5. plans: refused with the reason
{
  const codes = ['AAA'];
  const refuse = (raw: object, code: string, name: string): void => {
    try {
      validatePlan({ schema: 'parc.pit-plan/1', ...raw } as never, codes, rules, 58);
      check(name, false, 'accepted');
    } catch (e) {
      check(name, e instanceof PitPlanRefusal && e.code === code, String(e));
    }
  };
  const ok = validatePlan({ schema: 'parc.pit-plan/1', default: { start: 'M1', stops: [{ lap: 20, set: 'H1' }] } }, codes, rules, 58);
  check('a legal one-stop plan is accepted', ok.get('AAA')?.stops[0].lap === 20);
  refuse({ default: { start: 'M1', stops: [] } }, 'one_spec_only', 'no stop is refused: one spec only');
  refuse({ default: { start: 'M1', stops: [{ lap: 20, set: 'M1' }] } }, 'set_reused', 'refit of the same set refused');
  refuse({ default: { start: 'M1', stops: [{ lap: 20, set: 'H3' }] } }, 'unknown_set', 'unknown set refused');
  refuse({ default: { start: 'M1', stops: [{ lap: 20, set: 'W1' }] } }, 'wet_tyres_unsupported', 'wet tyres refused');
  refuse({ default: { start: 'M1', stops: [{ lap: 58, set: 'H1' }] } }, 'stop_lap_out_of_range', 'stop on the last lap refused');
  refuse({ default: { start: 'M1', stops: [{ lap: 1, set: 'H1' }] } }, 'stop_lap_out_of_range', 'stop on lap 1 refused (no loss reference)');
  refuse({ default: { start: 'M1', stops: [{ lap: 30, set: 'H1' }, { lap: 20, set: 'S1' }] } }, 'stop_laps_not_increasing', 'stops out of order refused');
  refuse({ cars: { ZZZ: { start: 'M1', stops: [] } }, default: { start: 'M1', stops: [{ lap: 5, set: 'H1' }] } }, 'unknown_car', 'a car not in the field refused');
}

// ---- 8. the lap boundary at pit entry survives floating point (W4 follow-up: Monza, L = 5793.169, entry on lap 3)
{
  // L * n / L is not n for 5793.169, n = 3 (2.9999999999999996); the World's LapClock floors it, so the lap would not end at the entry
  const LM = 5793.169;
  check('premise: 3 * 5793.169 / 5793.169 floors to 2 in floating point', Math.floor((LM * 3) / LM) === 2);
  check('lapBoundaryM floors to the lap number for every lap 1..200 on Monza', Array.from({ length: 200 }, (_, k) => k + 1).every((n) => Math.floor(lapBoundaryM(LM, n - 1) / LM) === n));
  check('lapBoundaryM moves the Monza boundary by less than 1e-9 m', Math.abs(lapBoundaryM(LM, 2) - 3 * LM) < 1e-9);
  const same = [5340, 5895, 5337.4, 5890.3, 7004.9, 4656.4, 4318.3].every((len) => Array.from({ length: 200 }, (_, k) => k).every((k) => Math.floor((len * (k + 1)) / len) !== k + 1 || lapBoundaryM(len, k) === len * (k + 1)));
  check('where L * n / L is exact, lapBoundaryM is L * n unchanged (byte-identical)', same);
  check('the Rwanda lengths 5340 and 5895 never need the nudge for laps 1..200', [5340, 5895].every((len) => Array.from({ length: 200 }, (_, k) => k).every((k) => lapBoundaryM(len, k) === len * (k + 1))));
  // end to end on the synthetic field: a car on lap 3 of a 5793.169 m track stops; the lap must end at the entry frame, the energy reset follows one frame later
  const cfgM: PitConfig = derivePitConfig({ totalLengthM: LM, pitLane: { entryS: 5553, exitS: 400 } }, defaults, 80);
  const car = makeCar('AAA', 5300, 70, 2);
  car.clock.distM = 2 * LM + 5300;
  const ctl = new PitController(cfgM, { plans: plan(3), rules, raceLaps: 58, seed: 1 });
  let lapAtEntry = -1, resetFrame = -1, entryFrame = -1;
  for (let i = 0; i * DT < 40; i++) {
    const t = i * DT;
    ctl.beforeFrame(t, [car], view('GREEN'));
    if (entryFrame < 0 && car.removed) entryFrame = i;
    if (resetFrame < 0 && car.resets > 0) resetFrame = i;
    if (!car.removed) car.v = 70;
    if (!car.removed && car.v > 0) { car.sim.sMeters = (car.sim.sMeters + car.v * DT) % LM; car.sim.vxMs = car.v; car.clock.distM += car.v * DT; }
    car.clock.lapsDone = Math.floor(car.clock.distM / LM);
    car.clock.prevS = car.sim.sMeters;
    if (entryFrame >= 0 && lapAtEntry < 0) lapAtEntry = car.clock.lapsDone;
  }
  check('Monza lap 3 stop: the lap ends at the entry frame (lapsDone 3, not 2)', lapAtEntry === 3, `lapsDone at entry ${lapAtEntry}`);
  check('Monza lap 3 stop: the energy reset follows the entry by one frame', entryFrame >= 0 && resetFrame === entryFrame + 1, `entry ${entryFrame} reset ${resetFrame}`);
}

console.log(failed === 0 ? 'ALL PASS' : `${failed} FAILED`);
process.exit(failed === 0 ? 0 : 1);
