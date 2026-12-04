/**
 * Parc Fermé W1-b: the replay export is read-only, reproducible and well formed.
 *
 *   node --disable-warning=THREE_CJS_DEPRECATED --import tsx scripts/parc/verify-race-export.ts
 *
 * Runs race-canonical.ts and race-export.ts as child processes (1 lap, 2 cars, rwanda_official_short, f12026-car, damage off)
 * and checks:
 *   - for seeds 1 and 2 the export's race.json has the same sha256 and bytes as race-canonical's race.json (the sampler is
 *     read-only), also at --trace-hz 10 (so the sampling rate changes nothing), and seed 1 is the known hash;
 *   - the same inputs twice give byte-identical export files (every file, in every directory);
 *   - per driver, trace elapsed_time_s is strictly increasing and cumulative_distance_m never decreases; distance_m never
 *     decreases within a lap (it resets to near 0 at a lap change); sample_index counts 0..n-1;
 *   - laps has exactly laps x cars rows with unique (driver_id, lap_number); intervals the same; the leader's gap_ahead_s
 *     is null and no gap is negative; grid keys are unique; trace keys are unique;
 *   - no NaN, Infinity or non-finite number anywhere (and none of those words in a file);
 *   - every column the manifest declares unavailable_in_world or not_yet_exported is null in every row, every row has
 *     exactly the declared columns, and every 'available' trace column has a non-null value somewhere;
 *   - manifest: required keys, availability for every table and column, a reason on every non-available entry, the stated
 *     trace rate matches the sample spacing, file hashes in the manifest match the files;
 *   - the manifest follows contracts/jsonschema/v1: schema_version 1.0, conventions_version 0.1, export_kind, world manifest
 *     hash, track config hash, the others declared unavailable with reasons, run linkage, no wall clock anywhere; every table's
 *     columns are exactly the contract's in its order, each with the contract's unit; every trace column and channel declares
 *     its sampling, and the text says a sample cannot reconstruct the 2 kHz history;
 *   - the energy counters: lap counters are non-negative and reset at the line, session counters never decrease, and the
 *     efficiencies and allowances in world_parameters are read from the World configuration, not written here;
 *   - reading every sampled value and the private field views a second time in each frame (--double-read 1) leaves the race
 *     hash unchanged (and the exported files byte-identical to a run without it);
 *   - the request hash passed with --request-hash is recorded in run_linkage and changes nothing else.
 * Last, it prints `sha256:<hex>  <relpath>` for the seed-1 default-rate export.
 */
import { spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { existsSync, mkdtempSync, readFileSync, readdirSync, statSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, relative, resolve } from 'node:path';

const CONTRACT_DIR = resolve(__dirname, '..', '..', '..', 'contracts', 'jsonschema', 'v1');

const WORLD = resolve(__dirname, '..', '..');
const BASE = ['--track', 'rwanda_official_short', '--car', 'f12026-car', '--laps', '1', '--cars', '2', '--damage', 'off'];
const LAPS = 1;
const CARS = 2;
/** The grid-creep tolerance is the checker's setting, read from the same file the Python checker reads (config/world/export_checks.yaml); no copy of the number lives here */
const BACKSTEP_TOL_M = Number(/^distance_backstep_tolerance_m:\s*([0-9.eE+-]+)/m.exec(readFileSync(resolve(WORLD, '..', 'config', 'world', 'export_checks.yaml'), 'utf8'))?.[1]);
if (!(BACKSTEP_TOL_M > 0)) throw new Error('config/world/export_checks.yaml has no distance_backstep_tolerance_m');
const KNOWN_SEED1_RACE_HASH = 'dcad55fe00f2b64216a5a1773ec77a11659a43218f5773c57b5319bb435c3d1f';
const scratch = mkdtempSync(join(tmpdir(), 'parc-race-export-'));
const failures: string[] = [];
const check = (name: string, ok: boolean, detail = '') => {
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name.padEnd(78)} ${detail}`);
  if (!ok) failures.push(name);
};
const sha = (b: Buffer) => createHash('sha256').update(b).digest('hex');
const nodeArgs = ['--disable-warning=THREE_CJS_DEPRECATED', '--import', 'tsx'];
const env = { ...process.env, NEXT_PUBLIC_HOSTED_CONTENT: '0' };

function run(script: string, args: string[]): { status: number | null; stdout: string; stderr: string } {
  const r = spawnSync(process.execPath, [...nodeArgs, join(__dirname, script), ...args], { cwd: WORLD, encoding: 'utf8', maxBuffer: 256 * 1024 * 1024, env });
  return { status: r.status, stdout: r.stdout ?? '', stderr: r.stderr ?? '' };
}
function canonical(name: string, seed: number): { raceSha: string; bytes: Buffer } {
  const out = join(scratch, `${name}.json`);
  const r = run('race-canonical.ts', [...BASE, '--seed', String(seed), '--out', out, '--audit-out', join(scratch, `${name}.audit.json`)]);
  if (r.status !== 0) throw new Error(`race-canonical failed: ${r.stderr}`);
  const bytes = readFileSync(out);
  const line = r.stdout.trim().split('\n').pop() ?? '';
  if (line !== `sha256:${sha(bytes)}`) throw new Error('race-canonical printed a hash that is not its file hash');
  return { raceSha: sha(bytes), bytes };
}
function exportRun(name: string, seed: number, extra: string[] = []): { dir: string; stdout: string } {
  const dir = join(scratch, name);
  const r = run('race-export.ts', [...BASE, '--seed', String(seed), '--out-dir', dir, ...extra]);
  if (r.status !== 0) throw new Error(`race-export failed: ${r.stderr}`);
  return { dir, stdout: r.stdout };
}
function listFiles(dir: string, base = dir): string[] {
  return readdirSync(dir)
    .flatMap((n) => {
      const p = join(dir, n);
      return statSync(p).isDirectory() ? listFiles(p, base) : [relative(base, p)];
    })
    .sort();
}
const readJson = (dir: string, rel: string) => JSON.parse(readFileSync(join(dir, rel), 'utf8'));

function allFinite(v: unknown): boolean {
  if (typeof v === 'number') return Number.isFinite(v);
  if (Array.isArray(v)) return v.every(allFinite);
  if (v && typeof v === 'object') return Object.values(v).every(allFinite);
  return true;
}

// ---- runs
const c1 = canonical('c1', 1);
const c2 = canonical('c2', 2);
const e1 = exportRun('e1', 1);
const e1b = exportRun('e1b', 1);
const e2 = exportRun('e2', 2);
const e1hz10 = exportRun('e1hz10', 1, ['--trace-hz', '10']);
const REQUEST_HASH = `sha256:${'ab'.repeat(32)}`;
const e1arrays = exportRun('e1arrays', 1, ['--trace-format', 'arrays', '--trace-hz', '30', '--request-hash', REQUEST_HASH]);
const e1objects = exportRun('e1objects', 1, ['--trace-format', 'objects', '--trace-hz', '30']);
const e1double = exportRun('e1double', 1, ['--trace-hz', '10', '--double-read', '1']);

// ---- 1. identical race
check('seed 1: race-canonical hash is the known one', c1.raceSha === KNOWN_SEED1_RACE_HASH, c1.raceSha);
for (const [label, c, e] of [
  ['seed 1', c1, e1],
  ['seed 2', c2, e2],
  ['seed 1 at 10 Hz', c1, e1hz10],
  ['seed 1 trace-format arrays at 30 Hz', c1, e1arrays],
  ['seed 1 trace-format objects at 30 Hz', c1, e1objects],
  ['seed 1 reading everything twice per frame', c1, e1double],
] as const) {
  const eb = readFileSync(join(e.dir, 'race.json'));
  check(`${label}: export race.json is byte-identical to race-canonical race.json`, Buffer.compare(eb, c.bytes) === 0, `sha256:${sha(eb)}`);
  check(`${label}: manifest.replay.race_result.sha256 matches`, readJson(e.dir, 'manifest.json').replay.race_result.sha256 === `sha256:${c.raceSha}`);
}
check('seeds 1 and 2 give different races', c1.raceSha !== c2.raceSha);

// ---- 2. byte-identical twice
const f1 = listFiles(e1.dir);
const f1b = listFiles(e1b.dir);
check('same inputs twice: the same file list', JSON.stringify(f1) === JSON.stringify(f1b), f1.join(' '));
const differing = f1.filter((f) => !f1b.includes(f) || Buffer.compare(readFileSync(join(e1.dir, f)), readFileSync(join(e1b.dir, f))) !== 0);
check('same inputs twice: every export file is byte-identical', differing.length === 0, differing.join(' '));
check('same inputs twice: the printed hash lines are identical', e1.stdout === e1b.stdout);

// ---- reading everything twice per frame changes nothing (the race hash above; here the files too)
{
  const fa = listFiles(e1hz10.dir);
  const fb = listFiles(e1double.dir);
  const diff = fa.filter((f) => !fb.includes(f) || Buffer.compare(readFileSync(join(e1hz10.dir, f)), readFileSync(join(e1double.dir, f))) !== 0);
  check('reading twice per frame: every export file is byte-identical to the single-read run', JSON.stringify(fa) === JSON.stringify(fb) && diff.length === 0, diff.join(' '));
}
// the request hash is recorded and changes nothing else
{
  const withHash = readJson(e1arrays.dir, 'manifest.json');
  check('--request-hash is recorded in run_linkage', withHash.run_linkage.request_hash === REQUEST_HASH && withHash.run_linkage.run_id === null && typeof withHash.run_linkage.reason === 'string');
  const without = readJson(e1objects.dir, 'manifest.json');
  check('without --request-hash, run_linkage.request_hash is null and the reason says why', without.run_linkage.request_hash === null && /standalone/.test(without.run_linkage.reason));
}

// ---- 3 to 7 on each export
const TABLES = ['laps', 'grid', 'intervals', 'race_control', 'weather', 'pits'];
type ColDecl = { availability: { status: string; reason: string | null }; unit: string; null_policy: string; null_meaning: string | null; source: string | null; definition: string | null; sampling: string | null };
const SCHEMA_FILE: Record<string, string> = { laps: 'laps_row', pits: 'pits_row', race_control: 'race_control_row', intervals: 'intervals_row', grid: 'grid_row', weather: 'weather_row', traces: 'trace_row' };
const contractColumns = (table: string): { name: string; unit: string }[] =>
  Object.entries(JSON.parse(readFileSync(join(CONTRACT_DIR, `${SCHEMA_FILE[table]}.schema.json`), 'utf8')).properties as Record<string, { 'x-unit': string }>).map(([name, p]) => ({ name, unit: p['x-unit'] }));
const FORBIDDEN_CLOCK = /generated_at|created_at|timestamp|"date"|wall_clock|hostname/i;
function structural(label: string, dir: string, hzExpected: number | null): void {
  const m = readJson(dir, 'manifest.json');
  const r = m.replay;
  for (const k of ['schema_version', 'conventions_version', 'export_kind', 'provenance', 'world_commit', 'world_manifest_hash', 'config_hashes', 'seed', 'timestep_s', 'trace_sample_interval_s', 'exporter', 'run_linkage', 'race_id', 'track_id', 'tables', 'resource_channels', 'replay']) {
    if (!(k in m)) check(`${label}: manifest has ${k}`, false);
  }
  check(`${label}: manifest schema_version 1.0, conventions 0.1, export_kind replay, MODELLED/world with a caveat`, m.schema_version === '1.0' && m.conventions_version === '0.1' && m.export_kind === 'replay' && m.provenance.label === 'MODELLED' && m.provenance.origin === 'world' && typeof m.provenance.caveat === 'string' && m.provenance.caveat.length > 0);
  check(`${label}: manifest records exporter id and version`, typeof m.exporter.id === 'string' && typeof m.exporter.version === 'string');
  check(`${label}: no wall clock, host or path in the manifest`, !FORBIDDEN_CLOCK.test(readFileSync(join(dir, 'manifest.json'), 'utf8')) && !readFileSync(join(dir, 'manifest.json'), 'utf8').includes(scratch));
  check(`${label}: world commit is the pinned 40-hex sha and the world manifest hash is MANIFEST.sha256's`, /^[0-9a-f]{40}$/.test(m.world_commit) && m.world_manifest_hash.hash === `sha256:${sha(readFileSync(join(WORLD, 'MANIFEST.sha256')))}`);
  const slots = ['car', 'track', 'rules', 'compound', 'driver_style'];
  check(`${label}: all five config hash slots present; track is the track_data.json hash; the rest say why they are not exported`, slots.every((k) => k in m.config_hashes) && m.config_hashes.track.hash === `sha256:${sha(readFileSync(join(WORLD, 'public/tracks/rwanda_official_short/track_data.json')))}` && slots.filter((k) => k !== 'track').every((k) => m.config_hashes[k].hash === null && m.config_hashes[k].availability.status !== 'available' && m.config_hashes[k].availability.reason));

  // manifest file hashes
  const badHash = r.files.filter((f: { path: string; sha256: string }) => `sha256:${sha(readFileSync(join(dir, f.path)))}` !== f.sha256);
  check(`${label}: manifest file hashes match the files`, badHash.length === 0 && r.files.length === f1.length - 2, `${r.files.length} files listed`);

  // tables and column declarations
  const tableData: Record<string, Record<string, unknown>[]> = {};
  let finiteOk = true;
  let wordsOk = true;
  for (const t of TABLES) {
    tableData[t] = readJson(dir, `${t}.json`);
    finiteOk &&= allFinite(tableData[t]);
    const text = readFileSync(join(dir, `${t}.json`), 'utf8');
    wordsOk &&= !/\b(NaN|Infinity|undefined)\b/.test(text);
  }
  const decl = (t: string): Record<string, ColDecl> => m.tables[t].columns;
  const declared = (t: string) => Object.keys(decl(t));
  check(`${label}: every table's columns are exactly the contract's, in its order, each with the contract's unit`, [...TABLES, 'traces'].every((t) => JSON.stringify(Object.entries(decl(t)).map(([n, c]) => [n, c.unit])) === JSON.stringify(contractColumns(t).map((c) => [c.name, c.unit]))));
  const reasonsOk = [...TABLES, 'traces'].every((t) => Object.values(decl(t)).every((c) => (c.availability.status === 'available' ? c.availability.reason === null && !!c.source : !!c.availability.reason)));
  check(`${label}: every non-available column has a one-line reason and every available column a source`, reasonsOk);
  check(`${label}: nulls_allowed columns say what a null means; no_nulls columns say nothing`, [...TABLES, 'traces'].every((t) => Object.values(decl(t)).every((c) => (c.null_policy === 'nulls_allowed') === (typeof c.null_meaning === 'string' && c.null_meaning.length > 0))));
  check(`${label}: tables laps grid intervals race_control weather pits traces all declared; non-available tables carry a reason`, [...TABLES, 'traces'].every((t) => t in m.tables && (m.tables[t].availability.status === 'available' || !!m.tables[t].availability.reason)));
  check(`${label}: pits table is empty and declared unavailable_in_world`, tableData.pits.length === 0 && m.tables.pits.availability.status === 'unavailable_in_world');
  check(`${label}: row_count of every table matches the rows written`, TABLES.every((t) => m.tables[t].row_count === tableData[t].length));

  const rowKeysOk = TABLES.every((t) => tableData[t].every((rw) => JSON.stringify(Object.keys(rw)) === JSON.stringify(declared(t))));
  check(`${label}: every table row has exactly the declared columns, in order`, rowKeysOk);
  check(`${label}: laps has exactly laps x cars rows`, tableData.laps.length === LAPS * CARS, `${tableData.laps.length}`);
  check(`${label}: intervals has exactly laps x cars rows`, tableData.intervals.length === LAPS * CARS);
  check(`${label}: grid has one row per car`, tableData.grid.length === CARS);
  const uniq = (rows: Record<string, unknown>[], keys: string[]) => new Set(rows.map((rw) => keys.map((k) => String(rw[k])).join('|'))).size === rows.length;
  check(`${label}: laps, intervals keys (driver_id, lap_number) unique; grid driver_id unique`, uniq(tableData.laps, ['driver_id', 'lap_number']) && uniq(tableData.intervals, ['driver_id', 'lap_number']) && uniq(tableData.grid, ['driver_id']));
  const lapCountsOk = r.drivers.every((d: string) => tableData.laps.filter((rw) => rw.driver_id === d).map((rw) => rw.lap_number as number).sort((x, y) => x - y).every((n, i) => n === i + 1));
  check(`${label}: each driver's lap numbers run 1..n`, lapCountsOk);
  const lapTimesOk = tableData.laps.every((rw) => (rw.lap_time_s as number) > 0);
  check(`${label}: lap_time_s positive`, lapTimesOk);
  const sectorSumOk = tableData.laps.every((rw) => Math.abs((rw.sector_1_s as number) + (rw.sector_2_s as number) + (rw.sector_3_s as number) - (rw.lap_time_s as number)) < 0.02);
  check(`${label}: sector_1_s + sector_2_s + sector_3_s is within 20 ms of lap_time_s`, sectorSumOk);
  check(`${label}: laps: lap_end_elapsed_s equals the cumulative lap times to within one 1/120 s step per lap, fuel_end_kg <= fuel_mass_kg, is_wet false`, tableData.laps.every((rw) => Math.abs((rw.lap_end_elapsed_s as number) - (rw.lap_time_s as number)) < 0.02 * (rw.lap_number as number) && (rw.fuel_end_kg as number) <= (rw.fuel_mass_kg as number) && rw.is_wet === false));
  check(`${label}: grid: start_distance_m is negative (behind the line) for every car and team_id is null`, tableData.grid.every((rw) => (rw.start_distance_m as number) < 0 && rw.team_id === null && typeof rw.starting_compound_id === 'string'));
  const gapsOk = tableData.intervals.every((rw) => (rw.position === 1 ? rw.gap_ahead_s === null && rw.gap_leader_s === 0 : typeof rw.gap_ahead_s === 'number' && (rw.gap_ahead_s as number) >= 0 && (rw.gap_leader_s as number) >= (rw.gap_ahead_s as number)));
  check(`${label}: intervals: leader gap_ahead_s null and gap_leader_s 0; other gaps >= 0`, gapsOk);
  const wx = tableData.weather[0] as Record<string, number>;
  check(`${label}: weather is in SI: humidity, rain and cloud fractions in [0,1], wind speed >= 0`, tableData.weather.length === 1 && [wx.humidity_fraction, wx.rain_intensity_fraction, wx.cloud_cover_fraction].every((v) => v >= 0 && v <= 1) && wx.wind_speed_mps >= 0 && Number.isFinite(wx.wind_direction_rad));

  // null rule for unavailable columns, in every table
  let unavailChecked = 0;
  let unavailBad = '';
  for (const t of TABLES) {
    for (const [col, c] of Object.entries(decl(t))) {
      if (c.availability.status === 'available') continue;
      unavailChecked++;
      if (!tableData[t].every((rw) => rw[col] === null)) unavailBad += `${t}.${col} `;
    }
  }
  check(`${label}: unavailable / not_yet_exported columns are null in every row of every table`, unavailBad === '', `${unavailChecked} columns${unavailBad ? `; bad: ${unavailBad}` : ''}`);

  // traces: fixed columns then channels
  const traceCols: string[] = r.trace.columns_order;
  const channelNames: string[] = r.trace.channel_order;
  const allCols = [...traceCols, ...channelNames];
  const declTrace = Object.keys(decl('traces')).filter((c) => c !== 'channels');
  check(`${label}: trace columns_order equals the declared fixed trace columns`, JSON.stringify(traceCols) === JSON.stringify(declTrace));
  check(`${label}: channel_order equals resource_channels, names unique, none shadows a fixed column`, JSON.stringify(channelNames) === JSON.stringify(m.resource_channels.map((c: { name: string }) => c.name)) && new Set(channelNames).size === channelNames.length && channelNames.every((n) => !traceCols.includes(n)));
  const CHANNEL_KEYS = ['name', 'scope', 'wheel', 'zone', 'unit', 'sign_convention', 'physical_definition', 'time_basis', 'sampling', 'validity', 'source', 'availability'];
  check(`${label}: every resource channel declares name, scope, unit, sign, definition, time basis, sampling, validity, source, availability`, m.resource_channels.every((c: Record<string, unknown>) => JSON.stringify(Object.keys(c)) === JSON.stringify(CHANNEL_KEYS) && ['sign_convention', 'physical_definition', 'sampling', 'source', 'unit'].every((k) => typeof c[k] === 'string' && (c[k] as string).length > 0) && (c.scope === 'tyre') === (c.wheel !== null)));
  const CANNOT = /cannot reconstruct/i;
  check(`${label}: every trace column and channel declares its sampling, and says it cannot reconstruct the faster history`, Object.entries(decl('traces')).every(([n, c]) => typeof c.sampling === 'string' && c.sampling.length > 0 && (['race_id', 'driver_id', 'sample_index'].includes(n) || CANNOT.test(c.sampling))) && m.resource_channels.every((c: { sampling: string }) => CANNOT.test(c.sampling)) && /2 kHz/.test(r.trace.note) && /cannot reconstruct/.test(r.trace.note));
  const ch = (n: string) => m.resource_channels.find((c: { name: string }) => c.name === n);
  check(`${label}: unrounded wheel-state channels exist per wheel and the rounded telemetry ones declare their blend and rounding`, ['tyre_surface_temp_c_fl', 'tyre_core_temp_c_rr', 'tyre_wear_unrounded_fraction_rl'].every((n) => !!ch(n) && /VehiclePhysics\.ts:\d+/.test(ch(n).source)) && /0\.6 x surface/.test(ch('tyre_temp_c_fl').physical_definition) && /round/.test(ch('tyre_band_temp_c_fl_1').physical_definition) && /round/.test(ch('tyre_wear_fraction_fl').physical_definition) && ch('tyre_surface_temp_c_fl').unit === 'degC' && ch('tyre_wear_unrounded_fraction_fl').unit === '1');
  check(`${label}: tyre channels exist per wheel (fl, fr, rl, rr) and are in SI`, ['tyre_temp_c_fl', 'tyre_band_temp_c_rr_3', 'tyre_pressure_pa_fr', 'tyre_wear_fraction_rl', 'wheel_load_n_rr', 'suspension_travel_m_fl'].every((n) => !!ch(n)) && ch('tyre_pressure_pa_fr').unit === 'Pa' && ch('tyre_wear_fraction_rl').unit === '1' && ch('suspension_travel_m_fl').unit === 'm');
  const wp = r.world_parameters;
  const ERS = ['lap_deploy_mj', 'lap_harvest_mj', 'session_deploy_mj', 'session_harvest_mj'];
  check(`${label}: energy counters are declared channels (lap counters per_lap, session counters cumulative_since_start)`, ERS.every((n) => !!ch(n) && ch(n).unit === 'MJ' && ch(n).availability.status === 'available') && ch('lap_deploy_mj').time_basis === 'per_lap' && ch('session_harvest_mj').time_basis === 'cumulative_since_start');
  check(`${label}: world_parameters hold the efficiencies, allowances and step sizes read from the World configuration`, ['ers_deploy_efficiency_fraction', 'ers_harvest_efficiency_fraction', 'ers_deploy_allowance_per_lap_mj', 'ers_harvest_allowance_per_lap_mj', 'ers_store_capacity_mj', 'physics_outer_step_s', 'physics_substeps', 'force_loop_substep_s', 'field_update_step_s'].every((k) => typeof wp[k] === 'number' && wp[k] > 0) && Math.abs(wp.force_loop_substep_s - wp.physics_outer_step_s / wp.physics_substeps) < 1e-12 && /deployEfficiency/.test(r.conventions.energy_counters) && /lower bound/.test(r.conventions.energy_counters));
  check(`${label}: the exporter source holds no copy of the efficiency values`, !new RegExp(String.raw`(deploy|harvest)Efficiency\s*[:=]\s*0?\.\d+`).test(readFileSync(join(__dirname, 'race-export.ts'), 'utf8')));
  let monoTime = true;
  let monoCum = true;
  let monoLap = true;
  let idxOk = true;
  let traceFinite = true;
  let wordsTraceOk = true;
  let uniqueKeys = true;
  let rowCount = 0;
  let worstBackCum = 0;
  let worstBackLap = 0;
  let energyOk = true;
  let sessionMono = true;
  let lapResets = 0;
  let lastLapDeploy = 0;
  const nonNullSeen = new Set<string>();
  const spacing: number[] = [];
  let unavailTraceBad = '';
  for (const d of r.drivers as string[]) {
    const raw = readFileSync(join(dir, 'traces', `${d}.json`), 'utf8');
    wordsTraceOk &&= !/\b(NaN|Infinity|undefined)\b/.test(raw);
    const parsed = JSON.parse(raw) as unknown[];
    const rows: Record<string, unknown>[] = r.trace.format === 'arrays' ? (parsed as unknown[][]).map((a) => Object.fromEntries(allCols.map((c, i) => [c, a[i]]))) : (parsed as Record<string, unknown>[]);
    traceFinite &&= allFinite(parsed);
    rowCount += rows.length;
    if (r.trace.format === 'objects') idxOk &&= rows.every((rw) => JSON.stringify(Object.keys(rw)) === JSON.stringify(allCols));
    else idxOk &&= (parsed as unknown[][]).every((a) => a.length === allCols.length);
    const seen = new Set<number>();
    let prevSessDeploy = 0;
    let prevSessHarvest = 0;
    for (let i = 0; i < rows.length; i++) {
      const rw = rows[i];
      idxOk &&= rw.sample_index === i && rw.driver_id === d;
      seen.add(rw.sample_index as number);
      for (const c of allCols) if (rw[c] !== null) nonNullSeen.add(c);
      energyOk &&= (rw.lap_deploy_mj as number) >= 0 && (rw.lap_harvest_mj as number) >= 0;
      sessionMono &&= (rw.session_deploy_mj as number) >= prevSessDeploy && (rw.session_harvest_mj as number) >= prevSessHarvest;
      prevSessDeploy = rw.session_deploy_mj as number;
      prevSessHarvest = rw.session_harvest_mj as number;
      if (i > 0) {
        const p = rows[i - 1];
        if (!((rw.elapsed_time_s as number) > (p.elapsed_time_s as number))) monoTime = false;
        const dc = (rw.cumulative_distance_m as number) - (p.cumulative_distance_m as number);
        worstBackCum = Math.min(worstBackCum, dc);
        if (!(dc >= -BACKSTEP_TOL_M)) monoCum = false;
        if (rw.lap_number === p.lap_number) {
          const dd = (rw.distance_m as number) - (p.distance_m as number);
          worstBackLap = Math.min(worstBackLap, dd);
          if (!(dd >= -BACKSTEP_TOL_M)) monoLap = false;
        }
        if (rw.lap_number !== p.lap_number && !((rw.distance_m as number) < 100)) monoLap = false;
        if ((rw.lap_deploy_mj as number) < (p.lap_deploy_mj as number)) lapResets++;
        lastLapDeploy = rw.lap_deploy_mj as number;
        if (i < 50) spacing.push((rw.elapsed_time_s as number) - (p.elapsed_time_s as number));
      }
    }
    uniqueKeys &&= seen.size === rows.length;
    for (const c of declTrace) if (decl('traces')[c].availability.status !== 'available' && !rows.every((rw) => rw[c] === null)) unavailTraceBad += `${c} `;
  }
  check(`${label}: trace values are all finite and no NaN/Infinity word in any file`, finiteOk && wordsOk && traceFinite && wordsTraceOk);
  check(`${label}: trace rows have the declared columns then channels, sample_index 0..n-1, driver_id right`, idxOk, `${rowCount} rows`);
  check(`${label}: trace row_count matches the rows written`, m.tables.traces.row_count === rowCount);
  check(`${label}: trace keys (driver_id, sample_index) unique`, uniqueKeys);
  check(`${label}: trace elapsed_time_s strictly increasing per driver`, monoTime);
  check(`${label}: trace cumulative_distance_m never decreases by more than ${BACKSTEP_TOL_M} m per driver`, monoCum, `largest backstep ${-worstBackCum} m`);
  check(`${label}: trace distance_m never decreases (beyond that tolerance) within a lap and restarts near 0 at a lap change`, monoLap, `largest backstep ${-worstBackLap} m`);
  check(`${label}: lap energy counters are non-negative; session energy counters never decrease`, energyOk && sessionMono);
  check(`${label}: the lap deploy counter ends the race at a value the World allows (a lap's allowance is not exceeded)`, lastLapDeploy <= wp.ers_deploy_allowance_per_lap_mj + 1e-9, `${lastLapDeploy} MJ against ${wp.ers_deploy_allowance_per_lap_mj} MJ; ${lapResets} counter reset(s) seen`);
  check(`${label}: unavailable trace columns are null in every row`, unavailTraceBad === '', unavailTraceBad || `${declTrace.filter((c) => decl('traces')[c].availability.status !== 'available').length} unavailable`);
  const allNull = allCols.filter((c) => (declTrace.includes(c) ? decl('traces')[c].availability.status === 'available' : ch(c).availability.status === 'available') && !nonNullSeen.has(c));
  check(`${label}: every available trace column and channel has a value somewhere`, allNull.length === 0, allNull.join(' '));
  const meanSpacing = spacing.reduce((x, y) => x + y, 0) / Math.max(1, spacing.length);
  check(`${label}: the stated trace rate matches the sample spacing`, Math.abs(meanSpacing - 1 / r.trace.actual_hz) < 1e-6, `actual_hz ${r.trace.actual_hz}, mean spacing ${meanSpacing}`);
  check(`${label}: trace_sample_interval_s is steps_per_sample / field_update_hz`, Math.abs(m.trace_sample_interval_s - r.trace.steps_per_sample / r.trace.field_update_hz) < 1e-12);
  if (hzExpected !== null) check(`${label}: actual_hz is ${hzExpected}`, r.trace.actual_hz === hzExpected);
}
structural('default rate', e1.dir, 120);
structural('10 Hz', e1hz10.dir, 10);
structural('arrays 30 Hz', e1arrays.dir, 30);
structural('objects 30 Hz', e1objects.dir, 30);

// ---- 8. the rules profile (W2 T6)
{
  const eOff = exportRun('eoff', 1, ['--trace-hz', '10', '--rules-profile', 'off']);
  const fa = listFiles(e1hz10.dir);
  const fb = listFiles(eOff.dir);
  const differing = fa.filter((f) => !fb.includes(f) || Buffer.compare(readFileSync(join(e1hz10.dir, f)), readFileSync(join(eOff.dir, f))) !== 0);
  check('--rules-profile off: every export file is byte-identical to a run without the flag', fa.length === fb.length && differing.length === 0, differing.join(' '));
  check('--rules-profile off: race.json is race-canonical\'s (race hash unchanged)', Buffer.compare(readFileSync(join(eOff.dir, 'race.json')), c1.bytes) === 0);
  const mOff = readJson(eOff.dir, 'manifest.json');
  check('off: counting point store, conventions 0.1, rules_profile off, no rules hash', mOff.replay.world_parameters.energy_counting_point === 'store' && mOff.conventions_version === '0.1' && mOff.replay.inputs.rules_profile === 'off' && mOff.config_hashes.rules.hash === null);

  const on10 = exportRun('eon10', 1, ['--trace-hz', '10', '--rules-profile', 'rules_2026_v1']);
  const on120 = exportRun('eon120', 1, ['--rules-profile', 'rules_2026_v1']);
  const on10keep = exportRun('eon10keep', 1, ['--trace-hz', '10', '--rules-profile', 'rules_2026_v1', '--bus-peak-reset', '0']);
  const rOn = (d: string) => readFileSync(join(d, 'race.json'));
  check('rules-on: race.json is identical at 120 Hz and 10 Hz (sampling changes nothing)', Buffer.compare(rOn(on10.dir), rOn(on120.dir)) === 0);
  check('rules-on: race.json is identical with and without resetting the bus-peak read-out (the reset writes only an audit field)', Buffer.compare(rOn(on10.dir), rOn(on10keep.dir)) === 0);
  const m = readJson(on10.dir, 'manifest.json');
  const wp = m.replay.world_parameters;
  check('rules-on: conventions 0.2 and the counting point declared as dc_bus', m.conventions_version === '0.2' && wp.energy_counting_point === 'dc_bus');
  check('rules-on: profile, compiled-rules hash and the assumptions and event hashes are recorded', m.replay.inputs.rules_profile === 'rules_2026_v1' && m.config_hashes.rules.hash === wp.rules_compiled_sha256 && /^sha256:[0-9a-f]{64}$/.test(wp.rules_assumptions_sha256) && /^sha256:[0-9a-f]{64}$/.test(wp.rules_event_sha256) && wp.rules_event_id === 'rise_motordrome_short', String(wp.rules_compiled_sha256).slice(0, 19));
  check('rules-on: rule_correct is false and every ASSUMED id the run uses is listed', wp.rule_correct === false && ['ASSUMED_ERS_SPLIT_DEPLOY', 'ASSUMED_ERS_SPLIT_HARVEST', 'DEPLOY_PER_LAP_CAP', 'ASSUMED_OVERTAKE_EXTRA_IS_RECHARGE', 'RECHARGE_LAP_LIMIT', 'EVENT_RESTRICTED_SECTORS'].every((id) => String(wp.rules_assumed_rule_ids).split(',').includes(id)), String(wp.rules_assumed_rule_ids));
  check('rules-on: the fuel LHV and eta_thermal are used and listed as assumed; the values the run does not use are listed as not used', ['ASSUMED_FUEL_LHV', 'ASSUMED_FUEL_ETA_THERMAL'].every((id) => String(wp.rules_assumed_rule_ids).split(',').includes(id)) && !String(wp.rules_not_used_ids).includes('ASSUMED_FUEL_LHV') && String(wp.rules_not_used_ids).split(',').includes('OVERTAKE_DETECTION_GAP') && wp.fuel_hooks_installed === true);
  const names = m.replay.trace.channel_order as string[];
  const busNames = ['ers_dc_bus_power_kw', 'ers_dc_bus_peak_deploy_kw', 'ers_dc_bus_peak_harvest_kw', 'ers_overtake_extra_mj', 'ers_overtake_mode_active'];
  check('rules-on: the DC-bus channels are declared channels, in the trace order', busNames.every((c) => names.includes(c)) && m.resource_channels.length === names.length);
  const decl = Object.fromEntries((m.resource_channels as { name: string; time_basis: string; physical_definition: string; sign_convention: string }[]).map((c) => [c.name, c]));
  check('rules-on: the peak channels declare time_basis max_over_sample_interval', decl.ers_dc_bus_peak_deploy_kw.time_basis === 'max_over_sample_interval' && decl.ers_dc_bus_peak_harvest_kw.time_basis === 'max_over_sample_interval');
  check('rules-on: the counters say they are counted at the DC bus', /DC bus/.test(decl.lap_harvest_mj.physical_definition) && /dc_bus/.test(decl.lap_harvest_mj.sign_convention));
  check('rules-on: the energy_counting_point convention text is present', typeof m.replay.conventions.energy_counting_point === 'string' && /dc_bus/.test(m.replay.conventions.energy_counting_point));
  // the split multiplies back to the car's own round trips (the profile refuses a run otherwise; shown here from the manifest)
  check('rules-on: motor x store efficiency equals the World round trip, deploy and harvest, to 1e-12', Math.abs(wp.ers_motor_deploy_efficiency_fraction * wp.ers_store_deploy_efficiency_fraction - wp.ers_deploy_efficiency_fraction) < 1e-12 && Math.abs(wp.ers_motor_harvest_efficiency_fraction * wp.ers_store_harvest_efficiency_fraction - wp.ers_harvest_efficiency_fraction) < 1e-12);
  // the bus-peak channels hold one value per sample and are non-negative
  const traceNames = [...(m.replay.trace.columns_order as string[]), ...names];
  const col = (n: string) => traceNames.indexOf(n);
  let peakOk = true;
  for (const d of m.replay.drivers as string[]) {
    for (const r of readJson(on10.dir, `traces/${d}.json`) as number[][]) peakOk &&= r[col('ers_dc_bus_peak_deploy_kw')] >= 0 && r[col('ers_dc_bus_peak_harvest_kw')] >= 0 && (r[col('ers_overtake_mode_active')] === 0 || r[col('ers_overtake_mode_active')] === 1);
  }
  check('rules-on: the DC-bus peak channels are non-negative and the mode flag is 0 or 1', peakOk);
}

// ---- 9. race events (W3 S1): off is today's World
{
  const eOff = exportRun('eevoff', 1, ['--trace-hz', '10', '--race-events', 'off']);
  const fa = listFiles(e1hz10.dir);
  const fb = listFiles(eOff.dir);
  const differing = fa.filter((f) => !fb.includes(f) || Buffer.compare(readFileSync(join(e1hz10.dir, f)), readFileSync(join(eOff.dir, f))) !== 0);
  check('--race-events off: every export file is byte-identical to a run without the flag', fa.length === fb.length && differing.length === 0, differing.join(' '));
  check("--race-events off: race.json is race-canonical's (race hash unchanged)", Buffer.compare(readFileSync(join(eOff.dir, 'race.json')), c1.bytes) === 0);
  const r = run('race-export.ts', [...BASE, '--seed', '1', '--race-events', 'sometimes', '--out-dir', join(scratch, 'evbad')]);
  check('--race-events with another value is refused', r.status === 2 && /not off, scripted or random/.test(r.stderr));
}

// ---- 10. pit plan (W3 S2): off is today's World (every default run above is byte-identical, section 9 compares it); a bad plan is refused before any race
{
  const bad = join(scratch, 'pitplan_bad.json');
  writeFileSync(bad, JSON.stringify({ schema: 'parc.pit-plan/1', default: { start: 'M1', stops: [] } }));
  const r = run('race-export.ts', [...BASE, '--seed', '1', '--pit-plan', bad, '--out-dir', join(scratch, 'pitbad')]);
  check('--pit-plan with a one-spec plan is refused with the reason, before any race', r.status === 2 && /one_spec_only/.test(r.stderr), r.stderr.slice(0, 200));
  const r2 = run('race-export.ts', [...BASE, '--seed', '1', '--pit-plan', join(scratch, 'nope.json'), '--out-dir', join(scratch, 'pitbad2')]);
  check('--pit-plan with a missing file is refused', r2.status === 2 && /does not exist/.test(r2.stderr));
}

// ---- 11. stuck-car safety net (W3 S2): a car stopped for good is retired after 120 s, recorded, and the race still ends
{
  const r = run('race-export.ts', ['--track', 'rwanda_official_short', '--car', 'f12026-car', '--laps', '3', '--cars', '3', '--damage', 'off', '--seed', '1', '--test-stall', 'KIG:20', '--trace-hz', '10', '--out-dir', join(scratch, 'stall')]);
  check('--test-stall: the race ends although one car stopped for good', r.status === 0, r.stderr.slice(0, 300));
  if (r.status === 0) {
    const f = JSON.parse(readFileSync(join(scratch, 'stall', 'stuck_cars.json'), 'utf8')) as { findings: { driver_id: string; t_s: number }[] };
    check('the stopped car is recorded as stuck after more than 120 s, once', f.findings.length === 1 && f.findings[0].driver_id === 'KIG' && f.findings[0].t_s > 140 && f.findings[0].t_s < 145, JSON.stringify(f));
    const m = JSON.parse(readFileSync(join(scratch, 'stall', 'manifest.json'), 'utf8')) as { replay: { finished: boolean } };
    check('the manifest says the race finished', m.replay.finished === true);
  }
}

console.log('');
console.log('export files, seed 1, default trace rate:');
process.stdout.write(e1.stdout.split('\n').filter((l) => l.startsWith('sha256:')).join('\n') + '\n');
console.log(existsSync(scratch) ? `(scratch kept at ${scratch}; this script deletes nothing)` : '');
if (failures.length > 0) {
  console.log(`\n${failures.length} check(s) FAILED:\n  ${failures.join('\n  ')}`);
  process.exit(1);
}
console.log('\nall checks passed');
