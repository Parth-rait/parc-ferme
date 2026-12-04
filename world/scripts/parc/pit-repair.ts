/**
 * Parc Fermé: the optional unscheduled damage stop (`--pit-repair on`; off by default, and with it off nothing here runs).
 * A car with heavy non-terminal damage that runs clearly slower than the field for `slow_laps` clean green laps takes one extra
 * abstract stop on the next lap (pit-stop.ts), where `applyRepair` below mends the wings and bodywork (front, rear, left, right) through the public CarDamage
 * members, with a longer ASSUMED stationary time. Suspension is not repairable and stays; a puncture forces a tyre change; the tyre policy
 * (`--repair-tyres`) decides whether a fresh set goes on otherwise.
 * All tuning is ASSUMED: config/world/pit_repair_defaults.json.
 */
import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

export const PIT_REPAIR_JSON = resolve(dirname(fileURLToPath(import.meta.url)), '../../../config/world/pit_repair_defaults.json');

export interface PitRepairTuning {
  repairStationaryS: number;
  damageThreshold: number;
  slowFraction: number;
  slowLaps: number;
  refFirstLap: number;
  refLastLap: number;
  refMinLaps: number;
  maxRepairsPerCar: number;
  /** repair_only: the repair keeps the current tyres (a puncture still forces a change); repair_plus_tyres: a fresh legal set as well */
  repairTyres: RepairTyres;
  reportContactWindowS: number;
  reportUnsafeGapS: number;
  reportUnsafeGapM: number;
  reportNearContactLongM: number;
  reportNearContactLatM: number;
  reportPassWindowLaps: number;
}
export type RepairTyres = 'repair_only' | 'repair_plus_tyres';
export const REPAIR_TYRES: readonly RepairTyres[] = ['repair_only', 'repair_plus_tyres'];

const KEYS: Array<[Exclude<keyof PitRepairTuning, 'repairTyres'>, string]> = [
  ['repairStationaryS', 'repair_stationary_s'],
  ['damageThreshold', 'damage_threshold'],
  ['slowFraction', 'slow_fraction'],
  ['slowLaps', 'slow_laps'],
  ['refFirstLap', 'ref_first_lap'],
  ['refLastLap', 'ref_last_lap'],
  ['refMinLaps', 'ref_min_laps'],
  ['maxRepairsPerCar', 'max_repairs_per_car'],
  ['reportContactWindowS', 'report_contact_window_s'],
  ['reportUnsafeGapS', 'report_unsafe_gap_s'],
  ['reportUnsafeGapM', 'report_unsafe_gap_m'],
  ['reportNearContactLongM', 'report_near_contact_long_m'],
  ['reportNearContactLatM', 'report_near_contact_lat_m'],
  ['reportPassWindowLaps', 'report_pass_window_laps'],
];

export function loadPitRepairTuning(path = PIT_REPAIR_JSON, repairTyres?: RepairTyres): PitRepairTuning {
  const doc = JSON.parse(readFileSync(path, 'utf8')) as { schema?: string; defaults?: Record<string, number | string>; entries?: Record<string, { status?: string }> };
  if (doc.schema !== 'parc.pit-repair-defaults/1' || !doc.defaults || !doc.entries) throw new Error(`${path}: not a pit-repair defaults file`);
  const out = {} as PitRepairTuning;
  for (const [k, name] of KEYS) {
    const v = doc.defaults[name];
    if (typeof v !== 'number' || !Number.isFinite(v) || v <= 0) throw new Error(`${path}: ${name} must be a positive number`);
    if (doc.entries[name]?.status !== 'ASSUMED') throw new Error(`${path}: ${name} must be labelled ASSUMED with a source`);
    out[k] = v;
  }
  const policy = doc.defaults.repair_tyres;
  if (!REPAIR_TYRES.includes(policy as RepairTyres)) throw new Error(`${path}: repair_tyres must be one of ${REPAIR_TYRES.join(', ')}`);
  if (doc.entries.repair_tyres?.status !== 'ASSUMED') throw new Error(`${path}: repair_tyres must be labelled ASSUMED with a source`);
  out.repairTyres = repairTyres ?? (policy as RepairTyres);
  return out;
}

export interface LapRecord { lap: number; timeS: number; clean: boolean }

const median = (a: number[]): number => {
  const s = [...a].sort((x, y) => x - y);
  return s.length % 2 ? s[(s.length - 1) / 2] : (s[s.length / 2 - 1] + s[s.length / 2]) / 2;
};

/** The field's reference lap (s): the median of every car's clean laps in the reference window; null until `refMinLaps` of them exist */
export function fieldReferenceLapS(t: PitRepairTuning, all: Iterable<readonly LapRecord[]>): number | null {
  const xs: number[] = [];
  for (const laps of all) for (const l of laps) if (l.clean && l.lap >= t.refFirstLap && l.lap <= t.refLastLap) xs.push(l.timeS);
  return xs.length >= t.refMinLaps ? median(xs) : null;
}

/** Does the car's damage and its last `slowLaps` laps (all clean) call for a repair stop? */
export function needsRepair(t: PitRepairTuning, damageOverall: number, terminal: boolean, laps: readonly LapRecord[], refS: number | null): boolean {
  if (refS === null || terminal || damageOverall < t.damageThreshold || laps.length < t.slowLaps) return false;
  return laps.slice(-t.slowLaps).every((l) => l.clean && l.timeS > refS * (1 + t.slowFraction));
}

// ---------------------------------------------------------------------------------------------------------------------
// Selective repair (owner-approved 2026-12-02): through the World's public CarDamage members only (world/src is not edited)
// ---------------------------------------------------------------------------------------------------------------------

/** What this module reads and writes of the World's `CarDamage` (all public members of car-damage.ts) */
export interface RepairableDamage {
  front: number;
  rear: number;
  left: number;
  right: number;
  /** FR, FL, RR, RL */
  readonly suspension: readonly number[];
  readonly punctured: boolean[];
  readonly terminal: boolean;
  readonly overall: number;
  readonly pristine: boolean;
  registerImpact(hit: { localX: number; localZ: number; speedMs: number; source: 'car' | 'wall' }): unknown;
  effects(): unknown;
}
export const WHEELS = ['FR', 'FL', 'RR', 'RL'] as const;
export interface DamageParts { front: number; rear: number; left: number; right: number; suspension: number[]; punctured: string[]; overall: number }
export const damageParts = (d: RepairableDamage): DamageParts => ({
  front: d.front, rear: d.rear, left: d.left, right: d.right, suspension: [...d.suspension],
  punctured: WHEELS.filter((_, i) => d.punctured[i]), overall: d.overall,
});
/** Is there anything a repair stop can repair: a wing or bodywork part, or a puncture (which needs a tyre change) */
export const hasRepairable = (d: RepairableDamage): boolean => d.front > 0 || d.rear > 0 || d.left > 0 || d.right > 0 || d.punctured.some(Boolean);
export const hasPuncture = (d: RepairableDamage): boolean => d.punctured.some(Boolean);

/**
 * Repairs the wings and bodywork (front, rear, left, right) and, only when `tyresChanged`, the punctures. Suspension is left as it is.
 * CarDamage's cache flag is private and `reset()` clears everything, so the cache is invalidated through the public `registerImpact`:
 * a 2.001 m/s contact at the car's centre (just over the 2 m/s threshold, no corner, no dice, no terminal) adds a negligible amount to
 * `front` and marks the effects dirty; the parts are then set, and `effects()` recomputes on its next read.
 * Returns what was restored and what was left; `sim.setDamageEffects` gets null when nothing is left, the new effects otherwise.
 */
export function applyRepair(d: RepairableDamage, sim: { setDamageEffects?(e: unknown): void } | undefined, tyresChanged: boolean): { before: DamageParts; after: DamageParts; restored: { front: number; rear: number; left: number; right: number; punctures: string[] }; unrepairable: string[] } {
  const before = damageParts(d);
  d.registerImpact({ localX: 0, localZ: 0, speedMs: 2.001, source: 'car' });
  d.front = d.rear = d.left = d.right = 0;
  if (tyresChanged) d.punctured.fill(false);
  const after = damageParts(d);
  sim?.setDamageEffects?.(d.pristine ? null : d.effects());
  return {
    before, after,
    restored: { front: before.front, rear: before.rear, left: before.left, right: before.right, punctures: tyresChanged ? before.punctured : [] },
    unrepairable: after.suspension.some((x) => x > 0) ? ['suspension'] : [],
  };
}
