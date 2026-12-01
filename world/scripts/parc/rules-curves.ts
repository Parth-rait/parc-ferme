/**
 * Parc Fermé W2 T4: the ERS-K caps of the 2026 technical regulations as pure functions of road speed.
 *
 *   C5.2.7   absolute DC power ceiling of the ERS-K
 *   C5.2.8   caps on the DC power that propels the car: (i) normal, (ii) Overtake, (iii) restricted race sectors
 *   C5.2.21  the fixed 0.97 metering correction (kept as its own number; it is not a physical efficiency)
 *   C5.2.11  MGU-K torque limit
 *
 * Speeds are km/h and powers are kW (DC), as the articles write them. Every number is read from
 * config/world/rules_compiled.json, whose sha256 is checked against config/world/rules_compiled.sha256 at load.
 * A rule that is OPEN in the bundle is refused (OpenRulesError) unless `allowOpen` is set; then its FIA text candidate
 * is read from config/world/rules_open_candidates.json and the result says `ruleCorrect: false`.
 * Nothing here reads a clock or the environment.
 */
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { join, resolve } from 'node:path';

export class OpenRulesError extends Error {
  constructor(public readonly ruleIds: string[], message: string) {
    super(message);
    this.name = 'OpenRulesError';
  }
}
export class CompiledHashError extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'CompiledHashError';
  }
}

interface RuleRow {
  status: string;
  value: unknown;
}
interface CompiledDoc {
  bundle_sha256: string;
  on: string;
  event: string | null;
  open_rule_ids: string[];
  rules: Record<string, RuleRow>;
}
interface CandidatesDoc {
  bundle_sha256: string;
  candidates: Record<string, unknown>;
}
interface Piece {
  until_kph: number;
  intercept_kw: number;
  slope_kw_per_kph: number;
}
interface CurveSpec {
  pieces: Piece[];
  zero_from_kph: number;
}
type Named = Record<string, { value?: number; formula?: string }>;

export interface RulesMeta {
  compiledSha256: string;
  on: string;
  event: string | null;
  /** every rule OPEN in the compiled file */
  openRuleIds: string[];
  /** OPEN rules this load actually used (through candidates); empty for a strict load */
  openUsed: string[];
  assumedUsed: string[];
  ruleCorrect: boolean;
}
export interface CapOptions {
  overtake?: boolean;
  restricted?: boolean;
}
export interface RulesCurves {
  meta: RulesMeta;
  /** C5.2.7, kW DC */
  ceilingKw: number;
  /** C5.2.21 fixed correction (electrical to mechanical), dimensionless */
  meteringFactor: number;
  /** C5.2.11, Nm at the crankshaft */
  mgukTorqueMaxNm: number;
  /** C5.2.8(i) under the ceiling */
  normalCapKw(speedKph: number): number;
  /** C5.2.8(ii) under the ceiling */
  overtakeCapKw(speedKph: number): number;
  /** C5.2.8(iii): the restricted-sector curve under the ceiling (250 kW below the threshold, the normal curve above) */
  restrictedSectorCapKw(speedKph: number): number;
  /** The cap the Lab's ers_k_cap_kw gives: base curve, lowered by the restricted-sector curve if asked, under the ceiling */
  capKw(speedKph: number, o: CapOptions): number;
}
export interface LoadOptions {
  compiledPath?: string;
  hashPath?: string;
  candidatesPath?: string;
  allowOpen?: boolean;
  /**
   * The event has no restricted sector (an event decision, EVENT_RESTRICTED_SECTORS = none): C5.2.8(iii) is never asked
   * for, so ERSK_CAP_RESTRICTED_SECTORS is not needed and `restrictedSectorCapKw` is the normal cap.
   */
  noRestrictedSectors?: boolean;
}

const REPO = resolve(__dirname, '..', '..', '..');
const sha = (b: Buffer | string): string => 'sha256:' + createHash('sha256').update(b).digest('hex');

/** The two shapes a rule value takes: a map by name, or a list of {name, ...} (the OPEN candidates) */
function named(value: unknown): Named {
  if (Array.isArray(value)) {
    const out: Named = {};
    for (const item of value as Array<Record<string, unknown> & { name: string }>) {
      const { name, ...rest } = item;
      out[name] = rest as Named[string];
    }
    return out;
  }
  return value as Named;
}
function pickPrefix(v: Named, prefix: string): [string, Named[string]] {
  const k = Object.keys(v).find((x) => x.startsWith(prefix));
  if (!k) throw new Error(`no value named ${prefix}* in ${Object.keys(v).join(', ')}`);
  return [k, v[k]];
}
const num = (x: number | undefined, what: string): number => {
  if (typeof x !== 'number' || !Number.isFinite(x)) throw new Error(`rules: ${what} is not a number`);
  return x;
};

export function loadRulesCurves(opts: LoadOptions = {}): RulesCurves {
  const compiledPath = opts.compiledPath ?? join(REPO, 'config', 'world', 'rules_compiled.json');
  const hashPath = opts.hashPath ?? join(REPO, 'config', 'world', 'rules_compiled.sha256');
  const bytes = readFileSync(compiledPath);
  const expected = readFileSync(hashPath, 'utf8').trim().split(/\s+/)[0];
  const actual = sha(bytes);
  if (expected !== actual) throw new CompiledHashError(`${compiledPath}: sha256 is ${actual}, the hash file says ${expected}`);
  const doc = JSON.parse(bytes.toString('utf8')) as CompiledDoc;

  const needed = [
    'ERSK_DC_POWER_MAX',
    'ERSK_CAP_NORMAL',
    'ERSK_CAP_OVERTAKE',
    ...(opts.noRestrictedSectors ? [] : (['ERSK_CAP_RESTRICTED_SECTORS'] as const)),
    'ELECTRICAL_TO_MECHANICAL_EFFICIENCY',
    'MGUK_TORQUE_MAX',
  ] as const;
  let candidates: CandidatesDoc | null = null;
  const openUsed: string[] = [];
  const assumedUsed: string[] = [];
  const missing: string[] = [];
  const values: Record<string, unknown> = {};
  for (const id of needed) {
    const row = doc.rules[id];
    if (!row) {
      missing.push(id);
      continue;
    }
    if (row.status === 'ASSUMED') assumedUsed.push(id);
    if (row.status === 'OPEN' || row.value === null) {
      if (!opts.allowOpen) {
        missing.push(id);
        continue;
      }
      if (candidates === null) {
        const cpath = opts.candidatesPath ?? join(REPO, 'config', 'world', 'rules_open_candidates.json');
        candidates = JSON.parse(readFileSync(cpath, 'utf8')) as CandidatesDoc;
        if (candidates.bundle_sha256 !== doc.bundle_sha256) throw new CompiledHashError('the OPEN-candidates file is from a different bundle than the compiled rules');
      }
      if (!(id in candidates.candidates)) {
        missing.push(id);
        continue;
      }
      values[id] = candidates.candidates[id];
      openUsed.push(id);
    } else {
      values[id] = row.value;
    }
  }
  if (missing.length) throw new OpenRulesError(missing, `rules needed but OPEN or missing: ${missing.join(', ')}`);

  const ceilingKw = num(named(values.ERSK_DC_POWER_MAX).ers_k_dc_power_max?.value, 'ers_k_dc_power_max');
  const normal = values.ERSK_CAP_NORMAL as CurveSpec;
  const over = values.ERSK_CAP_OVERTAKE as CurveSpec;
  let restrictedCapKw = 0;
  let restrictedBelowKph = 0; // with no restricted sector the threshold is 0: the restricted curve is the normal one at every speed
  if (!opts.noRestrictedSectors) {
    const [rKey, rSpec] = pickPrefix(named(values.ERSK_CAP_RESTRICTED_SECTORS), 'cap_below_');
    restrictedCapKw = num(rSpec.value, rKey);
    restrictedBelowKph = num(Number(rKey.slice('cap_below_'.length)), 'restricted threshold');
  }
  const meteringFactor = num(named(values.ELECTRICAL_TO_MECHANICAL_EFFICIENCY).fixed_efficiency_correction?.value, 'fixed_efficiency_correction');
  const mgukTorqueMaxNm = num(named(values.MGUK_TORQUE_MAX).mgu_k_mechanical_torque_max?.value, 'mgu_k_mechanical_torque_max');

  const check = (v: number): number => {
    if (!Number.isFinite(v) || v < 0) throw new RangeError('speed_kph must be finite and non-negative');
    return v;
  };
  const curve = (spec: CurveSpec, v: number): number => {
    if (v >= spec.zero_from_kph) return 0;
    for (const p of spec.pieces) if (v < p.until_kph) return Math.max(0, p.intercept_kw + p.slope_kw_per_kph * v);
    return 0;
  };
  const restrictedCurve = (v: number): number => (v < restrictedBelowKph ? restrictedCapKw : curve(normal, v));
  const under = (x: number): number => Math.max(0, Math.min(ceilingKw, x));

  return {
    meta: {
      compiledSha256: actual,
      on: doc.on,
      event: doc.event,
      openRuleIds: [...doc.open_rule_ids],
      openUsed,
      assumedUsed,
      ruleCorrect: openUsed.length === 0 && assumedUsed.length === 0,
    },
    ceilingKw,
    meteringFactor,
    mgukTorqueMaxNm,
    normalCapKw: (v) => under(curve(normal, check(v))),
    overtakeCapKw: (v) => under(curve(over, check(v))),
    restrictedSectorCapKw: (v) => under(restrictedCurve(check(v))),
    capKw: (v, o) => {
      check(v);
      let cap = o.overtake ? curve(over, v) : curve(normal, v);
      if (o.restricted) cap = Math.min(cap, restrictedCurve(v));
      return under(cap);
    },
  };
}
