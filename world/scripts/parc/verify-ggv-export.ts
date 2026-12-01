/**
 * Checks the g-g-v capability exporter (scripts/parc/ggv-export.ts): the protocol config parses with a status line per
 * section, two runs on the same inputs are byte-identical, the export has the contract's per_speed_pure shape (lateral limit,
 * straight-line drive and brake, the friction-ellipse assumption declared, a point with its achieved mean speed for every
 * value), the context is fully pinned and context_hash is the hash of its canonical JSON, the lateral limit rises with
 * speed over the knots run, the sidecar holds raw diagnostics only, and the built-in row is not what was exported.
 *
 *   npx tsx scripts/parc/verify-ggv-export.ts
 *
 * Runs the exporter on two speed knots only (about 40 s each). The contract itself is checked by tests/world/test_ggv_export.py.
 */
import { spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { mkdtempSync, readFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';

let failed = 0;
function check(name: string, ok: boolean, detail = ''): void {
  console.log(`${ok ? 'ok  ' : 'FAIL'} ${name}${detail ? ' (' + detail + ')' : ''}`);
  if (!ok) failed++;
}

const WORLD = resolve(__dirname, '..', '..');
const CONFIG = join(WORLD, '..', 'config', 'world', 'ggv_protocol.yaml');
const text = readFileSync(CONFIG, 'utf8');
const sections = [...text.matchAll(/^([a-z_]+):\s*$/gm)].map((m) => m[1]);
const statuses = [...text.matchAll(/^  status: "(.+)"$/gm)].length;
check('every config section has a status line', sections.length > 0 && statuses === sections.length, `${statuses} of ${sections.length}`);

function run(dir: string): void {
  const r = spawnSync(process.execPath, ['--disable-warning=THREE_CJS_DEPRECATED', '--import', 'tsx', join(WORLD, 'scripts/parc/ggv-export.ts'), '--out-dir', dir, '--speeds', '25,45'], {
    cwd: WORLD,
    env: { ...process.env, NEXT_PUBLIC_HOSTED_CONTENT: '0' },
    encoding: 'utf8',
  });
  if (r.status !== 0) throw new Error(`exporter failed: ${r.stderr}`);
}
const a = mkdtempSync(join(tmpdir(), 'ggv-a-'));
const b = mkdtempSync(join(tmpdir(), 'ggv-b-'));
const empty = mkdtempSync(join(tmpdir(), 'ggv-c-'));
run(a);
run(b);
for (const f of ['ggv_capability.json', 'ggv_sidecar.json', 'ggv_vs_builtin.json']) {
  check(`${f} is byte-identical across two runs`, readFileSync(join(a, f)).equals(readFileSync(join(b, f))));
}
const doc = JSON.parse(readFileSync(join(a, 'ggv_capability.json'), 'utf8'));
const env = doc.envelope;
check('manifest is a capability export with provenance MODELLED', doc.manifest.export_kind === 'capability' && doc.manifest.provenance.label === 'MODELLED' && doc.manifest.replay === null);
check('per_speed_pure: lateral, straight-line drive and brake per speed; no 2-D table', env.dimensionality === 'per_speed_pure' && env.drive_ax_mps2 === null && env.brake_ax_mps2 === null && env.lateral_fraction === null && env.straight_drive_ax_mps2.length === env.speed_mps.length && env.straight_brake_ax_mps2.length === env.speed_mps.length && env.components.straight_drive_ax_mps2.status === 'available');
check('the friction-ellipse combined demand is declared as an ASSUMPTION with its exponent from config', env.combined_demand.kind === 'friction_ellipse' && env.combined_demand.status === 'ASSUMED' && env.combined_demand.exponent === Number(/^  exponent:\s*([0-9.]+)/m.exec(text.slice(text.indexOf('\nellipse:')))?.[1]));
const nonNull = env.lateral_max_mps2.filter((v: number | null) => v !== null) as number[];
check('knots strictly increase and the lateral limit rises with speed over the values present', env.speed_mps.every((v: number, i: number, x: number[]) => i === 0 || v > x[i - 1]) && nonNull.every((v, i, x) => i === 0 || v > x[i - 1]), env.lateral_max_mps2.join(', '));
const key = (p: { component: string; speed_mps: number }) => `${p.component}@${p.speed_mps}`;
const pointOf = new Map<string, { status: string; reason: string | null; achieved_mean_speed_mps: number | null }>(env.points.map((p: { component: string; speed_mps: number; status: string; reason: string | null; achieved_mean_speed_mps: number | null }) => [key(p), p]));
const arrays: [string, (number | null)[]][] = [['lateral_max_mps2', env.lateral_max_mps2], ['straight_drive_ax_mps2', env.straight_drive_ax_mps2], ['straight_brake_ax_mps2', env.straight_brake_ax_mps2]];
check('every value has a measured point with its achieved mean speed (a straight-line window spans a speed range, so its mean is within 15 m/s of the knot, a lateral one within 3); every null has a dropped point with a reason', arrays.every(([name, vals]) => vals.every((v, i) => { const p = pointOf.get(`${name}@${env.speed_mps[i]}`); return !!p && (v === null ? p.status === 'dropped' && !!p.reason && p.achieved_mean_speed_mps === null : p.status === 'measured' && p.reason === null && typeof p.achieved_mean_speed_mps === 'number' && Math.abs(p.achieved_mean_speed_mps - env.speed_mps[i]) < (name === 'lateral_max_mps2' ? 3 : 15)); })) && pointOf.size === 3 * env.speed_mps.length);
check('straight-line drive falls with speed and brake is positive', env.straight_brake_ax_mps2.every((v: number) => v > 0) && env.straight_drive_ax_mps2.every((v: number, i: number, x: number[]) => i === 0 || v < x[i - 1]), `${env.straight_drive_ax_mps2.join(', ')} | ${env.straight_brake_ax_mps2.join(', ')}`);
const CONTEXT_KEYS = ['track_id', 'car_id', 'compound_id', 'setup_id', 'aero_mode', 'track_temperature_c', 'air_temperature_c', 'tyre_temperature_c', 'dry', 'fuel_mass_kg', 'vehicle_mass_kg', 'tyre_wear_fraction', 'tyre_initial_surface_temperature_c', 'tyre_initial_core_temperature_c', 'ers_mode', 'ers_store_start_mj', 'driver_aid_lateral', 'driver_aid_straight', 'wake', 'straight_mode'];
check('every context key is present and pinned, and they are exactly the contract keys', JSON.stringify(Object.keys(doc.context).sort()) === JSON.stringify([...CONTEXT_KEYS].sort()) && Object.values(doc.context).every((v) => v !== null));
const canon = (v: unknown): string => (v === null || typeof v !== 'object' ? JSON.stringify(v) : Array.isArray(v) ? `[${v.map(canon).join(',')}]` : `{${Object.keys(v as object).sort().map((k) => `${JSON.stringify(k)}:${canon((v as Record<string, unknown>)[k])}`).join(',')}}`);
check('context_hash is the sha256 of the canonical JSON of the context (so it covers every key)', doc.context_hash === `sha256:${createHash('sha256').update(canon(doc.context)).digest('hex')}`);
const side = JSON.parse(readFileSync(join(a, 'ggv_sidecar.json'), 'utf8'));
check('the sidecar holds raw diagnostics only: no context, no straight-line values, no dropped list', !('full_context' in side) && !('straight_line' in side) && !('knots_without_steady_lateral_point_mps' in side) && Array.isArray(side.lateral) && Array.isArray(side.combined) && side.context_hash === doc.context_hash);
check('no clock or host in the export', !/generated_at|hostname|\/Users\//.test(JSON.stringify(doc)));
const cmp = JSON.parse(readFileSync(join(a, 'ggv_vs_builtin.json'), 'utf8'));
check('export differs from the built-in row', cmp.knots.every((k: { lateral: { measured_mps2: number; builtin_mps2: number } }) => k.lateral.measured_mps2 !== k.lateral.builtin_mps2));
void empty;
if (failed) {
  console.log(`\n${failed} check(s) failed`);
  process.exit(1);
}
console.log('\nverify-ggv-export: all checks passed');
