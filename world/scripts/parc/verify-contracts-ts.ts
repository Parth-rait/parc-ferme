/**
 * Parc Fermé W1-k: World output passes cross-language contract validation.
 *
 *   node --disable-warning=THREE_CJS_DEPRECATED --import tsx scripts/parc/verify-contracts-ts.ts
 *
 * Runs the replay exporter (1 lap, 2 cars, 10 Hz, seed 1) into a scratch directory, then calls the Ajv validator in
 * contracts/ts (which loads contracts/jsonschema/v1) on: that export, the committed g-g-v capability fixture
 * (tests/world/fixtures/ggv/ggv_capability.json), and corrupted copies of both, which must fail. Needs
 * `npm ci --ignore-scripts` in contracts/ts. Writes only under the system temp directory.
 */
import { spawnSync } from 'node:child_process';
import { cpSync, existsSync, mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';

const WORLD = resolve(__dirname, '..', '..');
const REPO = resolve(WORLD, '..');
const VALIDATOR = join(REPO, 'contracts', 'ts', 'validate.mjs');
const GGV = join(REPO, 'tests', 'world', 'fixtures', 'ggv', 'ggv_capability.json');
const failures: string[] = [];
const check = (name: string, ok: boolean, detail = '') => {
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name.padEnd(78)} ${detail}`);
  if (!ok) failures.push(name);
};

if (!existsSync(join(REPO, 'contracts', 'ts', 'node_modules', 'ajv'))) {
  console.error('verify-contracts-ts: contracts/ts/node_modules is missing; run `npm ci --ignore-scripts` in contracts/ts');
  process.exit(2);
}

const validate = (kind: 'replay' | 'ggv', target: string) => {
  const r = spawnSync(process.execPath, [VALIDATOR, kind, target], { encoding: 'utf8', maxBuffer: 64 * 1024 * 1024 });
  return { status: r.status, out: `${r.stdout ?? ''}${r.stderr ?? ''}` };
};

const scratch = mkdtempSync(join(tmpdir(), 'parc-contracts-ts-'));
const exportDir = join(scratch, 'export');
const run = spawnSync(
  process.execPath,
  ['--disable-warning=THREE_CJS_DEPRECATED', '--import', 'tsx', join(__dirname, 'race-export.ts'), '--track', 'rwanda_official_short', '--car', 'f12026-car', '--laps', '1', '--cars', '2', '--seed', '1', '--damage', 'off', '--trace-hz', '10', '--out-dir', exportDir],
  { cwd: WORLD, encoding: 'utf8', maxBuffer: 64 * 1024 * 1024, env: { ...process.env, NEXT_PUBLIC_HOSTED_CONTENT: '0' } }
);
check('the exporter ran (1 lap, 2 cars, 10 Hz)', run.status === 0, run.status === 0 ? '' : run.stderr);
if (run.status !== 0) process.exit(1);

const good = validate('replay', exportDir);
console.log(good.out.trim().split('\n').map((l) => `      ${l}`).join('\n'));
check('fresh replay export validates against contracts/jsonschema/v1', good.status === 0 && /VALID: replay/.test(good.out));

const ggv = validate('ggv', GGV);
console.log(ggv.out.trim().split('\n').map((l) => `      ${l}`).join('\n'));
check('committed g-g-v capability fixture validates', ggv.status === 0 && /VALID: ggv/.test(ggv.out));

// corrupted copies must fail, with the JSON path in the message
const badDir = join(scratch, 'export-bad');
cpSync(exportDir, badDir, { recursive: true });
const laps = JSON.parse(readFileSync(join(badDir, 'laps.json'), 'utf8'));
delete laps[0].lap_time_s;
writeFileSync(join(badDir, 'laps.json'), JSON.stringify(laps));
const badReplay = validate('replay', badDir);
check('a laps row without lap_time_s fails (exit 1, names the column)', badReplay.status === 1 && badReplay.out.includes('lap_time_s'), badReplay.out.split('\n').find((l) => l.startsWith('INVALID laps.json')) ?? '');

const doc = JSON.parse(readFileSync(GGV, 'utf8'));
doc.envelope.lateral_max_mps2 = 'fast';
const badGgv = join(scratch, 'ggv-bad.json');
writeFileSync(badGgv, JSON.stringify(doc));
const badG = validate('ggv', badGgv);
check('a g-g-v document with a string lateral limit fails (exit 1)', badG.status === 1 && badG.out.includes('lateral_max_mps2'));

console.log(`(scratch kept at ${scratch}; this script deletes nothing)`);
if (failures.length > 0) {
  console.log(`\n${failures.length} check(s) FAILED:\n  ${failures.join('\n  ')}`);
  process.exit(1);
}
console.log('\nall contract validation checks passed');
