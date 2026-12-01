/**
 * Parc Fermé W2 T8: per-compound tyre profiles for the soft, medium and hard slots of a derived car config.
 *
 * Every value is the owner's ASSUMED_COMPOUND_PROFILES (config/rules/2026/assumptions.yaml, through the run inputs) and is never
 * calibrated to real data. For each slot it writes into the compound's own data (never the stock config):
 *   core_heating_multiplier       times `thermalData.hysteresis` (the carcass's rolling-loss heating; a harder compound needs more)
 *   wear_curve_km_to_grip_pct     `wear.curve`, which turns on the compound branch of the wear model (VehiclePhysics: grip against
 *                                 the km the tread has slid)
 * The windows, thermal curves, grip levels and the rain compounds are not touched.
 */
import type { CarSimProfile } from '../../src/lib/sim/f12026-car/F12026CarSim';

export type CompoundSlotName = 'soft' | 'medium' | 'hard';
export interface CompoundProfile {
  core_heating_multiplier: number;
  wear_curve_km_to_grip_pct: Array<[number, number]>;
}
export type CompoundProfiles = Record<CompoundSlotName, CompoundProfile>;
export const COMPOUND_SLOTS: readonly CompoundSlotName[] = ['soft', 'medium', 'hard'];

/** Parses the value of ASSUMED_COMPOUND_PROFILES; refuses a wear curve that is not 0 km / 100 % first, rising in km and never rising in grip */
export function parseCompoundProfiles(value: unknown): CompoundProfiles {
  const v = value as Record<string, Partial<CompoundProfile> | undefined>;
  const out = {} as CompoundProfiles;
  for (const s of COMPOUND_SLOTS) {
    const p = v?.[s];
    const m = p?.core_heating_multiplier;
    const c = p?.wear_curve_km_to_grip_pct;
    if (typeof m !== 'number' || !Number.isFinite(m) || m <= 0) throw new Error(`ASSUMED_COMPOUND_PROFILES.${s}: core_heating_multiplier must be a positive number`);
    if (!Array.isArray(c) || c.length < 3 || c.some((q) => !Array.isArray(q) || q.length !== 2 || !q.every(Number.isFinite))) throw new Error(`ASSUMED_COMPOUND_PROFILES.${s}: wear_curve_km_to_grip_pct must be a list of [km, %]`);
    if (c[0][0] !== 0 || c[0][1] !== 100) throw new Error(`ASSUMED_COMPOUND_PROFILES.${s}: the wear curve must start at 0 km and 100 %`);
    for (let i = 1; i < c.length; i++) if (!(c[i][0] > c[i - 1][0]) || c[i][1] > c[i - 1][1]) throw new Error(`ASSUMED_COMPOUND_PROFILES.${s}: km must rise and grip must not rise`);
    if (!(c[c.length - 1][1] > 0)) throw new Error(`ASSUMED_COMPOUND_PROFILES.${s}: the curve must end above 0 % grip`);
    out[s] = { core_heating_multiplier: m, wear_curve_km_to_grip_pct: c.map((q) => [q[0], q[1]] as [number, number]) };
  }
  return out;
}

/** Writes the profiles into a CLONED config (as deriveProfile gives it); returns the same config */
export function applyCompoundProfiles(config: CarSimProfile['config'], profiles: CompoundProfiles): CarSimProfile['config'] {
  const seen = new Set<unknown>();
  for (const s of COMPOUND_SLOTS) {
    const data = config.tyreCompounds[config.compoundSlots[s]];
    if (!data) throw new Error(`the car has no ${s} compound`);
    // a thermal block shared with another compound would be scaled twice
    if (seen.has(data.thermalData)) throw new Error(`${s}: its thermal data is shared with another compound`);
    seen.add(data.thermalData);
    data.thermalData.hysteresis *= profiles[s].core_heating_multiplier;
    data.wear = { curve: profiles[s].wear_curve_km_to_grip_pct.map((q) => [q[0], q[1]] as [number, number]) };
  }
  return config;
}
