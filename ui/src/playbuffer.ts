// One lap of read-ahead for Play (lead decision, D-record pending). Pure, no React and no network.
//
// Play is the person's request for the cut to advance, so while it runs the next lap's /api/race/state and
// /api/race/positions may be fetched during the current lap's animation. The API still enforces each
// request's own cut. Nothing here is ever drawn: an entry is read out only for exactly its own race and
// cut, and only when the shown cut has become that cut. A pause, a scrub, a new cut or a new race clears it.
// Scrubbing and pausing never read ahead, and a view that is not Play requests only the cut it shows.

import type { PositionSamplesPayload, RaceState } from "./types";

/** The one cut Play may read ahead: the lap after the shown one, only while playing, only when the shown cut
 * is the cut the person asked for, and never past the last lap. */
export function prefetchTarget(f: {
  playing: boolean;
  raceId: string | null;
  shownCut: number | null;
  requestedCut: number;
  total: number;
}): number | null {
  if (!f.playing || !f.raceId || f.shownCut === null) return null;
  if (f.shownCut !== f.requestedCut || !Number.isInteger(f.shownCut) || f.shownCut < 0) return null;
  if (!(f.total > 0) || f.shownCut + 1 > f.total) return null;
  return f.shownCut + 1;
}

interface Entry {
  raceId: string;
  cut: number;
  state: RaceState | null;
  positions: PositionSamplesPayload | null;
  stateFailed: boolean;
  positionsFailed: boolean;
}

export interface LapBuffer {
  /** Declare the shown cut and the cut to read ahead. Anything not for exactly `target` is dropped; a target
   * that is not `shownCut + 1` (or null) empties the buffer. */
  anchor(raceId: string, shownCut: number, target: number | null): void;
  putState(raceId: string, cut: number, state: RaceState): void;
  putPositions(raceId: string, cut: number, payload: PositionSamplesPayload): void;
  fail(raceId: string, cut: number, kind: "state" | "positions"): void;
  /** Both reads have settled (answered or failed) for exactly this race and cut. */
  ready(raceId: string, cut: number): boolean;
  /** The buffered state for exactly this race and cut, or null. */
  state(raceId: string, cut: number): RaceState | null;
  /** The samples for exactly this race and cut: the buffered ones, or those of the lap committed last. */
  positions(raceId: string, cut: number): PositionSamplesPayload | null;
  /** The shown cut has become this one: its samples stay readable for the map, its state is spent. */
  commit(raceId: string, cut: number): void;
  /** The cut read ahead now, or null. */
  ahead(): number | null;
  clear(): void;
}

export function createLapBuffer(): LapBuffer {
  let entry: Entry | null = null;
  let shown: { raceId: string; cut: number; positions: PositionSamplesPayload } | null = null;
  const mine = (raceId: string, cut: number) => (entry && entry.raceId === raceId && entry.cut === cut ? entry : null);
  return {
    anchor(raceId, shownCut, target) {
      if (target === null || target !== shownCut + 1) {
        entry = null;
        return;
      }
      if (!mine(raceId, target)) {
        entry = { raceId, cut: target, state: null, positions: null, stateFailed: false, positionsFailed: false };
      }
    },
    putState(raceId, cut, state) {
      const e = mine(raceId, cut);
      if (e && state.race_id === raceId && state.cut_lap === cut) e.state = state;
    },
    putPositions(raceId, cut, payload) {
      const e = mine(raceId, cut);
      if (e && payload.race_id === raceId && payload.cut_lap === cut) e.positions = payload;
    },
    fail(raceId, cut, kind) {
      const e = mine(raceId, cut);
      if (!e) return;
      if (kind === "state") e.stateFailed = true;
      else e.positionsFailed = true;
    },
    ready(raceId, cut) {
      const e = mine(raceId, cut);
      if (!e) return false;
      return e.stateFailed || (e.state !== null && (e.positions !== null || e.positionsFailed));
    },
    state(raceId, cut) {
      return mine(raceId, cut)?.state ?? null;
    },
    positions(raceId, cut) {
      const e = mine(raceId, cut);
      if (e?.positions) return e.positions;
      return shown && shown.raceId === raceId && shown.cut === cut ? shown.positions : null;
    },
    commit(raceId, cut) {
      const e = mine(raceId, cut);
      shown = e?.positions ? { raceId, cut, positions: e.positions } : null;
      if (e) e.state = null; // spent
    },
    ahead() {
      return entry ? entry.cut : null;
    },
    clear() {
      entry = null;
      shown = null;
    },
  };
}
