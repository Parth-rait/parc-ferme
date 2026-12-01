/**
 * Checks the fuel energy flow limit and burn (fuel-energy.ts) and their wiring into the rules_2026_v1 profile, W2 T7.
 *
 *   npx tsx scripts/parc/verify-fuel-energy.ts [--dump <path>] [--eta <test value>]
 *
 * The expected values are the FIA text's own formulas (C5.2.3 to C5.2.5), written here independently of the code under test.
 * The numeric checks use a TEST eta given by --eta (default 0.40), passed to the code; the profile checks also read the owner's
 * eta_thermal 0.50 (ASSUMED, assumptions.yaml) through the run inputs. --dump writes what the code gives for tests/lab/test_fuel_mass.py.
 * The end-to-end fuel run is verify-fuel-run.ts.
 */
import { writeFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { F12026CarSim } from '../../src/lib/sim/f12026-car/F12026CarSim';
import { createFlatTestTrack } from '../lib/flat-track';
import { efMaxMjH, loadFuelRules, makeFuelHooks, FuelRulesError } from './fuel-energy';
import { loadRulesProfile } from './rules-profile';

let failed = 0;
function check(name: string, ok: boolean, detail = ''): void {
  console.log(`${ok ? 'ok  ' : 'FAIL'} ${name}${detail ? ' (' + detail + ')' : ''}`);
  if (!ok) failed++;
}
const arg = (name: string): string | undefined => {
  const i = process.argv.indexOf(name);
  return i >= 0 ? process.argv[i + 1] : undefined;
};
const ETA = Number(arg('--eta') ?? 0.4);
const LHV = 39.5;

// ---- the FIA text, as an oracle ---------------------------------------------------------------------------------------
const oracle = (rpm: number, pKw: number): number => Math.min(3000, 550 * 6, rpm < 10500 ? 0.27 * rpm + 165 : Infinity, pKw > -50 ? 9.78 * pKw + 869 : 380);
const RPMS = [0, 4000, 10499, 10500, 11000, 12000, 15000];
const POWERS_KW = [-300, -50.0001, -50, -49.9999, 0, 100, 289, 500, 900];

const rules = loadFuelRules();
check('the compiled rules give the three fuel-flow rules', rules.efMaxMjH === 3000 && rules.perCylinderMjH === 550 && rules.lowRpm.belowRpm === 10500 && rules.partialLoad.aboveKw === -50 && rules.partialLoad.floorMjH === 380, rules.compiledSha256);
let worst = 0;
for (const r of RPMS) for (const p of POWERS_KW) worst = Math.max(worst, Math.abs(efMaxMjH(rules, r, p) - oracle(r, p)));
check('EF_max equals the article at every breakpoint', worst === 0, `max difference ${worst}`);

const hooksOf = (eta: number) => makeFuelHooks(rules, eta, LHV);
const hooks = hooksOf(ETA);
const caps = RPMS.map((rpm) => ({ rpm, p_cap_kw: hooks.iceFuelFlowCapW(rpm, 0) / 1000 }));
check('at the crank power ceiling the energy flow is at the limit (or the slope never binds)', caps.every((c) => hooks.efMjH(c.p_cap_kw * 1000) <= oracle(c.rpm, c.p_cap_kw) + 1e-9 && hooks.efMjH((c.p_cap_kw + 0.01) * 1000) > oracle(c.rpm, c.p_cap_kw + 0.01) - 1e-9), caps.map((c) => c.p_cap_kw.toFixed(1)).join(' / '));
check('the ceiling is lower at low rpm (C5.2.4) and rises to the 3000 MJ/h value above 10500 rpm', caps[0].p_cap_kw < caps[1].p_cap_kw && caps[1].p_cap_kw < caps[3].p_cap_kw && caps[3].p_cap_kw === caps[6].p_cap_kw && Math.abs(caps[3].p_cap_kw - (ETA * 3000) / 3.6) < 1e-9);

const burns = [-50_000, 0, 1, 100_000, 300_000, 500_000].map((p) => ({ p_w: p, kg_s: hooks.fuelBurnKgS(11000, p, 1) }));
check('the burn is EF / LHV, and an overrun burns nothing', burns.every((b) => b.p_w <= 0 ? b.kg_s === 0 : Math.abs(b.kg_s - (b.p_w / ETA / 1e6) / LHV) < 1e-15), burns.map((b) => b.kg_s.toExponential(3)).join(' '));

// the mass, as the sim updates it (F12026CarSim: fuelKg = max(0, fuelKg - burn * dt)) on a scripted power trace
const DT = 0.002;
const trace = Array.from({ length: 5000 }, (_, i) => 150_000 + 200_000 * Math.sin(i / 300) - (i % 700 < 60 ? 400_000 : 0));
let fuel = 40;
for (const p of trace) fuel = Math.max(0, fuel - hooks.fuelBurnKgS(11000, p, 1) * DT);
const burnt = trace.reduce((a, p) => a + (Math.max(0, p) / ETA / 1e6 / LHV) * DT, 0);
check('the fuel mass falls by exactly the fuel burnt over a scripted trace', Math.abs(40 - fuel - burnt) < 1e-12, `${burnt.toFixed(6)} kg`);

try {
  makeFuelHooks(rules, 0, LHV);
  check('eta_thermal of 0 is refused', false);
} catch (e) {
  check('eta_thermal of 0 is refused', e instanceof FuelRulesError);
}

// ---- the profile ------------------------------------------------------------------------------------------------------
const mkSim = (p: ReturnType<typeof loadRulesProfile>): F12026CarSim => new F12026CarSim(createFlatTestTrack(40_000, 3000), undefined, p.profile);
const real = loadRulesProfile();
const s0 = mkSim(real);
real.install(s0);
const v0 = s0.vehicle as unknown as { iceFuelFlowCapW?: (rpm: number, w: number) => number };
const owner = hooksOf(0.5);
check('the repository has the owner\'s eta_thermal 0.50 (ASSUMED, assumptions.yaml) and the profile installs both fuel hooks from it', real.fuelHooksInstalled && real.facts.fuel_eta_thermal_status === 'ASSUMED' && typeof v0.iceFuelFlowCapW === 'function' && typeof s0.fuelBurnKgS === 'function' && real.carriesProfile(s0) && Math.abs((v0.iceFuelFlowCapW?.(12000, 0) ?? 0) - owner.iceFuelFlowCapW(12000, 0)) < 1e-9 && Math.abs((s0.fuelBurnKgS?.(12000, 400_000, 1) ?? 0) - owner.fuelBurnKgS(12000, 400_000, 1)) < 1e-18, `ceiling ${((v0.iceFuelFlowCapW?.(12000, 0) ?? 0) / 1000).toFixed(1)} kW at 12000 rpm`);
check('the run is not rule-correct (eta and LHV are ASSUMED) and lists both as assumed, not as unused', !real.ruleCorrect && real.assumedRuleIds.includes('ASSUMED_FUEL_ETA_THERMAL') && real.assumedRuleIds.includes('ASSUMED_FUEL_LHV') && !String(real.facts.rules_not_used_ids).includes('ASSUMED_FUEL_LHV'));

const stockSim = new F12026CarSim(createFlatTestTrack(40_000, 3000));
check('race start fuel: the rules profile fills 84 kg (ceil of 1.40 kg/lap x 58 laps + 2.5 kg, ASSUMED) and the stock car keeps its 35 kg', s0.telemetry.fuelKg === 84 && stockSim.telemetry.fuelKg === 35 && real.facts.race_start_fuel_kg === 84 && real.assumedRuleIds.includes('ASSUMED_RACE_START_FUEL'), `${s0.telemetry.fuelKg} kg vs ${stockSim.telemetry.fuelKg} kg`);
const open = loadRulesProfile({ fuelEtaOverride: { status: 'OPEN' } });
const s1 = mkSim(open);
open.install(s1);
const v1 = s1.vehicle as unknown as { iceFuelFlowCapW?: unknown };
check('with eta_thermal OPEN the profile installs no fuel hook, is not rule-correct and lists the id as OPEN', !open.fuelHooksInstalled && v1.iceFuelFlowCapW === undefined && s1.fuelBurnKgS === undefined && !open.ruleCorrect && open.openRuleIds.includes('ASSUMED_FUEL_ETA_THERMAL') && open.facts.fuel_hooks_installed === false && open.facts.fuel_eta_thermal_status === 'OPEN' && String(open.facts.rules_not_used_ids).includes('ASSUMED_FUEL_LHV'));
const test = loadRulesProfile({ fuelEtaOverride: { status: 'ASSUMED', value: ETA } });
const s2 = mkSim(test);
test.install(s2);
check('with a test value the hooks are the ones of that value', Math.abs(((s2.vehicle as unknown as { iceFuelFlowCapW: (r: number, w: number) => number }).iceFuelFlowCapW(12000, 0)) - hooks.iceFuelFlowCapW(12000, 0)) < 1e-9 && test.carriesProfile(s2) && !test.carriesProfile(s1));
check('the car config is the same whatever eta is', real.configSha256 === open.configSha256 && open.configSha256 === test.configSha256);

if (arg('--dump')) {
  const cases = RPMS.flatMap((rpm) => POWERS_KW.map((p) => ({ rpm, p_kw: p, ef_max_mj_h: efMaxMjH(rules, rpm, p) })));
  writeFileSync(
    resolve(arg('--dump')!),
    JSON.stringify({
      eta: ETA,
      lhv_mj_per_kg: LHV,
      ef_max: cases,
      p_cap: caps,
      burn: burns,
      mass: { dt_s: DT, start_kg: 40, end_kg: fuel, burnt_kg: burnt, trace_p_w: trace },
      profile: {
        real_file: { status: real.facts.fuel_eta_thermal_status, fuel_hooks_installed: real.fuelHooksInstalled, rule_correct: real.ruleCorrect, open_rule_ids: real.openRuleIds, assumed_rule_ids: real.assumedRuleIds },
        open_case: { status: open.facts.fuel_eta_thermal_status, fuel_hooks_installed: open.fuelHooksInstalled, rule_correct: open.ruleCorrect, open_rule_ids: open.openRuleIds, assumed_rule_ids: open.assumedRuleIds },
        test_file: { status: test.facts.fuel_eta_thermal_status, fuel_hooks_installed: test.fuelHooksInstalled, rule_correct: test.ruleCorrect, open_rule_ids: test.openRuleIds, assumed_rule_ids: test.assumedRuleIds },
      },
    }),
  );
}
if (failed) {
  console.log(`\n${failed} check(s) failed`);
  process.exit(1);
}
console.log('\nverify-fuel-energy: all checks passed');
