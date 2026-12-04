/**
 * Parc Fermé W5: checks of the Lab-targets hook (makeDrivePlanFromTargets, AiOpponentField.refreshPlan's labTargets branch)
 * and of the plan-acceptance rule used by scripts/parc/lab-plan-drive.ts.
 *
 *   node --disable-warning=THREE_CJS_DEPRECATED --import tsx scripts/parc/verify-lab-targets.ts
 *
 * 1. no Lab targets: a field car's drive plan is exactly the World's own (makeDrivePlan on the f1 line at the car's plan grip);
 * 2. Lab targets set (and the car's plan cleared, then a refresh): the car's plan IS the targets, and a later grip change leaves it alone;
 * 3. a plan with a wrong hash, a null hash, a failed solver or a wrong grid is rejected, and the matching plan accepted;
 * 4. makeDrivePlanFromTargets refuses arrays that do not match the AI grid.
 * The canonical race hash (no-targets behaviour of whole races) is checked by verify-race-canonical.ts, unchanged.
 */
import { readFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { getActiveTrackData, setActiveTrack, type RawTrackJson } from '../../src/lib/track-data';
import { F12026CarSim } from '../../src/lib/sim/f12026-car/F12026CarSim';
import { AI_DRIVERS, AiOpponentField } from '../../src/lib/sim/ai-opponents';
import { aiTrackFor } from '../../src/lib/sim/ai/ai-track';
import { carLimitsFor } from '../../src/lib/sim/ai/ggv';
import { makeDrivePlan, makeDrivePlanFromTargets } from '../../src/lib/sim/ai/drive-plan';
import { aiLineOffsetM } from '../../src/lib/sim/speed-profile';
import { loadGlbGeometry } from '../lib/glb-geometry';
import { planProblems, worldHashes } from './lab-plan-drive';

let failed = 0;
const check = (name: string, ok: boolean, detail = ''): void => {
  console.log(`${ok ? 'ok  ' : 'FAIL'} ${name}${detail ? ' (' + detail + ')' : ''}`);
  if (!ok) failed++;
};
const same = (a: ArrayLike<number>, b: ArrayLike<number>): boolean => a.length === b.length && Array.from(a).every((x, i) => x === b[i]);

const WORLD = resolve(__dirname, '..', '..');
const TRACK = 'rwanda_official_short';
setActiveTrack(TRACK, JSON.parse(readFileSync(join(WORLD, 'public', 'tracks', TRACK, 'track_data.json'), 'utf8')) as RawTrackJson);
const track = getActiveTrackData(1200);
const at = aiTrackFor(track);

function makeField(): AiOpponentField {
  const tmpl = new F12026CarSim(track, loadGlbGeometry(`public${track.meshUrl}`));
  const f = new AiOpponentField(track, tmpl, AI_DRIVERS.slice(0, 2), undefined, { seed: 1, spectate: true, learning: false, gridOrder: 'qualifying' });
  f.raceLaps = 2;
  f.startRace(true);
  return f;
}
type Sim = { aiPlan?: { n: Float64Array; v: Float64Array } | null; labTargets?: unknown };
const simsOf = (f: AiOpponentField): Sim[] => (f as unknown as { cars: { ai: Sim; planGrip: number }[] }).cars.map((c) => c.ai);
const gripOf = (f: AiOpponentField, i: number): number => (f as unknown as { cars: { planGrip: number }[] }).cars[i].planGrip;

// 1. no Lab targets: the World's own plan
{
  const f = makeField();
  for (let k = 0; k < 120; k++) f.update(1 / 120);
  const sim = simsOf(f)[0];
  const grip = gripOf(f, 0);
  const line = new Float64Array(at.n);
  for (let i = 0; i < at.n; i++) line[i] = aiLineOffsetM(track.getSampleAtDistance(i * at.ds), 'f1');
  const own = makeDrivePlan(at, line, carLimitsFor('f12026-car', grip));
  check('no Lab targets: the car drives the World plan (offsets and speeds identical)', !!sim.aiPlan && same(sim.aiPlan.n, own.n) && same(sim.aiPlan.v, own.v), `grip ${grip}`);
}

// 2. Lab targets: the plan is the targets, whatever the grip does afterwards
{
  const f = makeField();
  for (let k = 0; k < 60; k++) f.update(1 / 120);
  const offs = Float64Array.from({ length: at.n }, (_, i) => 1.5 * Math.sin((2 * Math.PI * i) / at.n));
  const spd = Float64Array.from({ length: at.n }, (_, i) => 45 + 5 * Math.cos((2 * Math.PI * i) / at.n));
  const sim = simsOf(f)[0];
  sim.labTargets = { offsetsM: offs, speedsMps: spd };
  sim.aiPlan = null; // the hook keeps a plan that exists; a caller clears it once and refreshes (setSkill does)
  f.setSkill(100);
  // setSkill rebuilds sim.aiPlan; TypeScript still narrows it to null from the line above, so read it back untyped
  const planNow = sim.aiPlan as unknown as { n: ArrayLike<number>; v: ArrayLike<number> } | null;
  check('Lab targets: the car plan is exactly the Lab offsets and speeds', !!planNow && same(planNow.n, offs) && same(planNow.v, spd));
  const kept = sim.aiPlan;
  f.setSkill(40); // a different grip would rebuild a World plan
  for (let k = 0; k < 120; k++) f.update(1 / 120);
  check('Lab targets: a grip change does not replace the plan', sim.aiPlan === kept);
  const other = simsOf(f)[1];
  check('Lab targets: another car without targets keeps a World plan', !!other.aiPlan && !same(other.aiPlan.v, spd));
}

// 3. plan acceptance
{
  const ggv = join(WORLD, '..', 'tests', 'world', 'fixtures', 'ggv', 'ggv_capability.json');
  const world = worldHashes(TRACK, ggv, join(WORLD, '..', 'config', 'world', 'rules_compiled.sha256'));
  const mk = (over: Record<string, string | null> = {}, status = 'Solve_Succeeded', n = at.n) => ({
    plan_hash: 'sha256:test',
    world_compatibility: { ...world, ...over },
    solver: { status },
    style: 'race_pace',
    ai_grid: { n_points: n, offsets_right_m: new Array(n).fill(0), speeds_mps: new Array(n).fill(40) },
  });
  check('plan with this World\'s hashes is accepted', planProblems(mk(), world, at.n).length === 0, JSON.stringify(Object.values(world).map((h) => (h ?? 'null').slice(0, 14))));
  check('wrong track hash is rejected', planProblems(mk({ track_config_hash: 'sha256:' + '0'.repeat(64) }), world, at.n).some((r) => r.startsWith('track_config_hash')));
  check('wrong car hash is rejected', planProblems(mk({ car_config_hash: 'sha256:' + '1'.repeat(64) }), world, at.n).some((r) => r.startsWith('car_config_hash')));
  check('null plan hash is rejected', planProblems(mk({ rules_config_hash: null }), world, at.n).some((r) => r.includes('null')));
  check('null World hash is rejected', planProblems(mk(), { ...world, rules_config_hash: null }, at.n).some((r) => r.includes('null')));
  check('failed solver status is rejected', planProblems(mk({}, 'Restoration_Failed'), world, at.n).some((r) => r.includes('solver status')));
  check('wrong AI grid length is rejected', planProblems(mk({}, 'Solve_Succeeded', at.n - 1), world, at.n).some((r) => r.startsWith('AI grid')));
}

// 4. the hook refuses arrays that do not match the grid
{
  let threw = false;
  try {
    makeDrivePlanFromTargets(at, new Float64Array(at.n - 1), new Float64Array(at.n), carLimitsFor('f12026-car', 0.97));
  } catch {
    threw = true;
  }
  check('makeDrivePlanFromTargets refuses a wrong-length offset array', threw);
}

console.log(failed ? `\n${failed} check(s) FAILED` : '\nall checks passed');
process.exit(failed ? 1 : 0);
