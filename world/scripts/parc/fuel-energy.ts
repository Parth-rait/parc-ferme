/**
 * Parc Fermé W2 T7: the fuel energy flow limit of the 2026 technical regulations and the burn that follows from it.
 *
 *   C5.2.3  EF <= 3000 MJ/h, and 550 MJ/h per cylinder
 *   C5.2.4  EF <= 0.27 N + 165 MJ/h below 10500 rpm (N in rpm)
 *   C5.2.5  EF <= 9.78 P + 869 MJ/h above -50 kW, 380 MJ/h at or below it (P in kW)
 *
 * Every number is read from config/world/rules_compiled.json (formulas as the strict "a*X + b" strings the compiled file
 * holds; nothing is evaluated). The World has no fuel-to-power link of its own, so two inputs are given by the caller and
 * are never defaulted here:
 *   etaThermal   crank power / fuel energy flow (dimensionless): ASSUMED or OPEN, the owner's
 *   lhvMjPerKg   the fuel's lower heating value: ASSUMED_FUEL_LHV, 39.5 MJ/kg
 * Then EF = P_crank / eta, the crank power the limit allows is the largest P with P / eta <= EF_max(rpm, P), and the burn
 * is EF / LHV. "Engine power" in C5.2.5 is taken as the ICE crank power (the MGU-K excluded): an OPEN reading, recorded by
 * the profile. The cylinder count (6 for a V6) is a GUESS of this module: 550 x 6 = 3300 MJ/h never binds below 3000.
 */
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { join, resolve } from 'node:path';

const REPO = resolve(__dirname, '..', '..', '..');
/** MJ/h per kW: 1 kW for an hour is 3.6 MJ */
const MJ_H_PER_KW = 3.6;

export class FuelRulesError extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'FuelRulesError';
  }
}

export interface FuelRules {
  /** C5.2.3, MJ/h */
  efMaxMjH: number;
  /** C5.2.3, MJ/h per cylinder */
  perCylinderMjH: number;
  /** C5.2.4: the rpm below which the limit applies and its line EF = slope N + intercept */
  lowRpm: { belowRpm: number; slope: number; intercept: number };
  /** C5.2.5: EF = slope P + intercept above `aboveKw` (kW), `floorMjH` at or below it */
  partialLoad: { aboveKw: number; slope: number; intercept: number; floorMjH: number };
  compiledSha256: string;
}

type Row = { status: string; value: Record<string, { value?: number; formula?: string }> | null };

/** "0.27*N + 165" -> {slope: 0.27, intercept: 165}; refuses anything else */
function line(formula: string | undefined, variable: string, what: string): { slope: number; intercept: number } {
  const m = /^\s*([0-9]+(?:\.[0-9]+)?)\s*\*\s*([A-Za-z])\s*\+\s*([0-9]+(?:\.[0-9]+)?)\s*$/.exec(formula ?? '');
  if (!m || m[2] !== variable) throw new FuelRulesError(`${what}: formula ${JSON.stringify(formula)} is not "a*${variable} + b"`);
  return { slope: Number(m[1]), intercept: Number(m[3]) };
}

/** Reads the fuel-flow rules from the compiled rules; refuses a rule that is OPEN or has another shape */
export function loadFuelRules(compiledPath = join(REPO, 'config', 'world', 'rules_compiled.json')): FuelRules {
  const text = readFileSync(compiledPath);
  const doc = JSON.parse(text.toString('utf8')) as { rules: Record<string, Row> };
  const get = (id: string): NonNullable<Row['value']> => {
    const row = doc.rules[id];
    if (!row || row.status === 'OPEN' || !row.value) throw new FuelRulesError(`${id} is missing or OPEN in the compiled rules`);
    return row.value;
  };
  const max = get('FUEL_FLOW_MAX');
  const efMax = max.fuel_energy_flow_max?.value;
  const perCyl = max.per_cylinder_max?.value;
  if (typeof efMax !== 'number' || typeof perCyl !== 'number') throw new FuelRulesError('FUEL_FLOW_MAX must give fuel_energy_flow_max and per_cylinder_max');
  const lowKey = Object.keys(get('FUEL_FLOW_LOW_RPM')).find((k) => /^ef_below_[0-9]+rpm$/.test(k));
  if (!lowKey) throw new FuelRulesError('FUEL_FLOW_LOW_RPM must be ef_below_<N>rpm');
  const low = line(get('FUEL_FLOW_LOW_RPM')[lowKey].formula, 'N', 'FUEL_FLOW_LOW_RPM');
  const part = get('FUEL_FLOW_PARTIAL_LOAD');
  const aboveKey = Object.keys(part).find((k) => /^ef_above_minus[0-9]+kW$/.test(k));
  const floorKey = Object.keys(part).find((k) => /^ef_at_or_below_minus[0-9]+kW$/.test(k));
  const floor = floorKey ? part[floorKey].value : undefined;
  if (!aboveKey || !floorKey || typeof floor !== 'number') throw new FuelRulesError('FUEL_FLOW_PARTIAL_LOAD must give the above and at-or-below minus kW entries');
  const kw = Number(/minus([0-9]+)kW$/.exec(aboveKey)![1]);
  if (Number(/minus([0-9]+)kW$/.exec(floorKey)![1]) !== kw) throw new FuelRulesError('FUEL_FLOW_PARTIAL_LOAD: the two entries name different powers');
  const above = line(part[aboveKey].formula, 'P', 'FUEL_FLOW_PARTIAL_LOAD');
  return {
    efMaxMjH: efMax,
    perCylinderMjH: perCyl,
    lowRpm: { belowRpm: Number(/^ef_below_([0-9]+)rpm$/.exec(lowKey)![1]), ...low },
    partialLoad: { aboveKw: -kw, ...above, floorMjH: floor },
    compiledSha256: 'sha256:' + createHash('sha256').update(text).digest('hex'),
  };
}

/** The limit on the fuel energy flow (MJ/h) at an engine speed (rpm) and an engine power (kW) */
export function efMaxMjH(rules: FuelRules, rpm: number, powerKw: number, cylinders = 6): number {
  let limit = Math.min(rules.efMaxMjH, rules.perCylinderMjH * cylinders);
  if (rpm < rules.lowRpm.belowRpm) limit = Math.min(limit, rules.lowRpm.slope * rpm + rules.lowRpm.intercept);
  const p = rules.partialLoad;
  return Math.min(limit, powerKw > p.aboveKw ? p.slope * powerKw + p.intercept : p.floorMjH);
}

export interface FuelHooks {
  /** `VehiclePhysics.iceFuelFlowCapW`: the largest ICE crank power (W) at an rpm whose energy flow stays within the limit */
  iceFuelFlowCapW: (rpm: number, iceCrankW: number) => number;
  /** `F12026CarSim.fuelBurnKgS`: kg/s burnt at that crank power; EF / LHV */
  fuelBurnKgS: (rpm: number, iceCrankW: number, throttle: number) => number;
  /** Fuel energy flow (MJ/h) of a crank power (W) */
  efMjH: (iceCrankW: number) => number;
}

export function makeFuelHooks(rules: FuelRules, etaThermal: number, lhvMjPerKg: number, cylinders = 6): FuelHooks {
  if (!(Number.isFinite(etaThermal) && etaThermal > 0 && etaThermal <= 1)) throw new FuelRulesError(`eta_thermal must be in (0, 1], not ${etaThermal}`);
  if (!(Number.isFinite(lhvMjPerKg) && lhvMjPerKg > 0)) throw new FuelRulesError(`the fuel LHV must be positive, not ${lhvMjPerKg}`);
  const efMjH = (w: number): number => (Math.max(0, w) / 1000 / etaThermal) * MJ_H_PER_KW;
  const part = rules.partialLoad;
  const iceFuelFlowCapW = (rpm: number): number => {
    // 3.6 P / eta <= each limit, solved for P (kW) and the smallest taken
    let pKw = (etaThermal * Math.min(rules.efMaxMjH, rules.perCylinderMjH * cylinders)) / MJ_H_PER_KW;
    if (rpm < rules.lowRpm.belowRpm) pKw = Math.min(pKw, (etaThermal * (rules.lowRpm.slope * rpm + rules.lowRpm.intercept)) / MJ_H_PER_KW);
    // the partial-load line, above -50 kW: P (3.6/eta - slope) <= intercept; no bound when the flow grows slower than the line
    const k = MJ_H_PER_KW / etaThermal - part.slope;
    if (k > 0) pKw = Math.min(pKw, part.intercept / k);
    return Math.max(0, pKw) * 1000;
  };
  return {
    iceFuelFlowCapW: (rpm) => iceFuelFlowCapW(rpm),
    fuelBurnKgS: (_rpm, iceCrankW) => efMjH(iceCrankW) / 3600 / lhvMjPerKg,
    efMjH,
  };
}
