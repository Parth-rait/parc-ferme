/**
 * Parc Fermé W3 stream 1 (S1-2): the race-control state machine. New module; no inherited World code is read or edited.
 *
 * GREEN -> VSC | SC, VSC -> GREEN | SC, SC -> RESTART, RESTART -> GREEN | SC, any -> CHEQUERED (terminal).
 * Rules followed (FIA Section B, Issue as quoted in W3_PLAN.md): B5.12.1 to B5.12.5 (VSC deployed, ending, green after
 * 10 to 15 s, lights off after 30 s, laps counted), B5.13.1 to B5.13.8 (safety car deployed, "SAFETY CAR IN THIS LAP", the SC
 * enters the pit lane, restart at the Control Line, still deployed on the last lap), B5.16.1 (the chequered flag at the
 * Control Line). Values come from config/world/race_control_defaults.json (generated from the YAML; ASSUMED where the FIA
 * gives no number). The machine is a pure function of (run, leader race distance, race clock): the same inputs give the same
 * transition log. Events at the same trigger moment are applied in canonical order (priority: SC before VSC, then the
 * event's index in the run's list). Red flag, wet tyres and Low Grip are refused (UnsupportedRaceStateError).
 * The VSC speed constraint is a pluggable function (default: the config's speed fraction); a sector-delta model can replace it.
 */
import { createHash } from 'node:crypto';
import { existsSync, readFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import {
  RaceControlConfigError,
  UnsupportedRaceStateError,
  type RaceControl,
  type RaceControlDefaults,
  type RaceControlInput,
  type RaceControlMode,
  type RaceControlRun,
  type RaceControlStep,
  type RaceControlTransition,
  type RaceControlView,
  type RaceEvent,
  type TransitionKind,
} from './race-control-types';

const REPO = resolve(__dirname, '..', '..', '..');
export const DEFAULTS_JSON = join(REPO, 'config', 'world', 'race_control_defaults.json');
export const DEFAULTS_YAML = join(REPO, 'config', 'world', 'race_control_defaults.yaml');

/** Which mode may follow which. CHEQUERED is terminal. Same-mode messages are not transitions. */
export const VALID_TRANSITIONS: Readonly<Record<RaceControlMode, readonly RaceControlMode[]>> = {
  GREEN: ['VSC', 'SC', 'CHEQUERED'],
  VSC: ['GREEN', 'SC', 'CHEQUERED'],
  SC: ['RESTART', 'CHEQUERED'],
  RESTART: ['GREEN', 'SC', 'CHEQUERED'],
  CHEQUERED: [],
};
export function isValidTransition(from: RaceControlMode, to: RaceControlMode): boolean {
  return VALID_TRANSITIONS[from].includes(to);
}

// ---- config ------------------------------------------------------------------------------------------------------------

const SNAKE_TO_CAMEL: Record<string, keyof RaceControlDefaults> = {
  vsc_speed_factor: 'vscSpeedFactor',
  sc_speed_factor: 'scSpeedFactor',
  vsc_hold_laps: 'vscHoldLaps',
  sc_hold_laps: 'scHoldLaps',
  vsc_end_delay_s: 'vscEndDelayS',
  vsc_green_lights_off_s: 'vscGreenLightsOffS',
  sc_max_gap_car_lengths: 'scMaxGapCarLengths',
  pit_lane_speed_limit_kph: 'pitLaneSpeedLimitKph',
  race_distance_floor_km: 'raceDistanceFloorKm',
  overtake_mode_disabled_in_sc: 'overtakeModeDisabledInSc',
  random_vsc_start_probability_per_lap: 'randomVscStartProbabilityPerLap',
  random_sc_start_probability_per_lap: 'randomScStartProbabilityPerLap',
};

/** Reads the generated JSON and refuses it if the YAML it came from has changed. */
export function loadRaceControlDefaults(jsonPath = DEFAULTS_JSON, yamlPath = DEFAULTS_YAML): RaceControlDefaults {
  if (!existsSync(jsonPath)) throw new RaceControlConfigError(`race-control defaults ${jsonPath} do not exist`);
  const doc = JSON.parse(readFileSync(jsonPath, 'utf8')) as { schema: string; yaml_sha256: string; defaults: Record<string, number | boolean> };
  if (doc.schema !== 'parc.race-control-defaults/1') throw new RaceControlConfigError(`race-control defaults: unknown schema ${doc.schema}`);
  if (existsSync(yamlPath)) {
    const sha = 'sha256:' + createHash('sha256').update(readFileSync(yamlPath)).digest('hex');
    if (sha !== doc.yaml_sha256) throw new RaceControlConfigError('race-control defaults JSON does not match its YAML: regenerate it');
  }
  const out: Record<string, number | boolean> = {};
  for (const [snake, camel] of Object.entries(SNAKE_TO_CAMEL)) {
    const v = doc.defaults[snake];
    if (v === undefined) throw new RaceControlConfigError(`race-control defaults: ${snake} is missing`);
    out[camel] = v;
  }
  return out as unknown as RaceControlDefaults;
}

function finite(x: unknown): x is number {
  return typeof x === 'number' && Number.isFinite(x);
}

function validateRun(run: RaceControlRun): void {
  const bad = (m: string): never => {
    throw new RaceControlConfigError(`race-control run: ${m}`);
  };
  if (!run || typeof run !== 'object') bad('missing');
  if (!finite(run.trackLengthM) || run.trackLengthM <= 0) bad('trackLengthM must be a positive number');
  if (!Number.isInteger(run.raceLaps) || run.raceLaps < 1) bad('raceLaps must be a positive whole number');
  if (!finite(run.scPitEntryS) || run.scPitEntryS < 0 || run.scPitEntryS >= run.trackLengthM) bad('scPitEntryS must be on the track');
  if (run.detectionLineS !== null && (!finite(run.detectionLineS) || run.detectionLineS < 0 || run.detectionLineS >= run.trackLengthM)) bad('detectionLineS must be null or on the track');
  if (!Array.isArray(run.events)) bad('events must be a list');
  if (!run.defaults) bad('defaults missing');
  const d = run.defaults;
  for (const k of Object.values(SNAKE_TO_CAMEL)) {
    const v = (d as unknown as Record<string, unknown>)[k];
    if (k === 'overtakeModeDisabledInSc' ? typeof v !== 'boolean' : !finite(v)) bad(`defaults.${k} is missing or not valid`);
  }
  if (!(d.vscSpeedFactor > 0 && d.vscSpeedFactor <= 1) || !(d.scSpeedFactor > 0 && d.scSpeedFactor <= 1)) bad('speed factors must be in (0, 1]');
  if (!(d.vscHoldLaps >= 1) || !(d.scHoldLaps >= 1) || !(d.vscEndDelayS >= 0)) bad('hold laps must be at least 1 and the end delay not negative');
  run.events.forEach((e, i) => validateEvent(e, i, run));
}

function validateEvent(e: RaceEvent, i: number, run: RaceControlRun): void {
  const bad = (m: string): never => {
    throw new RaceControlConfigError(`race-control event ${i}: ${m}`);
  };
  if (!e || typeof e !== 'object') bad('not an object');
  const kind = (e as { kind: string }).kind;
  if (kind === 'red' || kind === 'red_flag') throw new UnsupportedRaceStateError('red_flag');
  if (kind === 'wet' || kind === 'wet_tyres') throw new UnsupportedRaceStateError('wet_tyres');
  if (kind === 'low_grip') throw new UnsupportedRaceStateError('low_grip');
  if (kind !== 'vsc' && kind !== 'sc') bad(`unknown kind ${String(kind)}`);
  const hasLap = e.atLap !== undefined;
  const hasTime = e.atTimeS !== undefined;
  if (hasLap === hasTime) bad('exactly one of atLap and atTimeS is required');
  if (hasLap) {
    if (!Number.isInteger(e.atLap) || (e.atLap as number) < 1 || (e.atLap as number) > run.raceLaps) bad(`atLap must be a lap from 1 to ${run.raceLaps}`);
    if (e.atLapFraction !== undefined && (!finite(e.atLapFraction) || e.atLapFraction < 0 || e.atLapFraction >= 1)) bad('atLapFraction must be in [0, 1)');
  } else {
    if (e.atLapFraction !== undefined) bad('atLapFraction goes with atLap');
    if (!finite(e.atTimeS) || (e.atTimeS as number) < 0) bad('atTimeS must be a non-negative number');
  }
  if (e.holdLaps !== undefined && (!Number.isInteger(e.holdLaps) || e.holdLaps < 1)) bad('holdLaps must be a whole number of at least 1');
}

// ---- named random stream for the optional seeded process ----------------------------------------------------------------

/** mulberry32 on a 32-bit seed taken from sha256(`${seed}:${stream}`): one independent stream per subsystem name. */
export function namedStream(seed: number | string, stream: string): () => number {
  const h = createHash('sha256').update(`${seed}:${stream}`).digest();
  let a = h.readUInt32LE(0);
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/** Seeded random events on the stream `race_control`. Every lap draws the same three numbers, so the stream does not depend on what fired. */
export function generateRandomEvents(
  seed: number | string,
  run: { raceLaps: number; defaults: RaceControlDefaults },
  overrides: { vscStartProbabilityPerLap?: number; scStartProbabilityPerLap?: number } = {},
): RaceEvent[] {
  const next = namedStream(seed, 'race_control');
  const pVsc = overrides.vscStartProbabilityPerLap ?? run.defaults.randomVscStartProbabilityPerLap;
  const pSc = overrides.scStartProbabilityPerLap ?? run.defaults.randomScStartProbabilityPerLap;
  const events: RaceEvent[] = [];
  let freeFromLap = 1;
  for (let lap = 1; lap <= run.raceLaps; lap++) {
    const uSc = next();
    const uVsc = next();
    const frac = Math.floor(next() * 1000) / 1000;
    if (lap < freeFromLap) continue;
    if (uSc < pSc) {
      events.push({ kind: 'sc', atLap: lap, atLapFraction: frac, note: `random seed ${seed}` });
      freeFromLap = lap + run.defaults.scHoldLaps + 2;
    } else if (uVsc < pVsc) {
      events.push({ kind: 'vsc', atLap: lap, atLapFraction: frac, note: `random seed ${seed}` });
      freeFromLap = lap + run.defaults.vscHoldLaps + 2;
    }
  }
  return events;
}

// ---- the machine ---------------------------------------------------------------------------------------------------------

export interface VscContext {
  raceTimeS: number;
  leaderDistanceM: number;
  defaults: RaceControlDefaults;
}
export interface RaceControlOptions {
  /** The VSC speed constraint as a factor on the green plan, 0 < f <= 1. Default: the config's speed fraction. A sector-delta model plugs in here. */
  vscSpeedFactor?: (ctx: VscContext) => number;
}

const PRIORITY: Record<'sc' | 'vsc', number> = { sc: 0, vsc: 1 };
const BACKWARD_TOLERANCE_M = 1e-3; // cars creep back by micrometres after lights out (LLD 5.5)

export function createRaceControl(run: RaceControlRun, options: RaceControlOptions = {}): RaceControl {
  validateRun(run);
  const d = run.defaults;
  const L = run.trackLengthM;
  const vscFactorFn = options.vscSpeedFactor ?? ((c: VscContext) => c.defaults.vscSpeedFactor);
  const events = run.events.map((e, index) => ({ e, index, fired: false }));

  let mode: RaceControlMode = 'GREEN';
  let lastTime = -Infinity;
  let lastDist = -Infinity;
  let lapsDone = 0;
  const lapsOf = (dist: number): number => Math.max(0, Math.floor(dist / L + 1e-12));
  let active: { kind: 'vsc' | 'sc'; eventIndex: number; baselineLaps: number; holdLaps: number } | null = null;
  let vscEnding = false;
  let vscGreenAt: number | null = null;
  let lightsOffAt: number | null = null;
  let scInThisLap = false;
  let detectionPending = false;
  const log: RaceControlTransition[] = [];

  function viewNow(dist: number, time: number): RaceControlView {
    let factor = 1;
    if (mode === 'SC') factor = d.scSpeedFactor;
    else if (mode === 'VSC') {
      factor = vscFactorFn({ raceTimeS: time, leaderDistanceM: dist, defaults: d });
      if (!finite(factor) || !(factor > 0 && factor <= 1)) throw new RaceControlConfigError(`VSC speed constraint returned ${String(factor)}; it must be in (0, 1]`);
    }
    return {
      mode,
      leaderLap: Math.min(run.raceLaps, lapsOf(Number.isFinite(dist) ? dist : 0) + 1),
      overtakingAllowed: mode === 'GREEN' || mode === 'CHEQUERED',
      overtakeModeAllowed: !(mode === 'RESTART' || (mode === 'SC' && d.overtakeModeDisabledInSc) || detectionPending),
      speedFactor: factor,
      pitEntryOpen: true,
      laneSpeedKph: d.pitLaneSpeedLimitKph,
      scInThisLap,
      vscEnding,
      energyLapCounting: 'unchanged',
    };
  }

  function record(kind: TransitionKind, to: RaceControlMode, time: number, dist: number, message: string, eventIndex: number | null, extra: Partial<RaceControlTransition> = {}): RaceControlTransition {
    if (to !== mode && !isValidTransition(mode, to)) throw new RaceControlConfigError(`internal: invalid transition ${mode} -> ${to} (${kind})`);
    const t: RaceControlTransition = { kind, raceTimeS: time, leaderDistanceM: dist, leaderLap: Math.min(run.raceLaps, lapsOf(dist) + 1), from: mode, to, message, eventIndex, ...extra };
    mode = to;
    log.push(t);
    return t;
  }

  function trigger(e: RaceEvent): { atDist: number | null; atTime: number | null } {
    if (e.atLap !== undefined) return { atDist: (e.atLap - 1 + (e.atLapFraction ?? 0.5)) * L, atTime: null };
    return { atDist: null, atTime: e.atTimeS as number };
  }

  /** Read through a function so the compiler does not narrow `mode` across the calls that change it. */
  function finished(): boolean {
    return mode === 'CHEQUERED';
  }

  function update(input: RaceControlInput): RaceControlStep {
    if (!input || !finite(input.raceTimeS) || !finite(input.leaderDistanceM)) throw new RaceControlConfigError('race-control input: raceTimeS and leaderDistanceM must be finite numbers');
    if (input.raceTimeS < lastTime) throw new RaceControlConfigError(`race-control input: the race clock went backwards (${input.raceTimeS} < ${lastTime})`);
    if (input.leaderDistanceM < lastDist - BACKWARD_TOLERANCE_M) throw new RaceControlConfigError(`race-control input: the leader's distance went backwards (${input.leaderDistanceM} < ${lastDist})`);
    const time = input.raceTimeS;
    const dist = Math.max(input.leaderDistanceM, lastDist);
    const made: RaceControlTransition[] = [];
    const rec = (...a: Parameters<typeof record>): void => {
      made.push(record(...a));
    };

    if (mode !== 'CHEQUERED') {
      // 1. timed items
      if (mode === 'VSC' && vscEnding && vscGreenAt !== null && time >= vscGreenAt) {
        rec('vsc_green', 'GREEN', time, dist, 'VSC green: racing may resume', active?.eventIndex ?? null);
        lightsOffAt = vscGreenAt + d.vscGreenLightsOffS;
        active = null;
        vscEnding = false;
        vscGreenAt = null;
      }
      if (lightsOffAt !== null && time >= lightsOffAt) {
        rec('vsc_green_lights_off', mode, time, dist, 'VSC green lights extinguished (30 s after green)', null);
        lightsOffAt = null;
      }
      // 2. the safety car turns into the pit lane at its entry point (position inside the lap that "SAFETY CAR IN THIS LAP" announced)
      if (mode === 'SC' && scInThisLap && lapsOf(dist) === lapsDone && dist - lapsDone * L >= run.scPitEntryS) {
        rec('sc_pit_entry', 'RESTART', time, dist, 'Safety car enters the pit lane: restart at the next Control Line', active?.eventIndex ?? null);
        scInThisLap = false;
      }
      // 3. Control Line crossings by the leader, one at a time
      const now = lapsOf(dist);
      while (lapsDone < now && !finished()) {
        lapsDone++;
        crossing(lapsDone, time, dist, rec);
      }
      // 4. events whose trigger moment has been reached, in canonical order
      if (!finished()) {
        const due = events
          .filter((x) => !x.fired)
          .filter((x) => {
            const t = trigger(x.e);
            return t.atDist !== null ? dist >= t.atDist : time >= (t.atTime as number);
          })
          .sort((a, b) => PRIORITY[a.e.kind] - PRIORITY[b.e.kind] || a.index - b.index);
        for (const x of due) {
          x.fired = true;
          apply(x.e, x.index, time, dist, rec);
        }
      }
      // 5. Overtake mode returns at the Detection Line after a restart
      if (detectionPending && mode === 'GREEN' && run.detectionLineS !== null && dist - lapsOf(dist) * L >= run.detectionLineS) detectionPending = false;
    }
    lastTime = time;
    lastDist = dist;
    return { view: viewNow(dist, time), transitions: made };
  }

  function crossing(lap: number, time: number, dist: number, rec: (...a: Parameters<typeof record>) => void): void {
    if (lap >= run.raceLaps) {
      const underSc = mode === 'SC' || mode === 'RESTART';
      rec('chequered', 'CHEQUERED', time, dist, underSc ? 'Chequered flag shown with the safety car still deployed (B5.13.8)' : 'Chequered flag', null, { underSafetyCar: mode === 'SC' });
      active = null;
      scInThisLap = false;
      vscEnding = false;
      vscGreenAt = null;
      return;
    }
    if (mode === 'SC' && scInThisLap) {
      // the pit-entry point and this crossing fell in one step: the safety car is in, racing resumes here
      rec('sc_pit_entry', 'RESTART', time, dist, 'Safety car enters the pit lane: restart at the next Control Line', active?.eventIndex ?? null);
      scInThisLap = false;
    }
    if (mode === 'RESTART') {
      rec('restart_green', 'GREEN', time, dist, 'Racing resumes at the Control Line', active?.eventIndex ?? null);
      detectionPending = run.detectionLineS !== null;
      active = null;
      return;
    }
    if (mode === 'SC' && active && !scInThisLap) {
      const held = lap - active.baselineLaps;
      // B5.13.8: still deployed at the beginning of the last lap, it stays until the flag
      if (held >= active.holdLaps && lap < run.raceLaps - 1) {
        scInThisLap = true;
        rec('sc_in_this_lap', 'SC', time, dist, 'SAFETY CAR IN THIS LAP', active.eventIndex);
      }
      return;
    }
    if (mode === 'VSC' && active && !vscEnding) {
      if (lap - active.baselineLaps >= active.holdLaps) {
        vscEnding = true;
        vscGreenAt = time + d.vscEndDelayS;
        rec('vsc_ending', 'VSC', time, dist, 'VSC ENDING', active.eventIndex);
      }
    }
  }

  function apply(e: RaceEvent, index: number, time: number, dist: number, rec: (...a: Parameters<typeof record>) => void): void {
    const hold = e.holdLaps ?? (e.kind === 'sc' ? d.scHoldLaps : d.vscHoldLaps);
    if (e.kind === 'vsc') {
      if (mode === 'GREEN') {
        rec('vsc_deployed', 'VSC', time, dist, 'VSC DEPLOYED', index);
        active = { kind: 'vsc', eventIndex: index, baselineLaps: lapsDone, holdLaps: hold };
        vscEnding = false;
        vscGreenAt = null;
      } else rec('event_ignored', mode, time, dist, `VSC request ignored: the race is already in ${mode}`, index);
      return;
    }
    if (mode === 'GREEN' || mode === 'VSC' || mode === 'RESTART') {
      const escalation = mode === 'VSC';
      rec(escalation ? 'event_escalated' : 'sc_deployed', 'SC', time, dist, 'SAFETY CAR DEPLOYED', index);
      active = { kind: 'sc', eventIndex: index, baselineLaps: lapsDone, holdLaps: hold };
      vscEnding = false;
      vscGreenAt = null;
      scInThisLap = false;
      detectionPending = false;
    } else rec('event_ignored', mode, time, dist, `SC request ignored: the safety car is already deployed (${mode})`, index);
  }

  return {
    update,
    view: () => viewNow(Number.isFinite(lastDist) ? lastDist : 0, Number.isFinite(lastTime) ? lastTime : 0),
    log: () => log,
    requestUnsupported(what: 'red_flag' | 'wet_tyres' | 'low_grip'): never {
      throw new UnsupportedRaceStateError(what);
    },
  };
}

/** A hash of the machine's observable state, for the determinism test at fixed frame intervals. */
export function stateHash(rc: RaceControl): string {
  return createHash('sha256').update(JSON.stringify({ v: rc.view(), n: rc.log().length, last: rc.log().at(-1) ?? null })).digest('hex').slice(0, 16);
}
