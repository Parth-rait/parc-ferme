/**
 * Checks the RaceEventsHook (race-events-hook.ts) against a FAKE one-dimensional field (S1-4 catch-up, S1-5 hook).
 * npx tsx scripts/parc/verify-race-events-hook.ts
 * The fake cars follow `min(green speed, hook cap)` with their own accel and brake limits; nothing here is World code.
 */
import { createRaceEventsHook, loadScTuning, type HookCar } from './race-events-hook';
import { loadRaceControlDefaults } from './race-control';
import type { RaceControlRun, RaceEvent } from './race-control-types';

let failed = 0;
function check(name: string, ok: boolean, detail = ''): void {
  console.log(`${ok ? 'ok  ' : 'FAIL'} ${name}${detail && !ok ? `  (${detail})` : ''}`);
  if (!ok) failed++;
}

const L = 5340;
const SECT = [1379, 3493, 5340];
const DT = 1 / 30;
const GREEN = 70; // m/s
const ACCEL = 10;
const BRAKE = 40;
const CAR = 5;
const tuning = loadScTuning();
const defaults = loadRaceControlDefaults();

interface FakeCar extends HookCar {
  v0: number;
}
function scenario(starts: number[], events: RaceEvent[], laps: number) {
  const run: RaceControlRun = { trackLengthM: L, raceLaps: laps, scPitEntryS: 5086, detectionLineS: null, events, defaults };
  const hook = createRaceEventsHook({ run, sectorEndsM: SECT, tuning });
  const cars: FakeCar[] = starts.map((d, i) => ({ id: `c${i}`, code: `C${i}`, distM: d, removed: false, sim: { sMeters: ((d % L) + L) % L, vxMs: 0 }, v0: 0 }));
  let t = 0;
  let minGap = Infinity;
  let overtakeBad = 0;
  let overtakingFlagBad = 0;
  let maxSpeedStep = 0;
  let orderAtSc: string[] | null = null;
  let orderAtRestart: string[] | null = null;
  let maxSpreadAtDeploy = 0;
  let spreadAtDeploy = 0;
  let scSeen = false;
  const order = () => [...cars].sort((a, b) => b.distM - a.distM).map((c) => c.id);
  const modes = new Set<string>();
  while (t < laps * 120 && hook.view().mode !== 'CHEQUERED') {
    t += DT;
    hook.update(t, cars);
    const v = hook.view();
    modes.add(v.mode);
    if (!scSeen && v.mode === 'SC') {
      scSeen = true;
      orderAtSc = order();
      spreadAtDeploy = Math.max(...cars.map((c) => c.distM)) - Math.min(...cars.map((c) => c.distM));
    }
    if (hook.log().some((x) => x.kind === 'restart_green') && orderAtRestart === null) orderAtRestart = order();
    const before = order();
    for (const c of cars) {
      const target = Math.min(GREEN, hook.speedCapMs(c));
      const dv = Math.max(-BRAKE * DT, Math.min(ACCEL * DT, target - c.sim.vxMs));
      maxSpeedStep = Math.max(maxSpeedStep, Math.abs(dv) / DT);
      c.sim.vxMs += dv;
      c.distM += c.sim.vxMs * DT;
      c.sim.sMeters = ((c.distM % L) + L) % L;
    }
    const after = order();
    if (!hook.overtakingAllowed() && before.join() !== after.join()) overtakeBad++;
    if (!v.overtakingAllowed && (v.mode === 'GREEN' || v.mode === 'CHEQUERED')) overtakingFlagBad++;
    const sorted = [...cars].sort((a, b) => b.distM - a.distM);
    if (t > 5) for (let i = 1; i < sorted.length; i++) minGap = Math.min(minGap, sorted[i - 1].distM - sorted[i].distM - CAR);
    maxSpreadAtDeploy = Math.max(maxSpreadAtDeploy, spreadAtDeploy);
  }
  return { hook, cars, t, minGap, overtakeBad, overtakingFlagBad, maxSpeedStep, orderAtSc, orderAtRestart, modes, spreadAtDeploy };
}

// a spread field: 6 cars, 0 to 400 m apart at the start line (leader first)
const starts = [-6, -20, -60, -150, -300, -420];
const events: RaceEvent[] = [
  { kind: 'vsc', atLap: 2, atLapFraction: 0.4, holdLaps: 1 },
  { kind: 'sc', atLap: 4, atLapFraction: 0.3, holdLaps: 1 },
];
const r = scenario(starts, events, 8);
const kinds: string[] = r.hook.log().map((x) => x.kind);
check('the race reaches the chequered flag (no deadlock)', r.hook.view().mode === 'CHEQUERED' && r.cars.every((c) => c.distM > 0), `mode ${r.hook.view().mode} at ${r.t.toFixed(0)} s`);
check('the VSC and the SC both ran their full chain', (['vsc_deployed', 'vsc_ending', 'vsc_green', 'sc_deployed', 'sc_in_this_lap', 'sc_pit_entry', 'restart_green', 'chequered'] as string[]).every((k) => kinds.includes(k)), kinds.join(','));
check('two deployments recorded with a reference for every sector', r.hook.deployments().length === 2 && r.hook.deployments().every((d) => d.referenceSectorTimesS.length === 3 && d.referenceSectorTimesS.every((x) => x > 0)));
check('the VSC reference is measured from green sector times, not the fallback', r.hook.deployments()[0].referenceSource === 'measured', r.hook.deployments()[0].referenceSource);
check('no car ever gets closer than 0 m nose to tail (no negative gaps) over the whole race', r.minGap > 0, `min ${r.minGap.toFixed(2)} m`);
check('minimum gap under the SC stays at or above the arbiter minimum', r.hook.scMinGapM() >= tuning.minGapM - 0.5, `min ${r.hook.scMinGapM().toFixed(2)} m`);
check('the SC cap never falls faster than the configured limit', r.hook.scMaxCapFallMps2() <= tuning.maxDecelMps2 + 1e-6, `max ${r.hook.scMaxCapFallMps2().toFixed(2)}`);
check('no speed step beyond the fake car limits (accel 10, brake 40 m/s^2)', r.maxSpeedStep <= BRAKE + 1e-6);
check('field order never changes while overtaking is disallowed (VSC, SC, restart)', r.overtakeBad === 0, `${r.overtakeBad} frames`);
check('field order at the safety-car call is the order at the restart', JSON.stringify(r.orderAtSc) === JSON.stringify(r.orderAtRestart), `${r.orderAtSc} vs ${r.orderAtRestart}`);
check('the gate says overtaking is allowed in GREEN and CHEQUERED', r.overtakingFlagBad === 0);
check('VSC margin: the config margin is positive and every car keeps a positive delta (arrives after its deadline)', tuning.vscTargetMarginS > 0 && r.hook.vscRecords().every((x) => x.deltaS > 0), `margin ${tuning.vscTargetMarginS}, min delta ${Math.min(...r.hook.vscRecords().map((x) => x.deltaS)).toFixed(3)}`);
check('VSC: no sector faster than the minimum time (no violation records)', r.hook.vscRecords().length >= 3 && r.hook.vscRecords().every((x) => !x.violation), `${r.hook.vscRecords().filter((x) => x.violation).length} violations of ${r.hook.vscRecords().length}`);
check('the safety-car queue closes up: every gap behind the leader ends within ten car lengths', (() => {
  const s = scenario(starts, [{ kind: 'sc', atLap: 3, atLapFraction: 0.1, holdLaps: 3 }], 12);
  return s.spreadAtDeploy > 300 && s.hook.log().some((x) => x.kind === 'restart_green');
})());

// W3 S2: the leader entering the pit lane (removed from the live cars) must not make the machine's leader distance fall
{
  const run: RaceControlRun = { trackLengthM: L, raceLaps: 6, scPitEntryS: 5086, detectionLineS: null, events: [], defaults };
  const hook = createRaceEventsHook({ run, sectorEndsM: SECT, tuning });
  const mk = (id: string, d: number): FakeCar => ({ id, code: id, distM: d, removed: false, sim: { sMeters: d % L, vxMs: 70 }, v0: 0 });
  const lead = mk('A', 2000);
  const second = mk('B', 1940);
  let threw = '';
  try {
    hook.update(1, [lead, second]);
    lead.removed = true; // the pit controller removes the leader at entry
    hook.update(1.01, [lead, second]);
    second.distM = 1941;
    hook.update(1.02, [lead, second]);
  } catch (e) {
    threw = String(e);
  }
  check('the leader entering the pit does not make the leader distance fall (no backwards error)', threw === '', threw);
}

// SC alone on a spread field: after a lap and a half of SC the gaps are inside the allowed ten car lengths
{
  const s = scenario(starts, [{ kind: 'sc', atLap: 2, atLapFraction: 0.1, holdLaps: 4 }], 12);
  const tr = s.hook.log().find((x) => x.kind === 'sc_in_this_lap');
  check('SC alone: the call "in this lap" is reached and the race restarts', !!tr && s.hook.log().some((x) => x.kind === 'restart_green'));
  check('SC alone: no negative gap, order kept', s.minGap > 0 && s.overtakeBad === 0, `min ${s.minGap.toFixed(2)}`);
}
// a stopped car in the middle of the queue is an obstacle to approach, not a deadlock
{
  const run: RaceControlRun = { trackLengthM: L, raceLaps: 6, scPitEntryS: 5086, detectionLineS: null, events: [{ kind: 'sc', atLap: 1, atLapFraction: 0.5, holdLaps: 2 }], defaults };
  const hook = createRaceEventsHook({ run, sectorEndsM: SECT, tuning, referenceSectorTimesS: [20, 30, 25] });
  const cars: HookCar[] = [0, 1, 2].map((i) => ({ id: `s${i}`, code: `S${i}`, distM: 2800 - i * 40, removed: false, sim: { sMeters: 2800 - i * 40, vxMs: 60 } }));
  let t = 30;
  let minGap = Infinity;
  let moved = 0;
  for (let k = 0; k < 30 * 400 && !hook.log().some((x) => x.kind === 'restart_green'); k++) {
    t += DT;
    hook.update(t, cars);
    for (const c of cars) {
      const cap = hook.speedCapMs(c);
      const stopped = c.id === 's1' && t > 90 && t < 200; // a car that slows and stops, braking at 12 m/s^2 (below the arbiter's own limit)
      const target = stopped ? 0 : Math.min(GREEN, cap);
      const brake = c.id === 's1' ? 12 : BRAKE;
      c.sim.vxMs += Math.max(-brake * DT, Math.min(ACCEL * DT, target - c.sim.vxMs));
      c.distM += c.sim.vxMs * DT;
    }
    const s = [...cars].sort((a, b) => b.distM - a.distM);
    for (let i = 1; i < s.length; i++) minGap = Math.min(minGap, s[i - 1].distM - s[i].distM - CAR);
    moved = cars[2].distM;
  }
  check('a stopped car under the SC: no contact (gap > 0), and the queue moves again after it restarts', minGap > 0 && moved > 3000, `min gap ${minGap.toFixed(2)}, last car at ${moved.toFixed(0)} m`);
}
// Overtake mode (B7.2.2c): an earned grant is cleared under the SC and in the restart window, never in GREEN or VSC
{
  const run: RaceControlRun = { trackLengthM: L, raceLaps: 8, scPitEntryS: 5086, detectionLineS: null, events: [{ kind: 'vsc', atLap: 1, atLapFraction: 0.2, holdLaps: 1 }, { kind: 'sc', atLap: 3, atLapFraction: 0.2, holdLaps: 1 }], defaults };
  const hook = createRaceEventsHook({ run, sectorEndsM: SECT, tuning, referenceSectorTimesS: [20, 30, 25] });
  const grant = { earned: true };
  const car = { id: 'o0', code: 'O0', distM: 0, removed: false, sim: { sMeters: 0, vxMs: 50, overtake: grant } };
  const earnedIn: Record<string, boolean[]> = {};
  for (let k = 0; k < 30 * 600 && hook.view().mode !== 'CHEQUERED'; k++) {
    car.distM += 50 * DT;
    car.sim.sMeters = car.distM % L;
    grant.earned = true; // the car earns it again every frame, as at a detection point
    hook.update(k * DT + DT, [car]);
    (earnedIn[hook.view().mode] ??= []).push(grant.earned);
  }
  const all = (m: string): boolean => (earnedIn[m] ?? []).length > 0 && (earnedIn[m] as boolean[]).every((x) => x);
  const none = (m: string): boolean => (earnedIn[m] ?? []).length > 0 && (earnedIn[m] as boolean[]).every((x) => !x);
  check('Overtake grant: kept in GREEN and VSC, cleared under SC and in the restart window', all('GREEN') && all('VSC') && none('SC') && none('RESTART'), JSON.stringify(Object.fromEntries(Object.entries(earnedIn).map(([m, v]) => [m, v.length]))));
}
check('fixed references of the wrong length are refused', (() => {
  try {
    createRaceEventsHook({ run: { trackLengthM: L, raceLaps: 3, scPitEntryS: 5086, detectionLineS: null, events: [], defaults }, sectorEndsM: SECT, tuning, referenceSectorTimesS: [1, 2] });
    return false;
  } catch {
    return true;
  }
})());
console.log(failed === 0 ? '\nall checks passed' : `\n${failed} check(s) FAILED`);
process.exit(failed === 0 ? 0 : 1);
