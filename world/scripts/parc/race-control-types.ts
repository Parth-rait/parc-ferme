/**
 * Parc Fermé W3 stream 1: the types of the race-control state machine. FROZEN at S1-1 (2026-12-01).
 *
 * Stream 2 (pit, tyre sets) imports this file read-only. A change here needs the owner and a note to both streams.
 *
 * The machine is a pure function of its inputs: (config, events, the leader's race distance and the race clock).
 * No clock, no environment, no inherited World code. States (LLD 8.5): GREEN, VSC, SC, RESTART, CHEQUERED.
 * YELLOW stays the inherited per-zone flag and is not a machine state. RED is not a state: asking for it is refused
 * (CLAUDE.md invariant 10), as are wet tyres and Low Grip.
 */

export type RaceControlMode = 'GREEN' | 'VSC' | 'SC' | 'RESTART' | 'CHEQUERED';

/** What a scripted or random event asks the Race Director to do. `red`, `wet` and `low_grip` are refused, never run. */
export type RaceEventKind = 'vsc' | 'sc';

export interface RaceEvent {
  kind: RaceEventKind;
  /** Trigger by race position: the leader is `atLapFraction` of the way through lap `atLap` (1-based). Exactly one of atLap and atTimeS. */
  atLap?: number;
  /** 0 to 1; default 0.5. Only with atLap. */
  atLapFraction?: number;
  /** Trigger by race clock (s since lights out). */
  atTimeS?: number;
  /** Leader laps the neutralisation lasts at least (default from the config). Counted as Control Line crossings after deploy. */
  holdLaps?: number;
  /** Free text recorded in the transition (for example "scripted" or "random seed 1"). */
  note?: string;
}

/** The values of config/world/race_control_defaults.yaml (read from its generated JSON), one number each. */
export interface RaceControlDefaults {
  vscSpeedFactor: number;
  scSpeedFactor: number;
  vscHoldLaps: number;
  scHoldLaps: number;
  vscEndDelayS: number;
  vscGreenLightsOffS: number;
  scMaxGapCarLengths: number;
  pitLaneSpeedLimitKph: number;
  raceDistanceFloorKm: number;
  overtakeModeDisabledInSc: boolean;
  randomVscStartProbabilityPerLap: number;
  randomScStartProbabilityPerLap: number;
}

/** What one run adds to the defaults. */
export interface RaceControlRun {
  /** Centreline length in metres (5340 on rwanda_official_short). */
  trackLengthM: number;
  /** Race distance in laps (58 on rwanda_official_short: B2.5.2). */
  raceLaps: number;
  /** Where the safety car turns into the pit lane, as metres along the centreline (5086 on rwanda_official_short). */
  scPitEntryS: number;
  /** Where Overtake is re-enabled after a restart (the Detection Line), metres along the centreline; null = at once. */
  detectionLineS: number | null;
  /** Ordered by trigger; the machine sorts them by trigger point and never reorders equal ones. */
  events: RaceEvent[];
  defaults: RaceControlDefaults;
}

/** What the machine is told every field step. `leaderDistanceM` is the race distance of the race leader (starts at -6 m on the grid). */
export interface RaceControlInput {
  raceTimeS: number;
  leaderDistanceM: number;
}

/** Read-only gates for the field, the arbiter, the pit module and the exporters. */
export interface RaceControlView {
  mode: RaceControlMode;
  /** Leader's lap number, 1-based (lap 1 ends at race distance L). */
  leaderLap: number;
  /** Cars may pass on track (GREEN and CHEQUERED only). */
  overtakingAllowed: boolean;
  /** The Overtake energy mode may be used (false under SC, during the restart, and until the Detection Line after it). */
  overtakeModeAllowed: boolean;
  /** Factor on the green speed plan: 1 in GREEN, RESTART and CHEQUERED; the config's factor under VSC and SC. */
  speedFactor: number;
  /** The pit lane is always open to stops (B5.12.3, B5.13.3 allow tyre stops). */
  pitEntryOpen: true;
  /** Pit lane speed limit, unchanged by any state. */
  laneSpeedKph: number;
  /** "SAFETY CAR IN THIS LAP" has been sent: the SC enters the pit lane at `scPitEntryS` this lap. */
  scInThisLap: boolean;
  /** VSC ENDING has been sent and the green light is pending. */
  vscEnding: boolean;
  /** Per-lap energy limits are unchanged in every dry state (the Low Grip exception is out of scope). */
  energyLapCounting: 'unchanged';
}

export type TransitionKind =
  | 'vsc_deployed'
  | 'vsc_ending'
  | 'vsc_green'
  | 'vsc_green_lights_off'
  | 'sc_deployed'
  | 'sc_in_this_lap'
  | 'sc_pit_entry'
  | 'restart_green'
  | 'chequered'
  | 'event_ignored'
  | 'event_escalated';

/** One recorded change or message. `from` and `to` are equal for messages that do not change the mode. */
export interface RaceControlTransition {
  kind: TransitionKind;
  raceTimeS: number;
  leaderDistanceM: number;
  leaderLap: number;
  from: RaceControlMode;
  to: RaceControlMode;
  /** The FIA message text where the rules give one, else a short reason. */
  message: string;
  /** Index into the run's sorted event list, or null for a transition the machine makes by itself. */
  eventIndex: number | null;
  /** True when the race finished with the SC deployed (B5.13.8). Only on `chequered`. */
  underSafetyCar?: boolean;
}

export interface RaceControlStep {
  view: RaceControlView;
  /** The transitions made or recorded by this call, in order. */
  transitions: RaceControlTransition[];
}

export interface RaceControl {
  update(input: RaceControlInput): RaceControlStep;
  view(): RaceControlView;
  /** Everything recorded so far, in order. */
  log(): readonly RaceControlTransition[];
  /** Asking for a red flag, wet tyres or Low Grip is refused with this error. */
  requestUnsupported(what: 'red_flag' | 'wet_tyres' | 'low_grip'): never;
}

/** Thrown for red flag, wet tyres, Low Grip: UNSUPPORTED in version one (CLAUDE.md invariant 10). */
export class UnsupportedRaceStateError extends Error {
  constructor(public readonly what: string) {
    super(`UNSUPPORTED: ${what} is not simulated in version one (CLAUDE.md invariant 10); the request is refused, not approximated`);
    this.name = 'UnsupportedRaceStateError';
  }
}

/** Thrown for a malformed run or event list. */
export class RaceControlConfigError extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'RaceControlConfigError';
  }
}
