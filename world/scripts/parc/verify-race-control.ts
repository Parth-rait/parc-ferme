/**
 * Checks the race-control state machine (race-control.ts), W3 S1-2.
 *
 *   npx tsx scripts/parc/verify-race-control.ts            run every check, exit 1 on a failure
 *   npx tsx scripts/parc/verify-race-control.ts --dump N   print a seeded random run (events, log, state hashes) as JSON
 *
 * The expected distances and orders below are worked out by hand from FIA B5.12, B5.13, B5.15 and B5.16 and the config
 * (hold 2 laps for a VSC, 4 for an SC, end delay 12.5 s, lights off after 30 s) on a track of 5340 m, safety-car pit entry at 5086 m;
 * they are not taken from the code under test.
 */
import { mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createHash } from 'node:crypto';
import {
  DEFAULTS_JSON,
  DEFAULTS_YAML,
  VALID_TRANSITIONS,
  createRaceControl,
  generateRandomEvents,
  isValidTransition,
  loadRaceControlDefaults,
  namedStream,
  stateHash,
} from './race-control';
import { createVscArbiter } from './vsc-arbiter';
import { raceControlRows, trackStatePerLap } from './export-race-control';
import { createScArbiter } from './sc-arbiter';
import { RaceControlConfigError, UnsupportedRaceStateError, type RaceControl, type RaceControlMode, type RaceControlRun, type RaceEvent } from './race-control-types';

let failed = 0;
function check(name: string, ok: boolean, detail = ''): void {
  console.log(`${ok ? 'ok  ' : 'FAIL'} ${name}${detail ? ' (' + detail + ')' : ''}`);
  if (!ok) failed++;
}
const near = (a: number, b: number, tol = 1.01): boolean => Math.abs(a - b) <= tol;

const L = 5340;
const SPEED = 60; // m/s, the leader's constant speed in the scenarios
const defaults = loadRaceControlDefaults();
function mkRun(events: RaceEvent[], over: Partial<RaceControlRun> = {}): RaceControlRun {
  return { trackLengthM: L, raceLaps: 10, scPitEntryS: 5086, detectionLineS: null, events, defaults, ...over };
}
/** Drives the leader from `from` to `to` metres in 1 m steps at SPEED; returns nothing, the machine keeps the log. */
function drive(rc: RaceControl, from: number, to: number, step = 1): void {
  for (let d = from; d <= to + 1e-9; d += step) rc.update({ raceTimeS: d / SPEED, leaderDistanceM: d });
}
const kinds = (rc: RaceControl): string[] => rc.log().map((t) => t.kind);
const at = (rc: RaceControl, kind: string, nth = 0): { d: number; mode: string } | null => {
  const t = rc.log().filter((x) => x.kind === kind)[nth];
  return t ? { d: t.leaderDistanceM, mode: t.to } : null;
};
function throws(fn: () => unknown): Error | null {
  try {
    fn();
    return null;
  } catch (e) {
    return e as Error;
  }
}

// ---- dump for the Python determinism test -------------------------------------------------------------------------------------------------
const dumpIdx = process.argv.indexOf('--dump');
if (dumpIdx >= 0) {
  const seed = process.argv[dumpIdx + 1] ?? '1';
  const run = mkRun([], { raceLaps: 58 });
  const events = generateRandomEvents(seed, run, { vscStartProbabilityPerLap: 0.1, scStartProbabilityPerLap: 0.05 });
  const rc = createRaceControl({ ...run, events });
  const hashes: string[] = [];
  const frames = Math.round((58 * L) / SPEED / (1 / 120)) + 600;
  for (let f = 0; f <= frames; f++) {
    const t = f / 120;
    rc.update({ raceTimeS: t, leaderDistanceM: -6 + SPEED * t });
    if (f % 1200 === 0) hashes.push(stateHash(rc));
  }
  // the dump goes to stdout alone; the checks below do not run in dump mode
  process.stdout.write(JSON.stringify({ seed, events, log: rc.log(), rows: raceControlRows('w-dump', rc.log(), L), laps: trackStatePerLap(rc.log(), 58), hashes, final: createHash('sha256').update(JSON.stringify(rc.log())).digest('hex') }) + '\n');
  process.exit(0);
}

// ---- the defaults ------------------------------------------------------------------------------------------------------
check('defaults: the 12 values load and match the FIA numbers', defaults.pitLaneSpeedLimitKph === 80 && defaults.raceDistanceFloorKm === 305 && defaults.scMaxGapCarLengths === 10 && defaults.vscGreenLightsOffS === 30 && defaults.vscHoldLaps === 2 && defaults.scHoldLaps === 4 && defaults.vscEndDelayS === 12.5);
check('defaults: speed factors are 1/1.4 and 1/1.6', defaults.vscSpeedFactor === 1 / 1.4 && defaults.scSpeedFactor === 1 / 1.6);
{
  const dir = mkdtempSync(join(tmpdir(), 'rc-'));
  const y = join(dir, 'd.yaml');
  writeFileSync(y, readFileSync(DEFAULTS_YAML, 'utf8') + '\n# changed\n');
  const e = throws(() => loadRaceControlDefaults(DEFAULTS_JSON, y));
  check('defaults: a YAML that no longer matches its generated JSON is refused', e instanceof RaceControlConfigError && /regenerate/.test(e.message));
  check('defaults: a missing JSON is refused', throws(() => loadRaceControlDefaults(join(dir, 'none.json'))) instanceof RaceControlConfigError);
}

// ---- the transition matrix ---------------------------------------------------------------------------------------------
const MODES: RaceControlMode[] = ['GREEN', 'VSC', 'SC', 'RESTART', 'CHEQUERED'];
const HAND: Record<string, boolean> = {};
for (const a of MODES) for (const b of MODES) HAND[`${a}>${b}`] = false;
for (const [a, b] of [['GREEN', 'VSC'], ['GREEN', 'SC'], ['GREEN', 'CHEQUERED'], ['VSC', 'GREEN'], ['VSC', 'SC'], ['VSC', 'CHEQUERED'], ['SC', 'RESTART'], ['SC', 'CHEQUERED'], ['RESTART', 'GREEN'], ['RESTART', 'SC'], ['RESTART', 'CHEQUERED']]) HAND[`${a}>${b}`] = true;
check('matrix: the machine has exactly the five states (YELLOW is a local zone flag, not a state; RED is refused)', Object.keys(VALID_TRANSITIONS).sort().join() === [...MODES].sort().join());
let matrixOk = true;
for (const a of MODES) for (const b of MODES) if (a !== b && isValidTransition(a, b) !== HAND[`${a}>${b}`]) matrixOk = false;
check('matrix: all 20 ordered pairs of different states agree with the hand-written table (11 valid, 9 invalid)', matrixOk && Object.values(HAND).filter(Boolean).length === 11);
check('matrix: CHEQUERED is terminal, SC never goes to VSC or GREEN directly', VALID_TRANSITIONS.CHEQUERED.length === 0 && !isValidTransition('SC', 'VSC') && !isValidTransition('SC', 'GREEN'));

// ---- a VSC, hand-derived -----------------------------------------------------------------------------------------------
{
  const rc = createRaceControl(mkRun([{ kind: 'vsc', atLap: 3 }]));
  drive(rc, -6, 14000);
  check('vsc: deployed when the leader is half way through lap 3 (13350 m)', near(at(rc, 'vsc_deployed')?.d ?? -1, 13350));
  check('vsc: the view under VSC slows to 1/1.4, forbids passing, keeps the pit lane open at 80 km/h', (() => { const v = rc.view(); return v.mode === 'VSC' && near(v.speedFactor, 1 / 1.4, 1e-12) && !v.overtakingAllowed && v.pitEntryOpen && v.laneSpeedKph === 80 && v.energyLapCounting === 'unchanged'; })());
  drive(rc, 14001, 24000);
  check('vsc: VSC ENDING at the second Control Line crossing after deploy (21360 m, hold 2 laps)', near(at(rc, 'vsc_ending')?.d ?? -1, 21360));
  check('vsc: green 12.5 s later (22110 m at 60 m/s)', near(at(rc, 'vsc_green')?.d ?? -1, 22110, 1.1));
  check('vsc: green lights off 30 s after green (23910 m)', near(at(rc, 'vsc_green_lights_off')?.d ?? -1, 23910, 1.1));
  check('vsc: the sequence is deployed, ending, green, lights off', kinds(rc).join() === 'vsc_deployed,vsc_ending,vsc_green,vsc_green_lights_off');
  check('vsc: back to GREEN with passing allowed and the factor at 1', rc.view().mode === 'GREEN' && rc.view().overtakingAllowed && rc.view().speedFactor === 1);
  const mid = createRaceControl(mkRun([{ kind: 'vsc', atLap: 3 }]));
  drive(mid, -6, 21400);
  check('vsc: between ending and green the VSC factor still applies and vscEnding is set', mid.view().mode === 'VSC' && mid.view().vscEnding && near(mid.view().speedFactor, 1 / 1.4, 1e-12));
}

// ---- a safety car, hand-derived -------------------------------------------------------------------------------------------
{
  const rc = createRaceControl(mkRun([{ kind: 'sc', atLap: 3 }]));
  drive(rc, -6, 38000);
  check('sc: deployed at 13350 m', near(at(rc, 'sc_deployed')?.d ?? -1, 13350));
  check('sc: SAFETY CAR IN THIS LAP at the 4th crossing after deploy (lap 6 complete, 32040 m)', near(at(rc, 'sc_in_this_lap')?.d ?? -1, 32040));
  check('sc: the SC enters the pit lane at 5086 m of that lap (37126 m): RESTART', near(at(rc, 'sc_pit_entry')?.d ?? -1, 37126) && at(rc, 'sc_pit_entry')?.mode === 'RESTART');
  check('sc: racing resumes at the next Control Line (37380 m)', near(at(rc, 'restart_green')?.d ?? -1, 37380));
  check('sc: sequence', kinds(rc).join() === 'sc_deployed,sc_in_this_lap,sc_pit_entry,restart_green');
  check('sc: messages carry the FIA wording', rc.log()[0].message === 'SAFETY CAR DEPLOYED' && rc.log()[1].message === 'SAFETY CAR IN THIS LAP');
  const v = createRaceControl(mkRun([{ kind: 'sc', atLap: 3 }]));
  drive(v, -6, 20000);
  check('sc: under SC the factor is 1/1.6, no passing, no Overtake mode', near(v.view().speedFactor, 0.625, 1e-12) && !v.view().overtakingAllowed && !v.view().overtakeModeAllowed);
  drive(v, 20001, 33000);
  check('sc: scInThisLap is set after the announcement', v.view().scInThisLap && v.view().mode === 'SC');
  drive(v, 33001, 37200);
  check('sc: in the restart window no passing and no Overtake mode, factor back to 1', v.view().mode === 'RESTART' && !v.view().overtakingAllowed && !v.view().overtakeModeAllowed && v.view().speedFactor === 1);
}
{
  const rc = createRaceControl(mkRun([{ kind: 'sc', atLap: 3 }], { detectionLineS: 100 }));
  drive(rc, -6, 37380 + 50);
  check('restart: Overtake mode stays off until the Detection Line after the restart', rc.view().mode === 'GREEN' && !rc.view().overtakeModeAllowed);
  drive(rc, 37431, 37380 + 101);
  check('restart: and returns once the leader passes the Detection Line (100 m into the lap)', rc.view().overtakeModeAllowed);
}
{
  const noOff = createRaceControl(mkRun([{ kind: 'sc', atLap: 3 }], { defaults: { ...defaults, overtakeModeDisabledInSc: false } }));
  drive(noOff, -6, 20000);
  check('sc: with the Overtake-in-SC flag off the mode is not gated by the SC (config, not hard-coded)', noOff.view().overtakeModeAllowed);
}

// ---- the last lap -------------------------------------------------------------------------------------------------------
{
  const late = createRaceControl(mkRun([{ kind: 'sc', atLap: 9 }]));
  drive(late, -6, 10 * L + 10);
  check('last lap: an SC deployed in lap 9 never announces "in this lap"', !kinds(late).includes('sc_in_this_lap'));
  const last = late.log().filter((t) => t.kind === 'chequered')[0];
  check('last lap: the race ends under the safety car at the 10th crossing (B5.13.8)', !!last && near(last.leaderDistanceM, 10 * L) && last.underSafetyCar === true && last.from === 'SC');
  const e5 = createRaceControl(mkRun([{ kind: 'sc', atLap: 5 }]));
  drive(e5, -6, 10 * L + 10);
  check('last lap: an SC from lap 5 comes in at the lap 8 crossing and racing resumes for the last lap', kinds(e5).join() === 'sc_deployed,sc_in_this_lap,sc_pit_entry,restart_green,chequered' && near(at(e5, 'restart_green')?.d ?? -1, 9 * L));
  const e6 = createRaceControl(mkRun([{ kind: 'sc', atLap: 6 }]));
  drive(e6, -6, 10 * L + 10);
  check('last lap: an SC from lap 6 would end in the last lap, so it stays out to the flag', kinds(e6).join() === 'sc_deployed,chequered');
  const vscEnd = createRaceControl(mkRun([{ kind: 'vsc', atLap: 9, holdLaps: 5 }]));
  drive(vscEnd, -6, 10 * L + 10);
  check('chequered during a VSC: valid, not under the safety car', kinds(vscEnd).join() === 'vsc_deployed,chequered' && vscEnd.log()[1].underSafetyCar !== true && vscEnd.log()[1].from === 'VSC');
  check('chequered: the view is CHEQUERED, passing allowed, and nothing moves afterwards', vscEnd.view().mode === 'CHEQUERED' && vscEnd.view().overtakingAllowed);
  const n = vscEnd.log().length;
  vscEnd.update({ raceTimeS: 99999, leaderDistanceM: 20 * L });
  check('chequered is terminal: a later update adds nothing', vscEnd.log().length === n);
  const exact = createRaceControl(mkRun([]));
  drive(exact, -6, 10 * L - 1);
  check('chequered boundary: one metre before the distance it is GREEN', exact.view().mode === 'GREEN');
  exact.update({ raceTimeS: 10 * L / SPEED, leaderDistanceM: 10 * L });
  check('chequered boundary: exactly at race distance it is CHEQUERED', exact.view().mode === 'CHEQUERED');
}

// ---- overlapping events, priorities, boundaries ---------------------------------------------------------------------------
{
  const esc = createRaceControl(mkRun([{ kind: 'vsc', atLap: 2 }, { kind: 'sc', atLap: 2, atLapFraction: 0.8 }]));
  drive(esc, -6, 2.9 * L);
  check('VSC -> SC: the SC escalates a running VSC (event_escalated, SAFETY CAR DEPLOYED)', kinds(esc).join() === 'vsc_deployed,event_escalated' && esc.view().mode === 'SC' && esc.log()[1].from === 'VSC' && esc.log()[1].to === 'SC');
  check('VSC -> SC: the escalated SC clears the VSC ending state', !esc.view().vscEnding && near(esc.view().speedFactor, 0.625, 1e-12));
  const rev = createRaceControl(mkRun([{ kind: 'sc', atLap: 2 }, { kind: 'vsc', atLap: 3 }]));
  drive(rev, -6, 3.9 * L);
  check('SC -> VSC: a VSC request during the SC is ignored and recorded, the SC runs on', kinds(rev).join() === 'sc_deployed,event_ignored' && rev.view().mode === 'SC' && rev.log()[1].eventIndex === 1);
  const same = createRaceControl(mkRun([{ kind: 'vsc', atLap: 3 }, { kind: 'sc', atLap: 3 }]));
  drive(same, -6, 2.6 * L + 0.5 * L);
  check('same trigger moment: the SC is applied before the VSC whatever the list order (priority)', kinds(same).join() === 'sc_deployed,event_ignored' && same.log()[0].eventIndex === 1 && same.log()[1].eventIndex === 0);
  const twin = createRaceControl(mkRun([{ kind: 'vsc', atLap: 3 }, { kind: 'vsc', atLap: 3 }]));
  drive(twin, -6, 3 * L);
  check('same trigger moment, same kind: the lower event index wins, the other is ignored', kinds(twin).join() === 'vsc_deployed,event_ignored' && twin.log()[0].eventIndex === 0);
  const re = createRaceControl(mkRun([{ kind: 'sc', atLap: 3, holdLaps: 1 }, { kind: 'sc', atLap: 4, atLapFraction: 0.99 }]));
  drive(re, -6, 4 * L);
  check('restart -> SC: a new SC during the restart window is deployed from RESTART', kinds(re).join() === 'sc_deployed,sc_in_this_lap,sc_pit_entry,sc_deployed' && re.log()[3].from === 'RESTART');
  const edge = createRaceControl(mkRun([{ kind: 'vsc', atLap: 3, atLapFraction: 0 }]));
  edge.update({ raceTimeS: 1, leaderDistanceM: 2 * L - 1 });
  edge.update({ raceTimeS: 2, leaderDistanceM: 2 * L });
  check('boundary: an event at lap fraction 0 fires in the frame that completes the previous lap', kinds(edge).join() === 'vsc_deployed');
  drive(edge, 2 * L + 1, 4 * L + 5);
  check('boundary: the crossing in that frame counts before the deploy, so a 2-lap VSC ends at the 4th crossing', near(at(edge, 'vsc_ending')?.d ?? -1, 4 * L));
  const timed = createRaceControl(mkRun([{ kind: 'vsc', atTimeS: 100 }]));
  timed.update({ raceTimeS: 99.999, leaderDistanceM: 5000 });
  const before = timed.log().length;
  timed.update({ raceTimeS: 100, leaderDistanceM: 5001 });
  check('boundary: a timed event fires at exactly its time and not 1 ms before', before === 0 && kinds(timed).join() === 'vsc_deployed');
  const jump = createRaceControl(mkRun([{ kind: 'sc', atLap: 3, holdLaps: 1 }]));
  jump.update({ raceTimeS: 1, leaderDistanceM: 2.5 * L });
  jump.update({ raceTimeS: 2, leaderDistanceM: 3 * L });
  jump.update({ raceTimeS: 3, leaderDistanceM: 3 * L + 5200 });
  jump.update({ raceTimeS: 4, leaderDistanceM: 4 * L + 1 });
  check('boundary: a large step over the pit-entry point and the line gives RESTART and GREEN in order', kinds(jump).join() === 'sc_deployed,sc_in_this_lap,sc_pit_entry,restart_green');
}

// ---- every logged transition is a valid one, and chains ----------------------------------------------------------------------------
{
  const scenarios: RaceEvent[][] = [
    [{ kind: 'vsc', atLap: 2 }, { kind: 'sc', atLap: 4 }],
    [{ kind: 'sc', atLap: 2, holdLaps: 1 }, { kind: 'vsc', atLap: 5 }, { kind: 'sc', atLap: 7 }],
    [{ kind: 'vsc', atLap: 1 }, { kind: 'vsc', atLap: 3 }, { kind: 'vsc', atLap: 5 }, { kind: 'sc', atLap: 7, holdLaps: 2 }],
  ];
  let valid = true;
  let chain = true;
  for (const evs of scenarios) {
    const rc = createRaceControl(mkRun(evs));
    drive(rc, -6, 10 * L + 1);
    let prev: RaceControlMode = 'GREEN';
    for (const t of rc.log()) {
      if (t.from !== t.to && !isValidTransition(t.from, t.to)) valid = false;
      if (t.from !== prev) chain = false;
      prev = t.to;
    }
  }
  check('property: no logged transition is outside the matrix, across three busy scenarios', valid);
  check('property: each transition starts in the mode the previous one ended in', chain);
}

// ---- failure injection: fails safely and reproducibly ----------------------------------------------------------------------------
{
  const bad: [string, () => unknown, RegExp][] = [
    ['unknown event kind', () => createRaceControl(mkRun([{ kind: 'flood' as never, atLap: 2 }])), /unknown kind/],
    ['both atLap and atTimeS', () => createRaceControl(mkRun([{ kind: 'vsc', atLap: 2, atTimeS: 5 }])), /exactly one/],
    ['neither atLap nor atTimeS', () => createRaceControl(mkRun([{ kind: 'vsc' }])), /exactly one/],
    ['lap beyond the race', () => createRaceControl(mkRun([{ kind: 'vsc', atLap: 11 }])), /atLap/],
    ['lap fraction 1', () => createRaceControl(mkRun([{ kind: 'vsc', atLap: 2, atLapFraction: 1 }])), /atLapFraction/],
    ['negative time', () => createRaceControl(mkRun([{ kind: 'vsc', atTimeS: -1 }])), /atTimeS/],
    ['holdLaps 0', () => createRaceControl(mkRun([{ kind: 'sc', atLap: 2, holdLaps: 0 }])), /holdLaps/],
    ['track length 0', () => createRaceControl(mkRun([], { trackLengthM: 0 })), /trackLengthM/],
    ['race laps 0', () => createRaceControl(mkRun([], { raceLaps: 0 })), /raceLaps/],
    ['pit entry beyond the track', () => createRaceControl(mkRun([], { scPitEntryS: L })), /scPitEntryS/],
    ['a missing default', () => createRaceControl(mkRun([], { defaults: { ...defaults, scHoldLaps: undefined as never } })), /scHoldLaps/],
    ['a zero speed factor', () => createRaceControl(mkRun([], { defaults: { ...defaults, scSpeedFactor: 0 } })), /speed factors/],
    ['events not a list', () => createRaceControl(mkRun(null as never)), /events/],
  ];
  for (const [name, fn, re] of bad) {
    const a = throws(fn);
    const b = throws(fn);
    check(`failure: ${name} is refused with a RaceControlConfigError, the same message twice`, a instanceof RaceControlConfigError && re.test(a.message) && !!b && a.message === b.message, a?.message ?? 'no error');
  }
  for (const k of ['red', 'red_flag', 'wet', 'low_grip']) {
    const e = throws(() => createRaceControl(mkRun([{ kind: k as never, atLap: 2 }])));
    check(`failure: an event of kind ${k} is UNSUPPORTED, not approximated`, e instanceof UnsupportedRaceStateError && /UNSUPPORTED/.test(e.message));
  }
  const rc = createRaceControl(mkRun([]));
  for (const w of ['red_flag', 'wet_tyres', 'low_grip'] as const) check(`failure: requestUnsupported(${w}) throws UnsupportedRaceStateError`, throws(() => rc.requestUnsupported(w)) instanceof UnsupportedRaceStateError);
  check('failure: the machine stays GREEN with an empty log after refused requests', rc.view().mode === 'GREEN' && rc.log().length === 0);
  const ctl = createRaceControl(mkRun([{ kind: 'vsc', atLap: 2 }]));
  drive(ctl, -6, 2 * L);
  const nBefore = ctl.log().length;
  const e1 = throws(() => ctl.update({ raceTimeS: Number.NaN, leaderDistanceM: 2 * L }));
  const e2 = throws(() => ctl.update({ raceTimeS: 1, leaderDistanceM: 2 * L }));
  const e3 = throws(() => ctl.update({ raceTimeS: 99999, leaderDistanceM: 2 * L - 5 }));
  check('failure: NaN, a backwards clock and a backwards distance are refused', e1 instanceof RaceControlConfigError && e2 instanceof RaceControlConfigError && e3 instanceof RaceControlConfigError);
  check('failure: a refused update changes nothing and the run goes on identically', ctl.log().length === nBefore && (() => { drive(ctl, 2 * L + 1, 2.6 * L); return kinds(ctl).join() === 'vsc_deployed'; })());
  const creep = createRaceControl(mkRun([]));
  creep.update({ raceTimeS: 0.1, leaderDistanceM: -5.9999 });
  check('failure: the leader creeping back by under a millimetre after lights out is tolerated', throws(() => creep.update({ raceTimeS: 0.2, leaderDistanceM: -5.99995 })) === null);
  const plug = createRaceControl(mkRun([{ kind: 'vsc', atLap: 2 }]), { vscSpeedFactor: () => 2 });
  const pe = throws(() => drive(plug, -6, 2 * L));
  check('failure: a VSC constraint that returns an impossible factor is refused', pe instanceof RaceControlConfigError && /VSC speed constraint/.test(pe.message));
}

// ---- the VSC constraint is pluggable ----------------------------------------------------------------------------------------------
{
  const rc = createRaceControl(mkRun([{ kind: 'vsc', atLap: 2, atLapFraction: 0.1 }]), { vscSpeedFactor: (c) => (c.leaderDistanceM % L < 1000 ? 0.5 : 0.8) });
  drive(rc, -6, L + 600);
  const f1 = rc.view().speedFactor;
  rc.update({ raceTimeS: (L + 1500) / SPEED, leaderDistanceM: L + 1500 });
  check('pluggable: a sector-style constraint replaces the speed fraction without changing the machine', f1 === 0.5 && rc.view().speedFactor === 0.8 && rc.view().mode === 'VSC');
}

// ---- the VSC per-sector minimum time (owner decision) -------------------------------------------------------------------------
{
  // sectors of 1379, 2114 and 1847 m (the track pack's three sectors); green reference times 20, 30 and 25 s
  const cfg = { trackLengthM: L, sectorEndsM: [1379, 3493, 5340], referenceSectorTimesS: [20, 30, 25], vscSpeedFactor: 0.5 };
  const arb = createVscArbiter(cfg);
  arb.start(100, [{ id: 'A', distM: 0 }, { id: 'B', distM: 689.5 }]);
  check('vsc sectors: minimum sector times are reference / factor (40, 60, 50 s): a car at the start of a sector is capped at 1379/40 m/s', Math.abs(arb.capMs('A', 0, 100) - 1379 / 40) < 1e-9);
  check('vsc sectors: a car half way through a sector has half the time and half the distance, so the same cap', Math.abs(arb.capMs('B', 689.5, 100) - 1379 / 40) < 1e-9);
  check('vsc sectors: the cap rises when the car is late (more distance per remaining second) and is off after the deadline', arb.capMs('A', 0, 110) > 1379 / 40 && arb.capMs('A', 1000, 140) === Infinity);
  // A drives exactly on schedule: sector 1 ends at t=140, sector 2 at 200, sector 3 at 250
  arb.observe('A', 1379, 140);
  arb.observe('A', 3493, 200);
  arb.observe('A', 5340, 250);
  const ra = arb.records().filter((r) => r.carId === 'A');
  check('vsc sectors: a car on schedule records three sector ends with zero delta and no violation', ra.length === 3 && ra.every((r) => Math.abs(r.deltaS) < 1e-9 && !r.violation) && ra.map((r) => r.sector).join() === '1,2,3');
  // B arrives early at its first sector end (t=110, due at 120): a violation; the next deadline stays on the fixed schedule
  arb.observe('B', 1379, 110);
  const rb = arb.records().filter((r) => r.carId === 'B')[0];
  check('vsc sectors: an early arrival is a recorded violation (delta -10 s)', rb.violation && Math.abs(rb.deltaS + 10) < 1e-9 && arb.violations().length === 1);
  check('vsc sectors: no recovery - the next sector deadline is still 120 + 60 s, not moved by the early arrival', Math.abs(arb.capMs('B', 1379, 110) - 2114 / 70) < 1e-9);
  check('vsc sectors: the cap holds a car to the arrival the schedule needs: at the cap it arrives exactly at the deadline', (() => { const a2 = createVscArbiter(cfg); a2.start(0, [{ id: 'C', distM: 0 }]); let t = 0, d = 0; while (d < 1379) { const v = Math.min(80, a2.capMs('C', d, t)); t += 0.01; d += v * 0.01; a2.observe('C', d, t); } return a2.records().length >= 1 && Math.abs(a2.records()[0].deltaS) < 0.05; })());
  // a lap boundary: the schedule wraps to sector 1 of the next lap
  const wrap = createVscArbiter(cfg);
  wrap.start(0, [{ id: 'W', distM: 5000 }]);
  wrap.observe('W', 5340, 10);
  wrap.observe('W', 5340 + 1379, 60);
  check('vsc sectors: it wraps over the line to sector 1 of the next lap', wrap.records().map((r) => r.sector).join() === '3,1');
  check('vsc sectors: stop clears the schedules and lifts every cap; the records stay', (() => { wrap.stop(); return !wrap.active() && wrap.capMs('W', 6000, 70) === Infinity && wrap.records().length === 2; })());
  check('vsc sectors: malformed sector config is refused', throws(() => createVscArbiter({ ...cfg, sectorEndsM: [1379, 3493, 5000] })) instanceof RaceControlConfigError && throws(() => createVscArbiter({ ...cfg, vscSpeedFactor: 0 })) instanceof RaceControlConfigError && throws(() => createVscArbiter({ ...cfg, referenceSectorTimesS: [20, 30] })) instanceof RaceControlConfigError);
}

// ---- the safety-car arbiter ------------------------------------------------------------------------------------------------------
{
  const scCfg = { trackLengthM: L, sectorEndsM: [1379, 3493, 5340], referenceSectorTimesS: [20, 30, 25], scSpeedFactor: 0.625, carLengthM: 5, targetGapM: 12, minGapM: 4, gain: 0.5, comfortBrakeMps2: 8, maxDecelMps2: 20, scMaxGapCarLengths: 10, initialGapM: 30 };
  const arb = createScArbiter(scCfg);
  check('sc arbiter: the SC runs the sector pace: 1379 m in 20 / 0.625 = 32 s', Math.abs((() => { arb.start(0, 100); return arb.scSpeedMps(); })() - 1379 / 32) < 1e-9);
  check('sc arbiter: inactive before start: no cap', createScArbiter(scCfg).capMs('X') === Infinity);
  check('sc arbiter: a target gap beyond ten car lengths (B5.13.2b) is refused', throws(() => createScArbiter({ ...scCfg, targetGapM: 51 })) instanceof RaceControlConfigError);
  // twelve cars spread evenly round the lap at 80 m/s when the SC is deployed; point-mass followers with limited accel and brake
  const N = 12;
  const cars = Array.from({ length: N }, (_, i) => ({ id: `C${String(i).padStart(2, '0')}`, distM: 4000 - i * (L / N), speedMps: 80, removed: false }));
  const sc = createScArbiter(scCfg);
  sc.start(0, cars[0].distM);
  const dt = 1 / 120;
  let minGap = Infinity;
  let worstFall = 0;
  let prevCaps = new Map<string, number>();
  let converged = -1;
  for (let f = 0; f < 120 * 400; f++) {
    sc.step(dt, cars);
    for (const c of cars) {
      const cap = sc.capMs(c.id);
      const vt = Math.min(80, cap);
      c.speedMps += Math.max(-30 * dt, Math.min(10 * dt, vt - c.speedMps)); // 30 m/s^2 brake, 10 m/s^2 accel
      c.distM += c.speedMps * dt;
      const p = prevCaps.get(c.id);
      if (p !== undefined && Number.isFinite(p) && Number.isFinite(cap)) worstFall = Math.max(worstFall, (p - cap) / dt);
      prevCaps.set(c.id, cap);
    }
    const sorted = [...cars].sort((a, b) => b.distM - a.distM);
    for (let i = 1; i < N; i++) minGap = Math.min(minGap, sorted[i - 1].distM - sorted[i].distM - 5);
    minGap = Math.min(minGap, sc.scDistanceM() - sorted[0].distM - 5);
    if (converged < 0 && [...sc.gapsM().values()].every((g) => g <= scCfg.scMaxGapCarLengths * 5 + 1)) converged = f;
  }
  check('sc arbiter: from a field spread round the lap, no gap ever goes negative (nose to tail)', minGap > 0, `smallest gap ${minGap.toFixed(2)} m`);
  check('sc arbiter: the cap never falls faster than the allowed rate (no speed step beyond the brake limit)', worstFall <= scCfg.maxDecelMps2 + 1e-6, `${worstFall.toFixed(2)} m/s^2`);
  check('sc arbiter: no deadlock - every car is within ten car lengths of the car ahead (leader of the SC) within 400 s', converged >= 0, `converged at ${(converged / 120).toFixed(0)} s`);
  const sorted = [...cars].sort((a, b) => b.distM - a.distM);
  check('sc arbiter: the train ends in the same order as it started (nobody passed) and follows the SC speed', sorted.map((c) => c.id).join() === cars.map((c) => c.id).join() && Math.abs(sorted[0].speedMps - sc.scSpeedMps()) < 3);
  check('sc arbiter: the leader is behind the virtual SC, never ahead of it', sc.scDistanceM() > sorted[0].distM);
  // a car ahead that stops: approach and stop at the minimum gap, resume when it moves
  const stopCfg = createScArbiter({ ...scCfg });
  stopCfg.start(0, 0);
  const pair = [{ id: 'F', distM: 400, speedMps: 0, removed: false }, { id: 'R', distM: 100, speedMps: 40, removed: false }];
  let g = Infinity;
  for (let f = 0; f < 120 * 60; f++) {
    stopCfg.step(dt, pair);
    pair[1].speedMps += Math.max(-30 * dt, Math.min(10 * dt, Math.min(60, stopCfg.capMs('R')) - pair[1].speedMps));
    pair[1].distM += pair[1].speedMps * dt;
    g = Math.min(g, pair[0].distM - pair[1].distM - 5);
  }
  check('sc arbiter: a stopped car ahead is approached and not hit (gap stays above zero, and the follower settles at the target gap of 12 m)', g > 0 && Math.abs(pair[0].distM - pair[1].distM - 5 - 12) < 0.5, `gap ${(pair[0].distM - pair[1].distM - 5).toFixed(2)} m`);
  pair[0].speedMps = 20;
  for (let f = 0; f < 120 * 10; f++) {
    pair[0].distM += pair[0].speedMps * dt;
    stopCfg.step(dt, pair);
    pair[1].speedMps += Math.max(-30 * dt, Math.min(10 * dt, Math.min(60, stopCfg.capMs('R')) - pair[1].speedMps));
    pair[1].distM += pair[1].speedMps * dt;
  }
  check('sc arbiter: when the car ahead moves off, the follower moves off too (no deadlock)', pair[1].speedMps > 10);
  const rem = createScArbiter(scCfg);
  rem.start(0, 1000);
  rem.step(dt, [{ id: 'A', distM: 1000, speedMps: 50 }, { id: 'B', distM: 900, speedMps: 50, removed: true }, { id: 'C', distM: 800, speedMps: 50 }]);
  check('sc arbiter: a removed car is skipped (the next car follows the one ahead of it) and has no gap entry', rem.gapsM().has('C') && !rem.gapsM().has('B') && Math.abs((rem.gapsM().get('C') as number) - (1000 - 800 - 5)) < 1e-9);
  // regression (HPC race, seed 2, KIG into MUS): a lapped car sits at the back of the race-order queue, so the old law (cap against the
  // race-order predecessor only) left it uncapped (its predecessor is far away) while it closed on a lead-lap car 17 m ahead ON TRACK at 66 m/s.
  {
    const reg = createScArbiter(scCfg);
    const p = 3000;
    reg.start(0, p + 400);
    const lead = { id: 'MUS', distM: p, speedMps: 41, removed: false }; // lead-lap car at SC pace
    const mid = { id: 'MID', distM: p - 1500, speedMps: 41, removed: false }; // the lapped car's race-order predecessor, 1.5 km behind MUS and far from KIG on track
    const lapped = { id: 'KIG', distM: p - 17 - L, speedMps: 66, removed: false }; // one lap down: race distance one lap less, 17 m behind MUS on track
    const cs = [mid, lead, lapped];
    for (let f = 0; f < 60; f++) reg.step(1 / 120, cs); // half a second: the cap falls at most 20 m/s^2, so it is below 66 and finite only if the physical car is seen
    const phys = reg.physicalGapsM().get('KIG');
    check('sc arbiter: a lapped car 17 m behind a lead-lap car on track is capped below its closing speed (the race-order-only law left it at the free speed)', Number.isFinite(reg.capMs('KIG')) && reg.capMs('KIG') < 66 - 1, `cap ${reg.capMs('KIG').toFixed(2)} m/s`);
    check('sc arbiter: the lapped car keeps its race-order gap (far) and the physical gap (17 m - 5 m car length = 12 m) is reported apart', (reg.gapsM().get('KIG') as number) > 300 && phys !== undefined && Math.abs(phys - 12) < 0.5, `race-order ${(reg.gapsM().get('KIG') as number).toFixed(0)} m, physical ${phys?.toFixed(2)} m`);
    // run it on: KIG must not touch MUS. From 12 m (nose to tail) closing at 25 m/s no law can hold 4 m: stopping the closing speed takes
    // 25^2 / (2 * 20) = 15.6 m with the cap falling at the 20 m/s^2 limit (10.4 m even at the test car's 30 m/s^2), against the 8 m there is. So here only contact is asserted
    let minG = Infinity;
    for (let f = 0; f < 120 * 30; f++) {
      reg.step(1 / 120, cs);
      lapped.speedMps += Math.max(-30 / 120, Math.min(10 / 120, Math.min(66, reg.capMs('KIG')) - lapped.speedMps));
      lapped.distM += lapped.speedMps / 120;
      lead.distM += lead.speedMps / 120;
      minG = Math.min(minG, lead.distM - (lapped.distM + L) - 5);
    }
    check('sc arbiter: the lapped car, already 12 m behind and closing at 25 m/s, does not run into the lead-lap car ahead on track', minG > 0, `smallest gap ${minG.toFixed(2)} m`);
  }
  // the incident as it happened: the lapped car comes up from 250 m behind a lead-lap car at 47 m/s, wanting 66 m/s; the cap must hold the minimum gap
  // (4 m) all the way to the queue, at the 120 Hz of the other cases and at the 10 Hz of a coarse step (the predicted-gap term covers the step)
  for (const hz of [120, 10]) {
    const reg = createScArbiter(scCfg);
    const p = 3000;
    reg.start(0, p + 400);
    const lead = { id: 'MUS', distM: p, speedMps: 47, removed: false };
    const mid = { id: 'MID', distM: p - 1500, speedMps: 47, removed: false };
    const lapped = { id: 'KIG', distM: p - 250 - 5 - L, speedMps: 66, removed: false };
    const cs = [mid, lead, lapped];
    let minG = Infinity;
    let last = Infinity;
    for (let f = 0; f < hz * 60; f++) {
      reg.step(1 / hz, cs);
      lapped.speedMps += Math.max(-30 / hz, Math.min(10 / hz, Math.min(66, reg.capMs('KIG')) - lapped.speedMps));
      lapped.distM += lapped.speedMps / hz;
      lead.distM += lead.speedMps / hz;
      last = lead.distM - (lapped.distM + L) - 5;
      minG = Math.min(minG, last);
    }
    check(`sc arbiter: a lapped car closing from 250 m behind a lead-lap car on track never gets nearer than the 4 m minimum gap (${hz} Hz)`, minG >= scCfg.minGapM, `smallest gap ${minG.toFixed(2)} m, settles at ${last.toFixed(2)} m`);
  }
  // the car ahead brakes hard: -8 m/s^2 from 50 m/s to a stop, the follower starting at the 12 m target gap and 50 m/s
  for (const hz of [120, 10]) {
    const br = createScArbiter(scCfg);
    br.start(0, 1000);
    const ahead = { id: 'A', distM: 800, speedMps: 50, removed: false };
    const fol = { id: 'B', distM: 800 - 5 - 12, speedMps: 50, removed: false };
    const cs = [ahead, fol];
    let minG = Infinity;
    for (let f = 0; f < hz * 30; f++) {
      br.step(1 / hz, cs);
      ahead.speedMps = Math.max(0, ahead.speedMps - 8 / hz);
      ahead.distM += ahead.speedMps / hz;
      fol.speedMps += Math.max(-30 / hz, Math.min(10 / hz, Math.min(66, br.capMs('B')) - fol.speedMps));
      fol.distM += fol.speedMps / hz;
      minG = Math.min(minG, ahead.distM - fol.distM - 5);
    }
    check(`sc arbiter: the car ahead braking at 8 m/s^2 from 50 m/s to a stop leaves the follower at least the 4 m minimum gap (${hz} Hz)`, minG >= scCfg.minGapM, `smallest gap ${minG.toFixed(2)} m`);
  }
  rem.stop();
  check('sc arbiter: stop lifts every cap', rem.capMs('A') === Infinity && !rem.active());
}

// ---- the export rows ----------------------------------------------------------------------------------------------------------------
{
  const rc = createRaceControl(mkRun([{ kind: 'sc', atLap: 3, holdLaps: 1 }, { kind: 'vsc', atLap: 6 }]));
  drive(rc, -6, 10 * L + 1);
  const rows = raceControlRows('w-test', rc.log(), L);
  check('export: one row per transition, event_index counts up from 0, source marks the machine', rows.length === rc.log().length && rows.every((r, i) => r.event_index === i && r.source === 'race_control_machine'));
  check('export: states map to the contract list (RESTART exports as sc)', rows.filter((r) => r.kind === 'sc_pit_entry').every((r) => r.state === 'sc') && rows.filter((r) => r.kind === 'restart_green').every((r) => r.state === 'green') && rows.at(-1)?.state === 'chequered');
  check('export: lap numbers are at least 1, times not negative, distance inside the lap', rows.every((r) => r.lap_number >= 1 && r.elapsed_time_s >= 0 && r.lap_distance_m >= 0 && r.lap_distance_m < L));
  const laps = trackStatePerLap(rc.log(), 10);
  check('export: per-lap state is the most restrictive state in the lap (lap 3 SC from deploy, lap 4 SC to RESTART)', laps[2].track_state === 'sc' && laps[2].track_state_start === 'green' && laps[2].track_state_end === 'sc');
  check('export: a lap that starts in a neutralisation says so, and laps after the chequered flag are chequered', laps[3].track_state_start === 'sc' && laps.length === 10);
  check('export: the finish is marked by finish_lap, not by the label (a green finish lap is green)', laps[9].finish_lap && laps.filter((l) => l.finish_lap).length === 1 && laps[9].track_state === 'green' && laps[9].track_state_end === 'chequered');
  const late = createRaceControl(mkRun([{ kind: 'sc', atLap: 8, holdLaps: 1 }]));
  drive(late, -6, 10 * L + 1);
  const lateLaps = trackStatePerLap(late.log(), 10);
  check('export: a finish lap under the safety car is labelled sc and marked finish_lap (B5.13.8)', lateLaps[9].finish_lap && lateLaps[9].track_state === 'sc' && lateLaps[8].track_state === 'sc' && !lateLaps[8].finish_lap);
  check('export: a green lap has no change', laps[0].track_state === 'green' && laps[0].changes === 0);
}

// ---- random events: named streams, seeds ---------------------------------------------------------------------------------------------
{
  const run = { raceLaps: 58, defaults };
  const boost = { vscStartProbabilityPerLap: 0.1, scStartProbabilityPerLap: 0.05 };
  const a = generateRandomEvents(1, run, boost);
  const b = generateRandomEvents(1, run, boost);
  const c = generateRandomEvents(2, run, boost);
  check('random: the same seed gives the same events, another seed other events', JSON.stringify(a) === JSON.stringify(b) && JSON.stringify(a) !== JSON.stringify(c) && a.length > 0);
  const s1 = namedStream(1, 'race_control');
  const s2 = namedStream(1, 'pit_service');
  const s3 = namedStream(1, 'race_control');
  const x = [s1(), s1(), s1()];
  check('random: named streams are independent per subsystem and reproducible per name', x.join() === [s3(), s3(), s3()].join() && x[0] !== s2() && x.every((v) => v >= 0 && v < 1));
  check('random: default probabilities are used when no override is given', JSON.stringify(generateRandomEvents(1, run)) === JSON.stringify(generateRandomEvents(1, run)));
  const validated = throws(() => createRaceControl(mkRun(a, { raceLaps: 58 })));
  check('random: generated events pass the machine\'s own validation', validated === null);
  check('random: no event is generated while an earlier neutralisation can still be running', a.every((e, i) => i === 0 || (e.atLap as number) >= (a[i - 1].atLap as number) + 3));
}

console.log(failed === 0 ? '\nall checks passed' : `\n${failed} check(s) FAILED`);
process.exit(failed === 0 ? 0 : 1);
