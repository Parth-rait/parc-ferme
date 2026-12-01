/**
 * Checks the per-compound tyre profiles (compound-profiles.ts) and their wiring into the rules_2026_v1 profile, W2 T8.
 *
 *   node --disable-warning=THREE_CJS_DEPRECATED --import tsx scripts/parc/verify-compound-profiles.ts
 *
 * Every value is ASSUMED (owner, assumptions.yaml ASSUMED_COMPOUND_PROFILES) and never calibrated to real data. Static checks only:
 * monotone wear, window order, the stock profile untouched, the rain tyres untouched, the mass fields. The stint probes (the tyres
 * reach their window; the wear curves' lap-time cost) are verify-compound-stint.ts, which runs the sim.
 */
import { createHash } from 'node:crypto';
import { F12026_SIM_PROFILE } from '../../src/lib/sim/f12026-car/F12026CarSim';
import { canonicalJson } from './rules-adapter';
import { loadRulesProfile } from './rules-profile';

let failed = 0;
function check(name: string, ok: boolean, detail = ''): void {
  console.log(`${ok ? 'ok  ' : 'FAIL'} ${name}${detail ? ' (' + detail + ')' : ''}`);
  if (!ok) failed++;
}
const sha = (x: unknown): string => createHash('sha256').update(canonicalJson(x)).digest('hex');

const stock = F12026_SIM_PROFILE.config;
const stockSha = sha(stock);
const rp = loadRulesProfile();
const cfg = rp.profile.config;
const SLOTS = ['soft', 'medium', 'hard'] as const;
const slot = (c: typeof cfg, s: (typeof SLOTS)[number]) => c.tyreCompounds[c.compoundSlots[s]]!;

// ---- monotone wear -------------------------------------------------------------------------------------------------------
for (const s of SLOTS) {
  const w = slot(cfg, s).wear;
  const curve = w?.curve ?? [];
  const kmUp = curve.every((p, i) => i === 0 || p[0] > curve[i - 1][0]);
  const gripDown = curve.every((p, i) => i === 0 || p[1] <= curve[i - 1][1]);
  check(`${s}: the wear curve starts at 0 km and 100 %, km rises strictly and grip never rises, ends above 0`, curve.length >= 5 && curve[0][0] === 0 && curve[0][1] === 100 && kmUp && gripDown && curve[curve.length - 1][1] > 0, curve.length ? `${curve[curve.length - 1][0]} km to ${curve[curve.length - 1][1]} %` : 'none');
}
const km = (s: (typeof SLOTS)[number], pct: number): number => {
  // km at which the curve first falls to pct (linear between points)
  const c = slot(cfg, s).wear!.curve;
  for (let i = 1; i < c.length; i++) if (c[i][1] <= pct) return c[i - 1][0] + ((c[i - 1][1] - pct) * (c[i][0] - c[i - 1][0])) / (c[i - 1][1] - c[i][1]);
  return Infinity;
};
check('durability order: the 96 % point comes later on a harder compound', km('soft', 96) < km('medium', 96) && km('medium', 96) < km('hard', 96), SLOTS.map((s) => km(s, 96).toFixed(2)).join(' < '));
check('the worn-out point comes later on a harder compound', SLOTS.every((s, i) => i === 0 || slot(cfg, s).wear!.curve.at(-1)![0] > slot(cfg, SLOTS[i - 1]).wear!.curve.at(-1)![0]));

// ---- window order, grip order ---------------------------------------------------------------------------------------------
const win = SLOTS.map((s) => slot(cfg, s).thermalData.optimalTempC);
check('window order soft < medium < hard at both ends', win[0][0] < win[1][0] && win[1][0] < win[2][0] && win[0][1] < win[1][1] && win[1][1] < win[2][1], JSON.stringify(win));
check('the thermal curve of each compound peaks inside its window', SLOTS.every((s) => {
  const t = slot(cfg, s).thermalData;
  const peak = t.thermalPerformanceCurve.reduce((a, b) => (b[1] > a[1] ? b : a));
  return peak[0] >= t.optimalTempC[0] && peak[0] <= t.optimalTempC[1];
}));
check('new-tyre grip order soft > medium > hard (car data, unchanged)', slot(cfg, 'soft').modelData.Dy0! > slot(cfg, 'medium').modelData.Dy0! && slot(cfg, 'medium').modelData.Dy0! > slot(cfg, 'hard').modelData.Dy0!);
const heat = SLOTS.map((s) => slot(cfg, s).thermalData.hysteresis / slot(stock, s).thermalData.hysteresis);
check('core heating multipliers are 1.0, 1.2, 1.3 (ASSUMED) and so rise soft < medium < hard', Math.abs(heat[0] - 1) < 1e-12 && Math.abs(heat[1] - 1.2) < 1e-12 && Math.abs(heat[2] - 1.3) < 1e-12, heat.join(' '));
check('windows, thermal curves and grip levels are the car data, unchanged', SLOTS.every((s) => canonicalJson(slot(cfg, s).thermalData.thermalPerformanceCurve) === canonicalJson(slot(stock, s).thermalData.thermalPerformanceCurve) && canonicalJson(slot(cfg, s).thermalData.optimalTempC) === canonicalJson(slot(stock, s).thermalData.optimalTempC) && canonicalJson(slot(cfg, s).modelData) === canonicalJson(slot(stock, s).modelData)));

// ---- the stock profile, the rain tyres, the mass -----------------------------------------------------------------------------
check('the stock profile is untouched by loading the rules profile (hooks-off parity)', sha(F12026_SIM_PROFILE.config) === stockSha && SLOTS.every((s) => slot(stock, s).wear === undefined));
check('the rain tyres keep today\'s medium-derived values', (['intermediate', 'wet'] as const).every((k) => canonicalJson(cfg.tyreCompounds[cfg.compoundSlots[k]]) === canonicalJson(stock.tyreCompounds[stock.compoundSlots[k]])));
check('mass: 769 kg stays (ASSUMED_VEHICLE_MASS), the Nominal Tyre Mass is not given a number', cfg.chassis.totalMassKg === 769 && stock.chassis.totalMassKg === 769 && rp.assumedRuleIds.includes('ASSUMED_VEHICLE_MASS') && rp.facts.ruleCompoundProfilesNote === undefined);
check('the compound profiles are listed as assumed in the rules profile and recorded in its facts', rp.assumedRuleIds.includes('ASSUMED_COMPOUND_PROFILES') && rp.facts.compound_profiles_applied === true && !rp.ruleCorrect);
check('the car config hash of the rules profile differs from the stock one', rp.configSha256 !== 'sha256:' + stockSha);

if (failed) {
  console.log(`\n${failed} check(s) failed`);
  process.exit(1);
}
console.log('\nverify-compound-profiles: all checks passed');
