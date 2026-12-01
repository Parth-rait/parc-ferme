/**
 * Parc Fermé W2 T6: the `rules_2026_v1` profile for a World run.
 *
 * Builds the car profile and the hooks of a rules-on run from three committed sources and nothing else:
 *   config/world/rules_compiled.json (+ .sha256)                 the FIA rules in force, compiled from the bundle
 *   config/world/rules_run_inputs_<event>.json                   the owner's assumptions and the event file, compiled to JSON
 *   config/rules/2026/assumptions.yaml, events/<event>.yaml      their sources: only hashed here, the JSON must match them
 * No rule value, assumption or efficiency is written in this file. The run is not rule-correct while it uses an ASSUMED
 * value; `ruleCorrect` is false and the ids are listed.
 *
 * Layers (rules-adapter.ts): the rule layer is the DC cap of C5.2.7 and C5.2.8 (kW at the DC bus); the metering layer is the
 * C5.2.21 factor 0.97 (the shaft-side target is 0.97 x the DC cap); the physics layer (0.95 deploy and 0.92 harvest round
 * trips) is unchanged. The assumed motor/store split divides each round trip; its product is checked against the car's own
 * efficiency to 1e-12 and the run is refused if it differs.
 */
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { FUEL_LOAD } from '../../src/lib/sim/car-setup';
import { F12026CarSim, F12026_SIM_PROFILE, type CarSimProfile } from '../../src/lib/sim/f12026-car/F12026CarSim';
import { OVERTAKE_EXTRA_DEPLOY_J } from '../../src/lib/sim/overtaking-rules';
import { canonicalJson, deriveProfile } from './rules-adapter';
import { loadRulesCurves, type RulesCurves } from './rules-curves';
import { applyCompoundProfiles, parseCompoundProfiles } from './compound-profiles';
import { loadFuelRules, makeFuelHooks, type FuelHooks } from './fuel-energy';

export const PROFILE_ID = 'rules_2026_v1';
export const EVENT_ID = 'rise_motordrome_short';
/** Owner assumptions this profile consumes (the run's behaviour depends on them). Declared once; tests check each id exists in the sources. */
export const USED_ASSUMPTION_IDS = ['ASSUMED_ERS_SPLIT_DEPLOY', 'ASSUMED_ERS_SPLIT_HARVEST', 'ASSUMED_OVERTAKE_EXTRA_IS_RECHARGE', 'ASSUMED_VEHICLE_MASS', 'DEPLOY_PER_LAP_CAP', 'ASSUMED_COMPOUND_PROFILES', 'ASSUMED_RACE_START_FUEL'];
/** Event values this profile consumes. OVERTAKE_DETECTION_GAP is recorded in the event file but the World reads its own gap (not consumed here). */
export const USED_EVENT_RULE_IDS = ['EVENT_RESTRICTED_SECTORS', 'RECHARGE_LAP_LIMIT'];
/** Assumptions and event values present in the sources that this profile does not use, for the record */
export const NOT_USED_IDS = ['ASSUMED_FUEL_LHV', 'OVERTAKE_DETECTION_GAP'];
/**
 * W2 T7: the link from crank power to fuel energy flow. Its entry is in config/rules/2026/open_assumptions.json while the
 * owner has not decided it (status OPEN, no value); the fuel hooks (energy flow ceiling, burn) are installed only when it is
 * ASSUMED with a value, and then ASSUMED_FUEL_LHV is used too.
 */
export const FUEL_ETA_ID = 'ASSUMED_FUEL_ETA_THERMAL';
/** W2 T8: the per-compound tyre profiles (assumptions.yaml); applied to the derived config */
/** W2: the race start fuel (assumptions.yaml), applied by `install` through the garage fuel offset; the stock car keeps its default */
export const RACE_START_FUEL_ID = 'ASSUMED_RACE_START_FUEL';
export const COMPOUND_PROFILES_ID = 'ASSUMED_COMPOUND_PROFILES';
export const FUEL_LHV_ID = 'ASSUMED_FUEL_LHV';
export const OPEN_ASSUMPTIONS_FILE = join(resolve(__dirname, '..', '..', '..'), 'config', 'rules', '2026', 'open_assumptions.json');
/**
 * "No per-lap deploy cap" (DEPLOY_PER_LAP_CAP = none) is written into a config that needs a number: a figure far above any
 * lap's energy. Not a rule value; canonical JSON refuses Infinity.
 */
export const NO_DEPLOY_CAP_J = 1e12;

const REPO = resolve(__dirname, '..', '..', '..');
const sha = (b: Buffer | string): string => 'sha256:' + createHash('sha256').update(b).digest('hex');

interface Entry {
  status: string;
  value: Record<string, { value?: number | string; motor_efficiency?: number }> & Record<string, unknown>;
}
interface RunInputs {
  schema: string;
  event: string;
  on: string;
  sources: { assumptions_sha256: string; bundle_sha256: string; event_sha256: string };
  assumptions: Record<string, Entry>;
  event_entries: Record<string, Entry>;
}

export interface RulesProfile {
  id: string;
  profile: CarSimProfile;
  rules: RulesCurves;
  /** sha256 of the canonical JSON of the final car config (after the adapter and this profile's changes) */
  configSha256: string;
  facts: Record<string, string | number | boolean | null>;
  ruleCorrect: boolean;
  assumedRuleIds: string[];
  openRuleIds: string[];
  /** W2 T7: whether this profile installs the fuel hooks (false while eta_thermal is OPEN) */
  fuelHooksInstalled: boolean;
  /** Installs the hooks on one car sim (a fresh C5.2.12 latch per car); returns nothing */
  install(sim: F12026CarSim): void;
  /** True if the car still carries this profile's hooks and config */
  carriesProfile(sim: F12026CarSim): boolean;
}

function splitOf(entry: Entry, id: string): { motor: number; store: number; product: number } {
  const v = entry.value as { motor_efficiency?: number; store_efficiency?: number; round_trip_product?: number };
  if (typeof v.motor_efficiency !== 'number' || typeof v.store_efficiency !== 'number' || typeof v.round_trip_product !== 'number') throw new Error(`${id}: motor_efficiency, store_efficiency and round_trip_product are required`);
  return { motor: v.motor_efficiency, store: v.store_efficiency, product: v.round_trip_product };
}

export interface ProfileOptions {
  /** The file holding the OPEN assumptions (a test passes a copy with a test value); default config/rules/2026/open_assumptions.json */
  openAssumptionsPath?: string;
  /** A test's own eta_thermal (never used by a run): OPEN with no value, or ASSUMED with one; replaces both sources */
  fuelEtaOverride?: { status: 'OPEN' } | { status: 'ASSUMED'; value: number };
}

interface FuelEta {
  status: string;
  value: number | null;
}
function readFuelEta(path: string): FuelEta {
  const doc = JSON.parse(readFileSync(path, 'utf8')) as { entries?: Array<{ rule_id: string; status: string; value: unknown }> };
  const e = doc.entries?.find((x) => x.rule_id === FUEL_ETA_ID);
  if (!e) throw new Error(`${path}: no ${FUEL_ETA_ID} entry`);
  if (e.status === 'OPEN') {
    if (e.value !== null) throw new Error(`${FUEL_ETA_ID} is OPEN and must have no value`);
    return { status: 'OPEN', value: null };
  }
  if (e.status !== 'ASSUMED' || typeof e.value !== 'number') throw new Error(`${FUEL_ETA_ID}: status ASSUMED with a number, or OPEN with none`);
  return { status: 'ASSUMED', value: e.value };
}

export function loadRulesProfile(opts: ProfileOptions = {}): RulesProfile {
  const inputsPath = join(REPO, 'config', 'world', `rules_run_inputs_${EVENT_ID}.json`);
  const inputs = JSON.parse(readFileSync(inputsPath, 'utf8')) as RunInputs;
  if (inputs.schema !== 'parc.rules-run-inputs/1' || inputs.event !== EVENT_ID) throw new Error(`${inputsPath}: not the run inputs of ${EVENT_ID}`);
  const assumptionsSha = sha(readFileSync(join(REPO, 'config', 'rules', '2026', 'assumptions.yaml')));
  const eventSha = sha(readFileSync(join(REPO, 'config', 'rules', '2026', 'events', `${EVENT_ID}.yaml`)));
  if (assumptionsSha !== inputs.sources.assumptions_sha256 || eventSha !== inputs.sources.event_sha256) {
    throw new Error('rules run inputs are stale: assumptions.yaml or the event file changed since config/world/rules_run_inputs_*.json was compiled (run scripts/rules/compile_rules.py --only-run-inputs)');
  }
  for (const id of USED_ASSUMPTION_IDS) if (!(id in inputs.assumptions)) throw new Error(`used assumption ${id} is not in the run inputs`);
  for (const id of USED_EVENT_RULE_IDS) if (!(id in inputs.event_entries)) throw new Error(`used event value ${id} is not in the run inputs`);

  const sectors = (inputs.event_entries.EVENT_RESTRICTED_SECTORS.value as { sectors?: unknown }).sectors;
  if (!Array.isArray(sectors)) throw new Error('EVENT_RESTRICTED_SECTORS must be {sectors: []}');
  if (sectors.length > 0) throw new Error(`this profile supports an event with no restricted sector only; the event names ${sectors.join(', ')}`);
  const rules = loadRulesCurves({ noRestrictedSectors: true });
  const compiled = JSON.parse(readFileSync(join(REPO, 'config', 'world', 'rules_compiled.json'), 'utf8')) as { bundle_sha256: string; rules: Record<string, Entry> };
  if (sha(readFileSync(join(REPO, 'config', 'world', 'rules_compiled.json'))) !== rules.meta.compiledSha256) throw new Error('rules_compiled.json changed while loading');
  if (compiled.bundle_sha256 !== inputs.sources.bundle_sha256) throw new Error('the compiled rules and the run inputs were compiled from different bundles');
  const minSpeed = (compiled.rules.MGUK_MIN_SPEED_START?.value as { mgu_k_min_speed_standing_start?: { value?: number } } | undefined)?.mgu_k_min_speed_standing_start?.value;
  if (typeof minSpeed !== 'number' || !Number.isFinite(minSpeed)) throw new Error('MGUK_MIN_SPEED_START (C5.2.12) is not in the compiled rules');

  const derived = deriveProfile(F12026_SIM_PROFILE, rules);
  const config = derived.profile.config;
  applyCompoundProfiles(config, parseCompoundProfiles(inputs.assumptions[COMPOUND_PROFILES_ID].value));
  const ers = config.ers;
  const dep = splitOf(inputs.assumptions.ASSUMED_ERS_SPLIT_DEPLOY, 'ASSUMED_ERS_SPLIT_DEPLOY');
  const har = splitOf(inputs.assumptions.ASSUMED_ERS_SPLIT_HARVEST, 'ASSUMED_ERS_SPLIT_HARVEST');
  if (Math.abs(dep.motor * dep.store - ers.deployEfficiency) > 1e-12 || Math.abs(dep.product - ers.deployEfficiency) > 1e-12) throw new Error('the assumed deploy split does not multiply to the car deploy efficiency');
  if (Math.abs(har.motor * har.store - ers.harvestEfficiency) > 1e-12 || Math.abs(har.product - ers.harvestEfficiency) > 1e-12) throw new Error('the assumed harvest split does not multiply to the car harvest efficiency');
  const noCap = (inputs.assumptions.DEPLOY_PER_LAP_CAP.value as { per_lap_deploy_cap?: { value?: unknown } }).per_lap_deploy_cap?.value;
  if (noCap !== 'none') throw new Error('DEPLOY_PER_LAP_CAP: only "none" is supported');
  const extra = (inputs.assumptions.ASSUMED_OVERTAKE_EXTRA_IS_RECHARGE.value as { extra_recharge_per_lap_mj?: { value?: number; counted_as?: string } }).extra_recharge_per_lap_mj;
  if (extra?.counted_as !== 'recharge' || extra.value === undefined || Math.abs(extra.value * 1e6 - OVERTAKE_EXTRA_DEPLOY_J) > 1e-6) throw new Error('the assumed Overtake extra must be recharge and equal the World constant');
  const mass = (inputs.assumptions.ASSUMED_VEHICLE_MASS.value as { car_mass_kg?: number }).car_mass_kg;
  if (mass !== config.chassis.totalMassKg) throw new Error(`ASSUMED_VEHICLE_MASS ${mass} kg is not the car's ${config.chassis.totalMassKg} kg`);
  const recharge = (inputs.event_entries.RECHARGE_LAP_LIMIT.value as { recharge_per_lap_max?: { value?: number; unit?: string } }).recharge_per_lap_max;
  if (recharge?.unit !== 'MJ' || typeof recharge.value !== 'number') throw new Error('RECHARGE_LAP_LIMIT must be {recharge_per_lap_max: {value, unit: MJ}}');

  const sf = inputs.assumptions[RACE_START_FUEL_ID].value as { burn_kg_per_lap?: number; race_laps?: number; margin_kg?: number; start_fuel_kg?: number };
  if (typeof sf.burn_kg_per_lap !== 'number' || typeof sf.race_laps !== 'number' || typeof sf.margin_kg !== 'number' || typeof sf.start_fuel_kg !== 'number') throw new Error(`${RACE_START_FUEL_ID}: burn_kg_per_lap, race_laps, margin_kg and start_fuel_kg are required`);
  if (Math.abs(sf.start_fuel_kg - Math.ceil(sf.burn_kg_per_lap * sf.race_laps + sf.margin_kg - 1e-9)) > 1e-9) throw new Error(`${RACE_START_FUEL_ID}: start_fuel_kg is not the whole kg at or above burn x laps + margin`);
  const startFuelKg = sf.start_fuel_kg;
  const fuelLoad = FUEL_LOAD['f12026-car'];
  if (startFuelKg < fuelLoad.minKg || startFuelKg > fuelLoad.maxKg) throw new Error(`${RACE_START_FUEL_ID}: ${startFuelKg} kg is outside the car's ${fuelLoad.minKg} to ${fuelLoad.maxKg} kg`);

  ers.deployPerLapJ = NO_DEPLOY_CAP_J;
  ers.harvestPerLapJ = recharge.value * 1e6;
  const configSha256 = sha(canonicalJson(config));

  // W2 T7: the fuel hooks need eta_thermal; OPEN means refused, and the profile says so
  // eta_thermal: the owner's ASSUMED value in the run inputs (compiled from assumptions.yaml), else the OPEN file's entry
  const etaIn = (inputs.assumptions[FUEL_ETA_ID]?.value as { eta_thermal?: number } | undefined)?.eta_thermal;
  const eta: FuelEta = opts.fuelEtaOverride
    ? { status: opts.fuelEtaOverride.status, value: opts.fuelEtaOverride.status === 'ASSUMED' ? opts.fuelEtaOverride.value : null }
    : typeof etaIn === 'number'
      ? { status: 'ASSUMED', value: etaIn }
      : readFuelEta(opts.openAssumptionsPath ?? OPEN_ASSUMPTIONS_FILE);
  const lhv = (inputs.assumptions[FUEL_LHV_ID]?.value as { lhv_mj_per_kg?: number } | undefined)?.lhv_mj_per_kg;
  let fuel: FuelHooks | null = null;
  if (eta.value !== null) {
    if (typeof lhv !== 'number') throw new Error(`${FUEL_LHV_ID} (lhv_mj_per_kg) is not in the run inputs`);
    fuel = makeFuelHooks(loadFuelRules(), eta.value, lhv);
  }
  const fuelUsedIds = fuel ? [FUEL_ETA_ID, FUEL_LHV_ID] : [];
  const assumedRuleIds = [...USED_ASSUMPTION_IDS, ...USED_EVENT_RULE_IDS, ...fuelUsedIds].sort();
  const openRuleIds = [...rules.meta.openUsed, ...(fuel ? [] : [FUEL_ETA_ID])].sort();
  const notUsedIds = NOT_USED_IDS.filter((id) => !fuelUsedIds.includes(id));
  const bus = { motorDeploy: dep.motor, storeDeploy: dep.store, motorHarvest: har.motor, storeHarvest: har.store, controllerFactor: rules.meteringFactor };
  const profile = derived.profile;

  const install = (sim: F12026CarSim): void => {
    const v = sim.vehicle;
    let latched = false; // C5.2.12: no MGU-K deployment in a standing start until the car has reached the minimum speed
    v.ersCapDcW = (speedKmh, _progress, mode) => {
      if (!latched) {
        if (speedKmh < minSpeed) return 0;
        latched = true;
      }
      return 1000 * rules.capKw(speedKmh, { overtake: mode === 'PSH' });
    };
    v.ersBus = { ...bus };
    v.extraEnergyIsRecharge = true;
    // The garage's fuel offset from the car's default load, as the sim's own setup path takes it (no inherited file is edited)
    const chassis = (sim as unknown as { chassis: Parameters<F12026CarSim['applyChassisSetup']>[0] }).chassis;
    sim.applyChassisSetup({ ...chassis, fuelDeltaKg: startFuelKg - fuelLoad.defaultKg });
    if (fuel) {
      v.iceFuelFlowCapW = fuel.iceFuelFlowCapW;
      sim.fuelBurnKgS = fuel.fuelBurnKgS;
    }
  };
  return {
    id: PROFILE_ID,
    profile,
    rules,
    configSha256,
    facts: {
      rules_profile: PROFILE_ID,
      rules_compiled_sha256: rules.meta.compiledSha256,
      rules_run_inputs_sha256: sha(readFileSync(inputsPath)),
      rules_bundle_sha256: compiled.bundle_sha256,
      rules_assumptions_sha256: assumptionsSha,
      rules_event_id: EVENT_ID,
      rules_event_sha256: eventSha,
      rules_rules_on: rules.meta.on,
      rules_car_config_sha256: configSha256,
      rule_correct: assumedRuleIds.length === 0 && openRuleIds.length === 0 && rules.meta.ruleCorrect,
      rules_assumed_rule_ids: assumedRuleIds.join(','),
      rules_open_rule_ids: openRuleIds.join(','),
      rules_not_used_ids: notUsedIds.join(','),
      compound_profiles_applied: true,
      race_start_fuel_kg: startFuelKg,
      fuel_hooks_installed: fuel !== null,
      fuel_eta_thermal_status: eta.status,
      energy_counting_point: 'dc_bus',
      ers_motor_deploy_efficiency_fraction: dep.motor,
      ers_store_deploy_efficiency_fraction: dep.store,
      ers_motor_harvest_efficiency_fraction: har.motor,
      ers_store_harvest_efficiency_fraction: har.store,
      ers_bus_controller_factor: rules.meteringFactor,
      ers_dc_power_ceiling_kw: rules.ceilingKw,
      ers_min_speed_standing_start_kph: minSpeed,
      ers_overtake_extra_mj: OVERTAKE_EXTRA_DEPLOY_J / 1e6,
    },
    ruleCorrect: assumedRuleIds.length === 0 && openRuleIds.length === 0 && rules.meta.ruleCorrect,
    assumedRuleIds,
    openRuleIds,
    fuelHooksInstalled: fuel !== null,
    install,
    carriesProfile: (sim) => {
      const v = sim.vehicle;
      return typeof v.ersCapDcW === 'function' && v.ersBus !== undefined && v.extraEnergyIsRecharge === true && (fuel === null || (typeof v.iceFuelFlowCapW === 'function' && typeof sim.fuelBurnKgS === 'function')) && sha(canonicalJson(sim.config)) === configSha256;
    },
  };
}
