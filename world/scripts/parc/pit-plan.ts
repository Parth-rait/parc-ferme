/**
 * Parc Fermé W3 stream 2 (S2-4): the pit plan, its validation and the legality check after the race.
 *
 * File format (JSON, `--pit-plan <file>`):
 *   { "schema": "parc.pit-plan/1",
 *     "default": { "start": "M1", "stops": [ { "lap": 20, "set": "H1" } ] },     // for every car without its own entry
 *     "cars": { "VER": { "start": "S1", "stops": [ { "lap": 12, "set": "M1" }, { "lap": 30, "set": "H1" } ] } } }
 * Set ids are H1..H2, M1..M3, S1..S8 (tyre-sets.ts). A set is used at most once; a stop is on a lap from 2 to raceLaps - 1
 * (a lap-1 stop has no no-stop lap to measure the loss against; a stop on the last lap would be the finish).
 * An illegal plan is REFUSED with the code and the reason; nothing is repaired. The legality of what actually happened is
 * computed after the race (checkUsage on the sets used) and also never repaired.
 */
import { checkUsage, type Finding, type TyreRules } from './tyre-sets';
import type { CarPlan } from './pit-stop';

export class PitPlanRefusal extends Error {
  constructor(readonly code: string, readonly car: string | null, detail: string) {
    super(`pit plan refused (${code}${car ? `, ${car}` : ''}): ${detail}`);
  }
}

interface RawStop { lap: unknown; set: unknown }
interface RawCar { start?: unknown; stops?: unknown }
export interface RawPlan { schema?: unknown; default?: RawCar; cars?: Record<string, RawCar> }

function oneCar(raw: RawCar, car: string, rules: TyreRules, raceLaps: number): CarPlan {
  const bad = (code: string, detail: string): never => {
    throw new PitPlanRefusal(code, car, detail);
  };
  if (typeof raw?.start !== 'string') bad('no_start_set', 'start must be a set id');
  if (!Array.isArray(raw.stops)) bad('bad_plan', 'stops must be a list');
  const stops = (raw.stops as RawStop[]).map((s) => {
    if (!Number.isInteger(s?.lap) || typeof s?.set !== 'string') bad('bad_plan', 'a stop needs an integer lap and a set id');
    return { lap: s.lap as number, setId: s.set as string };
  });
  let prev = 0;
  for (const s of stops) {
    if (s.lap < 2 || s.lap > raceLaps - 1) bad('stop_lap_out_of_range', `lap ${s.lap} is outside 2..${raceLaps - 1}`);
    if (s.lap <= prev) bad('stop_laps_not_increasing', `lap ${s.lap} follows lap ${prev}`);
    prev = s.lap;
  }
  const ids = [raw.start as string, ...stops.map((s) => s.setId)];
  const violations = checkUsage(rules, ids, true).filter((f) => f[1] === 'violation');
  if (violations.length) bad(violations[0][0], `sets ${ids.join(', ')}: ${violations.map((v) => v[0]).join(', ')}`);
  return { startSet: raw.start as string, stops };
}

/** Validates a plan for the given car codes; returns one CarPlan per code or throws PitPlanRefusal. */
export function validatePlan(raw: RawPlan, codes: readonly string[], rules: TyreRules, raceLaps: number): Map<string, CarPlan> {
  if (!raw || raw.schema !== 'parc.pit-plan/1') throw new PitPlanRefusal('bad_plan', null, 'schema must be parc.pit-plan/1');
  for (const k of Object.keys(raw.cars ?? {})) if (!codes.includes(k)) throw new PitPlanRefusal('unknown_car', k, 'not in the field');
  const out = new Map<string, CarPlan>();
  for (const code of codes) {
    const r = raw.cars?.[code] ?? raw.default;
    if (!r) throw new PitPlanRefusal('no_plan_for_car', code, 'no entry and no default');
    out.set(code, oneCar(r, code, rules, raceLaps));
  }
  return out;
}

/** After the race, from the sets each car actually used. Never repaired. DNF cars are exempt from the two-spec rule. */
export function legalityAfterRace(history: ReadonlyMap<string, readonly string[]>, finished: ReadonlyMap<string, boolean>, rules: TyreRules): Record<string, Finding[]> {
  const out: Record<string, Finding[]> = {};
  for (const [code, used] of [...history].sort((a, b) => (a[0] < b[0] ? -1 : 1))) out[code] = checkUsage(rules, [...used], finished.get(code) ?? false);
  return out;
}
