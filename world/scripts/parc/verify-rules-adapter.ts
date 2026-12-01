/**
 * Checks the rules curves and the config-only rules adapter (rules-curves.ts, rules-adapter.ts), W2 T4.
 *
 *   npx tsx scripts/parc/verify-rules-adapter.ts [--write-grid <path>]
 *
 * The expected values below are the FIA text's own formulas (Section C Issue 21, C5.2.7 and C5.2.8, pages 64),
 * written here independently of the code under test. The code reads its numbers only from config/world/rules_compiled.json.
 * With --write-grid the shared speed grid for the Python parity test is written to <path>; without it the committed
 * fixture tests/world/fixtures/rules_caps_grid.json is checked against what this code gives now.
 */
import { copyFileSync, mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { createHash } from 'node:crypto';
import { F12026CarSim, F12026_SIM_PROFILE } from '../../src/lib/sim/f12026-car/F12026CarSim';
import { Lut } from '../../src/lib/sim/lut';
import { createFlatTestTrack } from '../lib/flat-track';
import { CompiledHashError, OpenRulesError, loadRulesCurves } from './rules-curves';
import { canonicalJson, clipLut, deriveProfile } from './rules-adapter';

let failed = 0;
function check(name: string, ok: boolean, detail = ''): void {
  console.log(`${ok ? 'ok  ' : 'FAIL'} ${name}${detail ? ' (' + detail + ')' : ''}`);
  if (!ok) failed++;
}
const near = (a: number, b: number, tol = 1e-9): boolean => Math.abs(a - b) <= tol;

// ---- the FIA text, as an oracle ---------------------------------------------------------------------------------------
const CEIL = 350;
const normalText = (v: number): number => Math.max(0, Math.min(CEIL, v < 340 ? 1800 - 5 * v : v < 345 ? 6900 - 20 * v : 0));
const overtakeText = (v: number): number => Math.max(0, Math.min(CEIL, v < 355 ? 7100 - 20 * v : 0));
const restrictedText = (v: number): number => (v < 310 ? 250 : v < 340 ? 1800 - 5 * v : v < 345 ? 6900 - 20 * v : 0);

const WORLD = resolve(__dirname, '..', '..');
const REPO = resolve(WORLD, '..');
const FIXTURE = join(REPO, 'tests', 'world', 'fixtures', 'rules_caps_grid.json');

// ---- loading: strict refuses OPEN, hash is checked ---------------------------------------------------------------------
let strictMsg = '';
let strictIds: string[] = [];
try {
  loadRulesCurves();
} catch (e) {
  if (e instanceof OpenRulesError) {
    strictMsg = e.message;
    strictIds = e.ruleIds;
  } else throw e;
}
check('strict load refuses while a needed rule is OPEN and names it', strictIds.length > 0 && strictIds.every((id) => strictMsg.includes(id)), strictIds.join(', '));

const rules = loadRulesCurves({ allowOpen: true });
check('allow-open load is marked not rule-correct and lists the open rules', rules.meta.ruleCorrect === false && rules.meta.openUsed.length > 0, rules.meta.openUsed.join(', '));
check('load reports the compiled file sha256', /^sha256:[0-9a-f]{64}$/.test(rules.meta.compiledSha256));

const tmp = mkdtempSync(join(tmpdir(), 'rules-'));
const bad = join(tmp, 'rules_compiled.json');
copyFileSync(join(REPO, 'config', 'world', 'rules_compiled.json'), bad);
writeFileSync(bad, readFileSync(bad, 'utf8').replace('"event":null', '"event":"x"'));
let hashErr = false;
try {
  loadRulesCurves({ compiledPath: bad, hashPath: join(REPO, 'config', 'world', 'rules_compiled.sha256'), allowOpen: true });
} catch (e) {
  hashErr = e instanceof CompiledHashError;
}
check('a compiled file that does not match its sha256 is refused', hashErr);

// ---- curve breakpoints ---------------------------------------------------------------------------------------------------
const knees = [0, 100, 289.9, 290, 290.1, 300, 309.9, 310, 310.1, 320, 337.4, 337.5, 337.6, 339.9, 340, 340.1, 344.9, 345, 345.1, 354.9, 355, 355.1, 400];
let badN = 0;
let badO = 0;
let badR = 0;
for (const v of knees) {
  if (!near(rules.normalCapKw(v), normalText(v))) badN++;
  if (!near(rules.overtakeCapKw(v), overtakeText(v))) badO++;
  if (!near(rules.restrictedSectorCapKw(v), Math.min(CEIL, restrictedText(v)))) badR++;
}
check('normal cap equals the FIA formulas at every knee', badN === 0, `${badN} off`);
check('Overtake cap equals the FIA formulas at every knee', badO === 0, `${badO} off`);
check('restricted-sector cap equals the FIA formulas at every knee', badR === 0, `${badR} off`);
check('absolute 350 kW ceiling holds: no cap exceeds it and the curves reach it', rules.ceilingKw === 350 && knees.every((v) => rules.capKw(v, { overtake: true }) <= 350 && rules.capKw(v, {}) <= 350) && near(rules.normalCapKw(100), 350) && near(rules.overtakeCapKw(337.5), 350));
check('caps are zero from 345 (normal) and 355 (Overtake) km/h', rules.normalCapKw(345) === 0 && rules.normalCapKw(500) === 0 && rules.overtakeCapKw(355) === 0 && rules.overtakeCapKw(500) === 0);
check('restricted sector with Overtake takes the lower of the two (as the Lab does)', near(rules.capKw(300, { overtake: true, restricted: true }), 250) && near(rules.capKw(320, { overtake: true, restricted: true }), 200));
check('metering factor and torque limit come from the compiled file', rules.meteringFactor === 0.97 && rules.mgukTorqueMaxNm === 500);
check('negative or non-finite speed is refused', (() => { try { rules.normalCapKw(-1); return false; } catch { return true; } })() && (() => { try { rules.normalCapKw(NaN); return false; } catch { return true; } })());

// ---- the adapter ------------------------------------------------------------------------------------------------------------
const stockHash = (): string => 'sha256:' + createHash('sha256').update(canonicalJson(F12026_SIM_PROFILE.config)).digest('hex');
const before = stockHash();
const d1 = deriveProfile(F12026_SIM_PROFILE, rules);
const d2 = deriveProfile(F12026_SIM_PROFILE, rules);
check('stock profile is unchanged after deriving (deep-clone isolation)', stockHash() === before && d1.profile.config !== F12026_SIM_PROFILE.config && d1.profile.config.ers !== F12026_SIM_PROFILE.config.ers);
const mutated = deriveProfile(F12026_SIM_PROFILE, rules);
(mutated.profile.config.ers as { ERS_MAX_DEPLOY: number }).ERS_MAX_DEPLOY = 1;
(mutated.profile.config.performanceModes.PSH.deployVsSpeed as unknown as number[][]).push([999, 1]);
check('mutating a derived profile never reaches the stock profile', stockHash() === before && F12026_SIM_PROFILE.config.ers.ERS_MAX_DEPLOY === 350000);
check('deriving twice gives identical configs and hashes', d1.derivedConfigSha256 === d2.derivedConfigSha256 && canonicalJson(d1.profile.config) === canonicalJson(d2.profile.config));
check('derived config differs from stock (the curves are applied)', d1.derivedConfigSha256 !== before);
check('derived profile carries rule-correctness from the rules', d1.ruleCorrect === false && d1.openRuleIds.length > 0);

const ers = F12026_SIM_PROFILE.config.ers;
const stockModes = F12026_SIM_PROFILE.config.performanceModes;
let worst = 0;
let overshoot = 0;
for (const m of ['PSH', 'RAC', 'BAL', 'LIC', 'CHR'] as const) {
  const stockLut = new Lut(stockModes[m].deployVsSpeed);
  const derLut = new Lut(d1.profile.config.performanceModes[m].deployVsSpeed);
  const df = stockModes[m].deployFraction;
  for (let v = 0; v <= 420; v += 0.25) {
    const capDcKw = m === 'PSH' ? overtakeText(v) : normalText(v);
    const shaftW = 0.97 * capDcKw * 1000;
    const want = df > 0 ? Math.min(stockLut.evaluate(v), shaftW / (ers.ERS_MAX_DEPLOY * df)) : stockLut.evaluate(v);
    worst = Math.max(worst, Math.abs(derLut.evaluate(v) - want));
    if (df > 0 && ers.ERS_MAX_DEPLOY * df * derLut.evaluate(v) > shaftW + 1e-6) overshoot++;
  }
}
check('derived deploy-vs-speed tables equal min(stock strategy, 0.97 x DC cap) at 0.25 km/h steps', worst < 1e-9, `worst ${worst.toExponential(2)}`);
check('shaft-side deploy never exceeds 0.97 x the DC cap', overshoot === 0);

const sd = d1.profile.config.ers;
const same = ['ERS_MAX_DEPLOY', 'maxHarvestW', 'ERS_MAX_CHARGE', 'deployPerLapJ', 'harvestPerLapJ', 'deployEfficiency', 'harvestEfficiency'] as const;
check('physical efficiencies, store and per-lap fields are NOT changed by the config-only adapter', same.every((k) => sd[k] === ers[k]));
check('the 0.97 metering factor is a named layer, applied to nothing physical', d1.layers.meteringFactor === 0.97 && sd.deployEfficiency === 0.95 && sd.harvestEfficiency === 0.92);

const clipped = clipLut([[0, 0], [1000, 495], [6000, 654], [15000, 241]] as Array<[number, number]>, 500);
check('torque clip caps the table at 500 Nm and keeps the crossing points', Math.max(...clipped.map((p) => p[1])) === 500 && clipped.some((p) => p[1] === 500 && p[0] > 1000 && p[0] < 6000) && new Lut(clipped).evaluate(1000) === 495);
check('f12026-car torque tables (peak 495 Nm) are unchanged by the 500 Nm clip', canonicalJson(sd.torqueLut) === canonicalJson(ers.torqueLut) && canonicalJson(sd.coastLut) === canonicalJson(ers.coastLut));

// ---- smoke: a car built from the derived profile steps ------------------------------------------------------------------------
const pad = createFlatTestTrack(40_000, 3000);
const car = new F12026CarSim(pad, null, d1.profile);
car.teleportToDistance(1500, 60, 0);
for (let i = 0; i < 120; i++) car.step(1 / 120, { throttle: 1 });
check('smoke: a car on the derived profile steps for 1 s, no hook installed', Number.isFinite(car.vxMs) && car.vxMs > 50 && (car.vehicle as unknown as { ersCapDcW?: unknown }).ersCapDcW === undefined);

// ---- the shared grid for the Python parity test -------------------------------------------------------------------------------
const grid: number[] = [];
for (let v = 0; v <= 400; v += 0.5) grid.push(v);
for (const k of knees) for (const d of [-0.1, 0, 0.1]) if (k + d >= 0) grid.push(Number((k + d).toFixed(6)));
const speeds = [...new Set(grid)].sort((a, b) => a - b);
const r9 = (x: number): number => Number(x.toFixed(9));
const fixture = {
  note: 'Written by world/scripts/parc/verify-rules-adapter.ts; the Python parity test compares parc.lab.rules to it. Regenerate with --write-grid after the compiled rules change.',
  compiled_sha256: rules.meta.compiledSha256,
  rule_correct: rules.meta.ruleCorrect,
  open_rule_ids_used: rules.meta.openUsed,
  speeds_kph: speeds,
  normal_kw: speeds.map((v) => r9(rules.capKw(v, {}))),
  overtake_kw: speeds.map((v) => r9(rules.capKw(v, { overtake: true }))),
  restricted_normal_kw: speeds.map((v) => r9(rules.capKw(v, { restricted: true }))),
  restricted_overtake_kw: speeds.map((v) => r9(rules.capKw(v, { overtake: true, restricted: true }))),
};
const text = JSON.stringify(fixture) + '\n';
const wi = process.argv.indexOf('--write-grid');
if (wi >= 0) {
  writeFileSync(process.argv[wi + 1], text);
  console.log(`wrote ${process.argv[wi + 1]}`);
} else {
  check('committed grid fixture equals what this code gives now', readFileSync(FIXTURE, 'utf8') === text);
}
if (failed) {
  console.log(`\n${failed} check(s) failed`);
  process.exit(1);
}
console.log('\nverify-rules-adapter: all checks passed');
