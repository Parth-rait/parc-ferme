// What the auditor may suggest at a cut. Pure functions of the race state: a question about a pit call is
// offered only for a stop the selected driver has made by the cut, and a what-if question only for laps
// after the cut. Nothing is computed about the race here: the stop laps are read from the API's stints.

import { figValue, numValue } from "./charts";
import { whatIfBounds } from "./whatif";
import type { RaceState } from "./types";

export interface PitCall {
  /** The in-lap of the stop (the lap the decision is judged at): the lap before the next stint's first lap. */
  lap: number;
  /** The tyre fitted, as the API names it, or null. */
  compound: string | null;
}

/** The stops a driver has made by the cut, from the API's stints, earliest first. A stop is counted only once
 * its out-lap has ended (the next stint exists at the cut), which is also when the auditor can read it. */
export function pitCalls(state: RaceState, driver: string | null): PitCall[] {
  if (!driver || state.cut_lap < 1) return [];
  const stints = state.stints.find((d) => d.driver === driver)?.stints ?? [];
  const calls: PitCall[] = [];
  stints.forEach((s, i) => {
    if (i === 0) return;
    const first = numValue(s.first_lap);
    if (first === null || first - 1 < 1 || first > state.cut_lap) return;
    const raw = figValue(s.compound);
    calls.push({ lap: first - 1, compound: raw === null ? null : String(raw) });
  });
  return calls.sort((a, b) => a.lap - b.lap);
}

export interface Suggestion {
  kind: "audit" | "whatif" | "general";
  text: string;
  /** For "audit": the decision lap that Judge should use. */
  decisionLap?: number;
}

export interface Suggestions {
  questions: Suggestion[];
  /** One plain line about why there is no pit-call question, or null. */
  note: string | null;
}

/** The question every state can answer: about the pinned car's gap to the leader, or the leader when none is pinned. */
function generalQuestion(driver: string | null): Suggestion {
  return {
    kind: "general",
    text: driver ? `How far is ${driver} behind the leader?` : "Who is leading?",
  };
}

/** How many of the latest stops are offered as audit questions. */
const MAX_AUDIT = 2;

export function auditorSuggestions(state: RaceState, driver: string | null): Suggestions {
  const GENERAL = generalQuestion(driver);
  if (!driver) return { questions: [GENERAL], note: "Pin a car in the timing tower to get questions about its decisions." };
  const total = numValue(state.race_laps) ?? 0;
  const cut = state.cut_lap;
  if (cut < 1) return { questions: [GENERAL], note: "The race has not started: there is no decision to judge yet." };
  const calls = pitCalls(state, driver);
  // A stop on lap 1 has nothing known before it, so it cannot be judged.
  const judgeable = calls.filter((c) => c.lap >= 2);
  const questions: Suggestion[] = judgeable
    .slice(-MAX_AUDIT)
    .map((c) => ({ kind: "audit", text: `Was ${driver}'s pit call at lap ${c.lap} a good one?`, decisionLap: c.lap }));
  let note: string | null = null;
  if (calls.length === 0) note = `${driver} has not stopped yet, so there is no pit call to judge. Ask what a stop would do instead.`;
  else if (judgeable.length === 0) note = `${driver}'s lap-1 stop can't be judged: nothing about the race was known before it.`;
  const b = whatIfBounds(cut, total);
  if (b.ok) {
    const laps = [...new Set([Math.min(cut + 3, b.maxPit), Math.min(cut + 8, b.maxPit)])].filter((l) => l >= b.minPit);
    for (const lap of laps) questions.push({ kind: "whatif", text: `What if ${driver} pits on lap ${lap}?` });
  }
  questions.push(GENERAL);
  return { questions, note };
}

/** The lap the pit-call judgement starts at: the driver's latest stop if there is one, else two laps back. */
export function defaultDecisionLap(state: RaceState, driver: string | null): number {
  const calls = pitCalls(state, driver);
  if (calls.length > 0) return calls[calls.length - 1].lap;
  return Math.max(1, state.cut_lap - 2);
}

/** The decision-lap hint sent with an Ask request: the driver's latest stop at or before the cut that is judgeable
 * (lap 2 or later), or null when no driver is pinned or there is no such stop. Stops come from `pitCalls`. */
export function latestDecisionStop(state: RaceState, driver: string | null): number | null {
  const judgeable = pitCalls(state, driver).filter((c) => c.lap >= 2);
  return judgeable.length > 0 ? judgeable[judgeable.length - 1].lap : null;
}

/** What a judgement at this lap is about: the driver's stop if they stopped on that lap, else their staying out. */
export function decisionNoun(state: RaceState, driver: string | null, lap: number): "pit call" | "staying out" {
  return pitCalls(state, driver).some((c) => c.lap === lap) ? "pit call" : "staying out";
}
