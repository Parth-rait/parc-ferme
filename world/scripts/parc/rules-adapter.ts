/**
 * Parc Fermé W2 T4: the config-only part of the rules adapter.
 *
 * `deriveProfile(stock, rules)` returns a deep-cloned f12026-car profile whose MGU-K deploy-vs-speed tables are capped by
 * the C5.2.8 curves and whose torque tables are clipped at the C5.2.11 limit. It installs no hook and changes no physical
 * efficiency, per-lap field or store size. The layers are kept apart:
 *
 *   rule layer        DC caps of C5.2.7/C5.2.8, from rules-curves.ts (kW DC)
 *   metering layer    C5.2.21 factor 0.97: the shaft-side controller target is 0.97 x the DC cap (a regulatory conversion)
 *   physics layer     deployEfficiency 0.95 and harvestEfficiency 0.92: NOT touched
 *
 * The restricted-sector cap needs lap progress, so it cannot be a speed table; it is returned for the later hook (H1) and
 * applied to nothing here. The stock profile is never modified.
 */
import { createHash } from 'node:crypto';
import type { CarSimProfile } from '../../src/lib/sim/f12026-car/F12026CarSim';
import { Lut } from '../../src/lib/sim/lut';
import type { RulesCurves } from './rules-curves';

type Points = Array<[number, number]>;

export function canonicalJson(value: unknown): string {
  if (value === null || typeof value === 'boolean' || typeof value === 'string') return JSON.stringify(value);
  if (typeof value === 'number') {
    if (!Number.isFinite(value)) throw new Error('canonical JSON: non-finite number');
    return JSON.stringify(value);
  }
  if (Array.isArray(value)) return '[' + value.map(canonicalJson).join(',') + ']';
  if (typeof value === 'object') {
    const o = value as Record<string, unknown>;
    return '{' + Object.keys(o).filter((k) => typeof o[k] !== 'function' && o[k] !== undefined).sort().map((k) => JSON.stringify(k) + ':' + canonicalJson(o[k])).join(',') + '}';
  }
  throw new Error(`canonical JSON: unsupported ${typeof value}`);
}

/** Clip a piecewise-linear table (x, y) at `max`, adding the points where it crosses the limit so the shape is kept */
export function clipLut(points: Points, max: number): Points {
  const out: Points = [];
  for (let i = 0; i < points.length; i++) {
    const [x, y] = points[i];
    if (i > 0) {
      const [px, py] = points[i - 1];
      if ((py < max && y > max) || (py > max && y < max)) out.push([px + ((max - py) * (x - px)) / (y - py), max]);
    }
    out.push([x, Math.min(y, max)]);
  }
  return out;
}

/** min(stock(x), limit(x)) as a table: both are linear between the union of their knots, plus the crossing points */
function capTable(stock: Points, limit: (x: number) => number, limitKnots: number[], tail: number): Points {
  const stockLut = new Lut(stock);
  const xs = [...new Set([...stock.map((p) => p[0]), ...limitKnots, tail])].sort((a, b) => a - b);
  const out: Points = [];
  const f = (x: number): number => Math.min(stockLut.evaluate(x), limit(x));
  for (let i = 0; i < xs.length; i++) {
    if (i > 0) {
      const a = xs[i - 1];
      const b = xs[i];
      const da = stockLut.evaluate(a) - limit(a);
      const db = stockLut.evaluate(b) - limit(b);
      if ((da < 0 && db > 0) || (da > 0 && db < 0)) {
        const x = a + (da * (b - a)) / (da - db);
        out.push([x, f(x)]);
      }
    }
    out.push([xs[i], f(xs[i])]);
  }
  return out;
}

export interface DerivedProfile {
  profile: CarSimProfile;
  layers: { meteringFactor: number; mgukTorqueMaxNm: number; ceilingKw: number };
  ruleCorrect: boolean;
  openRuleIds: string[];
  derivedConfigSha256: string;
  /** For the later hook H1: not applied by this adapter */
  restrictedSectorCapKw: (speedKph: number) => number;
}

export function deriveProfile(stock: CarSimProfile, rules: RulesCurves): DerivedProfile {
  const config = structuredClone(stock.config) as CarSimProfile['config'];
  const maxDeployW = config.ers.ERS_MAX_DEPLOY;
  // Knees of the C5.2.7/C5.2.8 curves, found by sampling for slope changes at 0.5 km/h would miss exact knees: use the
  // regulation's own breakpoints through the caps (full-power ends where the curve meets the ceiling, then the pieces' ends)
  const knees = (cap: (v: number) => number): number[] => {
    const ks: number[] = [0];
    for (let v = 0.5; v <= 400; v += 0.5) {
      const slope = (a: number, b: number): number => b - a;
      if (Math.abs(slope(cap(v - 0.5), cap(v)) - slope(cap(v), cap(v + 0.5))) > 1e-9) ks.push(v);
    }
    return ks;
  };
  const refine = (cap: (v: number) => number): number[] => {
    // each coarse knee lies within one 0.5 km/h cell: locate the two lines' intersection exactly
    const out: number[] = [];
    for (const k of knees(cap)) {
      const a = k - 0.5;
      const b = k + 0.5;
      // left line through (a-0.5, a), right line through (b, b+0.5): intersect
      const l0 = cap(a - 0.5);
      const l1 = cap(a);
      const r0 = cap(b);
      const r1 = cap(b + 0.5);
      const ls = (l1 - l0) / 0.5;
      const rs = (r1 - r0) / 0.5;
      out.push(k, ls !== rs ? (r0 - l0 + ls * (a - 0.5) - rs * b) / (ls - rs) : k);
    }
    return out.filter((x) => Number.isFinite(x) && x >= 0 && x <= 400);
  };
  const normalKnees = refine((v) => rules.normalCapKw(Math.max(0, v)));
  const overtakeKnees = refine((v) => rules.overtakeCapKw(Math.max(0, v)));
  for (const name of Object.keys(config.performanceModes) as Array<keyof typeof config.performanceModes>) {
    const mode = config.performanceModes[name];
    if (mode.deployFraction <= 0) continue; // no deployment in this mode: nothing to cap
    const dc = name === 'PSH' ? rules.overtakeCapKw : rules.normalCapKw;
    const kn = name === 'PSH' ? overtakeKnees : normalKnees;
    const limit = (v: number): number => (rules.meteringFactor * dc(Math.max(0, v)) * 1000) / (maxDeployW * mode.deployFraction);
    mode.deployVsSpeed = capTable(mode.deployVsSpeed as unknown as Points, limit, kn, 400);
  }
  config.ers.torqueLut = clipLut(config.ers.torqueLut as unknown as Points, rules.mgukTorqueMaxNm);
  config.ers.coastLut = clipLut(config.ers.coastLut as unknown as Points, rules.mgukTorqueMaxNm);
  const profile = { ...stock, config } as CarSimProfile;
  return {
    profile,
    layers: { meteringFactor: rules.meteringFactor, mgukTorqueMaxNm: rules.mgukTorqueMaxNm, ceilingKw: rules.ceilingKw },
    ruleCorrect: rules.meta.ruleCorrect,
    openRuleIds: [...rules.meta.openUsed],
    derivedConfigSha256: 'sha256:' + createHash('sha256').update(canonicalJson(config)).digest('hex'),
    restrictedSectorCapKw: (v) => rules.restrictedSectorCapKw(v),
  };
}
