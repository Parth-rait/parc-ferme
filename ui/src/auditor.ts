// What the Ask panel may suggest at a cut. Pure functions of the race state: starter questions about the rules,
// one about the race and one what-if for laps after the cut. Nothing is computed about the race here: the stop
// laps used by Judge are read from the API's stints.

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
  kind: "rules" | "whatif" | "general";
  text: string;
}

export interface Suggestions {
  questions: Suggestion[];
}

/** Starter questions about the regulations. Static text: no number is written here, the answer comes from the rules. */
export const RULES_QUESTIONS: readonly string[] = [
  "How many tyre compounds must a driver use in a dry race?",
  "Can a driver pit under the safety car?",
  "What is the penalty for speeding in the pit lane?",
];

/** The question every state can answer: about the pinned car's gap to the leader, or the leader when none is pinned. */
function generalQuestion(driver: string | null): Suggestion {
  return {
    kind: "general",
    text: driver ? `How far is ${driver} behind the leader?` : "Who is leading?",
  };
}

/** Starter questions for an empty chat: the rules first, then at most one question about the race data and at most
 * one what-if (only for a pinned car and a lap after the cut). Judging a pit call is the Judge button, not a chip. */
export function auditorSuggestions(state: RaceState, driver: string | null): Suggestions {
  const questions: Suggestion[] = RULES_QUESTIONS.map((text) => ({ kind: "rules", text }));
  questions.push(generalQuestion(driver));
  if (driver && state.cut_lap >= 1) {
    const b = whatIfBounds(state.cut_lap, numValue(state.race_laps) ?? 0);
    if (b.ok) questions.push({ kind: "whatif", text: `What if ${driver} pits on lap ${Math.min(state.cut_lap + 3, b.maxPit)}?` });
  }
  return { questions };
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
