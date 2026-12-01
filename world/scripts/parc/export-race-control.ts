/**
 * Parc Fermé W3 stream 1 (S1-5): the race-control machine's log as export rows.
 *
 * Rows follow the existing `race_control` table (contracts RaceControlRow: race_id, event_index, elapsed_time_s,
 * lap_number, state, source, kind, text, detail, lap_distance_m). The contract's `state` list has no RESTART, so the
 * restart window (safety car in the pit lane, no passing yet) is exported as `sc` with the kind `sc_pit_entry`; the
 * contract is not edited here. `source` is `race_control_machine`, so these rows are told apart from the World's own log.
 * `trackStatePerLap` gives the per-lap label proposed in LLD 5.5: the most restrictive state in the lap, with its start and end.
 */
import type { RaceControlMode, RaceControlTransition } from './race-control-types';

export type ContractState = 'green' | 'yellow' | 'vsc' | 'sc' | 'red' | 'chequered';
export const CONTRACT_STATE: Readonly<Record<RaceControlMode, ContractState>> = { GREEN: 'green', VSC: 'vsc', SC: 'sc', RESTART: 'sc', CHEQUERED: 'chequered' };
/** GREEN < YELLOW < VSC < SC < RED, as LLD 5.5 proposes (RESTART counts as SC). */
const SEVERITY: Record<ContractState, number> = { green: 0, yellow: 1, vsc: 2, sc: 3, red: 4, chequered: 5 };

export interface RaceControlRow {
  race_id: string;
  event_index: number;
  elapsed_time_s: number;
  lap_number: number;
  state: ContractState;
  source: 'race_control_machine';
  kind: string;
  text: string;
  detail: string;
  lap_distance_m: number;
}

export function raceControlRows(raceId: string, log: readonly RaceControlTransition[], trackLengthM: number, firstEventIndex = 0): RaceControlRow[] {
  return log.map((t, i) => ({
    race_id: raceId,
    event_index: firstEventIndex + i,
    elapsed_time_s: Math.max(0, t.raceTimeS),
    lap_number: Math.max(1, t.leaderLap),
    state: CONTRACT_STATE[t.to],
    source: 'race_control_machine' as const,
    kind: t.kind,
    text: t.message,
    detail: `from=${t.from} to=${t.to} event=${t.eventIndex ?? 'none'}${t.underSafetyCar ? ' under_safety_car=true' : ''}`,
    lap_distance_m: ((t.leaderDistanceM % trackLengthM) + trackLengthM) % trackLengthM,
  }));
}

export interface LapTrackState {
  lap: number;
  track_state: ContractState;
  track_state_start: ContractState;
  track_state_end: ContractState;
  changes: number;
  /** The lap in which the chequered flag fell (the leader's last lap). */
  finish_lap: boolean;
}

/** The race-control state per leader lap. Lap n runs from the crossing that completes lap n-1 to the one that completes lap n. */
export function trackStatePerLap(log: readonly RaceControlTransition[], raceLaps: number): LapTrackState[] {
  const out: LapTrackState[] = [];
  let state: ContractState = 'green';
  let i = 0;
  for (let lap = 1; lap <= raceLaps; lap++) {
    const start = state;
    let worst: ContractState = (state as ContractState) === 'chequered' ? 'green' : state;
    let changes = 0;
    while (i < log.length && log[i].leaderLap <= lap) {
      const next = CONTRACT_STATE[log[i].to];
      if (next !== state) changes++;
      state = next;
      // the finish is marked by `finish_lap`, not by the label: a lap's label is its most restrictive neutralisation state
      if (state !== 'chequered' && SEVERITY[state] > SEVERITY[worst]) worst = state;
      i++;
    }
    out.push({ lap, track_state: worst, track_state_start: start, track_state_end: state, changes, finish_lap: state === 'chequered' });
    if (state === 'chequered') {
      for (let l = lap + 1; l <= raceLaps; l++) out.push({ lap: l, track_state: 'chequered', track_state_start: 'chequered', track_state_end: 'chequered', changes: 0, finish_lap: false });
      break;
    }
  }
  return out;
}
