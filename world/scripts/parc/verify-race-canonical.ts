/**
 * Parc Fermé: the canonical headless race is reproducible, and its file carries no wall time.
 *
 *   node --disable-warning=THREE_CJS_DEPRECATED --import tsx scripts/parc/verify-race-canonical.ts
 *
 * Runs scripts/parc/race-canonical.ts as a child process (as a user would), twice with identical arguments and once
 * with another seed, and checks:
 *   - the two files are byte-identical and the `sha256:` line each run prints is the hash of the file bytes;
 *   - another seed gives another hash (if it ever does not, that is a finding, not something to force);
 *   - no key of the JSON looks like a clock, a host or a path (race-time fields are named lap_times_ms, race_time_s
 *     and so on so that none of them trips the pattern), and no value or byte carries this machine's host name, home
 *     directory, working directory or output path;
 *   - the file parses and re-serialises (keys sorted, no whitespace) to the same bytes, by a second implementation
 *     of canonical form that does not share code with race-canonical;
 *   - the race gives the same bytes under two other Math.random streams and with the settle memo off (the sources the
 *     audit calls harmless are shown to be);
 *   - the entropy probe's counts are in the separate audit file (--audit-out), never in the race JSON, which holds only
 *     simulation inputs and results; the audit file is canonical, reproducible and printed as `audit-sha256:` before the
 *     final `sha256:` line;
 *   - bad arguments are refused;
 *   - determinism-audit.json is well formed, and every file:line it cites says what the entry claims;
 *   - race-canonical still drives the same loop as race-headless.ts (a drift guard on the glue it must copy).
 *
 * Not named scripts/verify-*.ts on purpose: that would change the suite list of `npm run verify`.
 */
import { spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { existsSync, mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { homedir, hostname, tmpdir } from 'node:os';
import { join, resolve } from 'node:path';

const startedAt = Date.now();
const failures: string[] = [];
const check = (name: string, ok: boolean, detail = '') => {
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name.padEnd(70)} ${detail}`);
  if (!ok) failures.push(name);
};

const WORLD = resolve(__dirname, '..', '..');
const RACE_CANONICAL = join(__dirname, 'race-canonical.ts');
const AUDIT = join(__dirname, 'determinism-audit.json');
const BASE_ARGS = ['--track', 'rwanda_official_short', '--car', 'f12026-car', '--laps', '1', '--cars', '2', '--damage', 'off'];

const scratch = mkdtempSync(join(tmpdir(), 'parc-race-canonical-'));

interface Run {
  status: number | null;
  stdout: string;
  stderr: string;
  out: string;
  auditOut: string;
  bytes: Buffer | null;
  auditBytes: Buffer | null;
  lastLine: string;
  /** The line before the last one: audit-sha256:<hex> */
  auditLine: string;
  fileHash: string | null;
  auditHash: string | null;
}

function runCanonical(name: string, seed: number | null, extra: string[] = [], env: Record<string, string> = {}): Run {
  const out = join(scratch, `${name}.json`);
  const auditOut = join(scratch, `${name}.audit.json`);
  const args = [...BASE_ARGS, ...(seed === null ? [] : ['--seed', String(seed)]), '--out', out, '--audit-out', auditOut, ...extra];
  const r = spawnSync(process.execPath, ['--disable-warning=THREE_CJS_DEPRECATED', '--import', 'tsx', RACE_CANONICAL, ...args], {
    cwd: WORLD,
    encoding: 'utf8',
    maxBuffer: 64 * 1024 * 1024,
    // Never let a hosted-content switch change a run (the World must not fetch it)
    env: { ...process.env, NEXT_PUBLIC_HOSTED_CONTENT: '0', ...env },
  });
  const stdout = r.stdout ?? '';
  const lines = stdout.split('\n').filter((l) => l.length > 0);
  const bytes = existsSync(out) ? readFileSync(out) : null;
  const auditBytes = existsSync(auditOut) ? readFileSync(auditOut) : null;
  return {
    status: r.status,
    stdout,
    stderr: r.stderr ?? '',
    out,
    auditOut,
    bytes,
    auditBytes,
    lastLine: lines[lines.length - 1] ?? '',
    auditLine: lines[lines.length - 2] ?? '',
    fileHash: bytes ? createHash('sha256').update(bytes).digest('hex') : null,
    auditHash: auditBytes ? createHash('sha256').update(auditBytes).digest('hex') : null,
  };
}

/** A second implementation of canonical form: sorted keys, no whitespace, numbers as JS prints them */
function canon(v: unknown): string {
  if (Array.isArray(v)) return `[${v.map(canon).join(',')}]`;
  if (v !== null && typeof v === 'object') {
    const o = v as Record<string, unknown>;
    return `{${Object.keys(o)
      .sort()
      .map((k) => `${JSON.stringify(k)}:${canon(o[k])}`)
      .join(',')}}`;
  }
  return JSON.stringify(v);
}

function allKeys(v: unknown, prefix = '', out: string[] = []): string[] {
  if (Array.isArray(v)) v.forEach((x, i) => allKeys(x, `${prefix}[${i}]`, out));
  else if (v !== null && typeof v === 'object') {
    for (const [k, x] of Object.entries(v as Record<string, unknown>)) {
      out.push(prefix ? `${prefix}.${k}` : k);
      allKeys(x, prefix ? `${prefix}.${k}` : k, out);
    }
  }
  return out;
}

function allStrings(v: unknown, out: string[] = []): string[] {
  if (typeof v === 'string') out.push(v);
  else if (Array.isArray(v)) v.forEach((x) => allStrings(x, out));
  else if (v !== null && typeof v === 'object') Object.values(v as Record<string, unknown>).forEach((x) => allStrings(x, out));
  return out;
}

try {
  // ---- Argument handling (fast; nothing is simulated)
  {
    const bad = spawnSync(process.execPath, ['--disable-warning=THREE_CJS_DEPRECATED', '--import', 'tsx', RACE_CANONICAL, '--out', join(scratch, 'x.json'), '--audit-out', join(scratch, 'x.audit.json'), '--learning'], {
      cwd: WORLD,
      encoding: 'utf8',
    });
    check('an unknown flag (learning cannot be switched on) is refused', bad.status === 2, `exit ${bad.status}`);
    const noOut = spawnSync(process.execPath, ['--disable-warning=THREE_CJS_DEPRECATED', '--import', 'tsx', RACE_CANONICAL, '--seed', '1', '--audit-out', join(scratch, 'w.audit.json')], {
      cwd: WORLD,
      encoding: 'utf8',
    });
    check('a missing --out is refused', noOut.status === 2, `exit ${noOut.status}`);
    const noAudit = spawnSync(process.execPath, ['--disable-warning=THREE_CJS_DEPRECATED', '--import', 'tsx', RACE_CANONICAL, '--out', join(scratch, 'z.json')], {
      cwd: WORLD,
      encoding: 'utf8',
    });
    check('a missing --audit-out is refused', noAudit.status === 2, `exit ${noAudit.status}`);
    const same = join(scratch, 'same.json');
    const samePath = spawnSync(process.execPath, ['--disable-warning=THREE_CJS_DEPRECATED', '--import', 'tsx', RACE_CANONICAL, '--out', same, '--audit-out', same], {
      cwd: WORLD,
      encoding: 'utf8',
    });
    check('--out and --audit-out naming one file are refused', samePath.status === 2, `exit ${samePath.status}`);
    const badTrack = spawnSync(process.execPath, ['--disable-warning=THREE_CJS_DEPRECATED', '--import', 'tsx', RACE_CANONICAL, '--track', '../../etc', '--out', join(scratch, 'y.json'), '--audit-out', join(scratch, 'y.audit.json')], {
      cwd: WORLD,
      encoding: 'utf8',
    });
    check('a track id that is not a plain id is refused', badTrack.status === 2, `exit ${badTrack.status}`);
  }

  // ---- The same arguments twice
  const a1 = runCanonical('seed1-a', 1);
  const a2 = runCanonical('seed1-b', 1);
  check('race-canonical exits 0 (run 1)', a1.status === 0, `exit ${a1.status}${a1.status === 0 ? '' : ` ${(a1.stderr || a1.stdout).trim().split('\n').slice(-3).join(' | ')}`}`);
  check('race-canonical exits 0 (run 2)', a2.status === 0, `exit ${a2.status}`);
  check('both runs wrote a file', a1.bytes !== null && a2.bytes !== null);
  check('the last stdout line is sha256:<hex of the file bytes> (run 1)', a1.fileHash !== null && a1.lastLine === `sha256:${a1.fileHash}`, a1.lastLine);
  check('the last stdout line is sha256:<hex of the file bytes> (run 2)', a2.fileHash !== null && a2.lastLine === `sha256:${a2.fileHash}`, a2.lastLine);
  check('the line before the last is audit-sha256:<hex of the audit file bytes> (run 1)', a1.auditHash !== null && a1.auditLine === `audit-sha256:${a1.auditHash}`, a1.auditLine);
  check('the audit file is reproducible: same arguments give the same audit hash', a1.auditHash !== null && a1.auditHash === a2.auditHash, `${a1.auditHash}`);
  check('same arguments give the same hash', a1.fileHash !== null && a1.fileHash === a2.fileHash, `${a1.fileHash} / ${a2.fileHash}`);
  check('same arguments give byte-identical files', a1.bytes !== null && a2.bytes !== null && a1.bytes.equals(a2.bytes));

  // ---- Sources the audit calls harmless are shown to be: another Math.random stream, and no settle reuse
  // (verify-uuid-independence.ts widens the Math.random case to more seeds, a second track and 12 cars)
  const r1 = runCanonical('random-77', 1, [], { PARC_PROBE_RANDOM: '77' });
  const m1 = runCanonical('memo-off', 1, [], { PARC_PROBE_SETTLE_MEMO: 'off' });
  check('a different Math.random stream (three.js uuids) gives the same hash', r1.fileHash !== null && r1.fileHash === a1.fileHash, `${r1.fileHash}`);
  check('a different Math.random stream gives the same audit hash too', r1.auditHash !== null && r1.auditHash === a1.auditHash, `${r1.auditHash}`);
  check('the settle memo switched off gives the same hash', m1.fileHash !== null && m1.fileHash === a1.fileHash, `${m1.fileHash}`);

  // ---- Another seed
  const b = runCanonical('seed2', 2);
  check('race-canonical exits 0 (seed 2)', b.status === 0, `exit ${b.status}`);
  check('seed 2 gives a different hash', b.fileHash !== null && a1.fileHash !== null && b.fileHash !== a1.fileHash, `${b.fileHash}`);

  // ---- The content
  if (a1.bytes) {
    const text = a1.bytes.toString('utf8');
    let doc: any = null;
    try {
      doc = JSON.parse(text);
    } catch (e) {
      check('the file parses as JSON', false, String(e));
    }
    if (doc) {
      check('the file parses as JSON', true);
      check('re-serialising in canonical form gives the same bytes', canon(doc) === text);
      check('no whitespace outside strings (no newline, no tab, no indentation)', !/[\n\r\t]/.test(text) && !/[,:\]}] /.test(text.replace(/"(?:[^"\\]|\\.)*"/g, '""')));

      const keyPattern = /time_utc|timestamp|wall|date|host|path/i;
      // Race-time fields: names chosen so none of them matches the pattern (listed to make that explicit)
      const raceTimeFields = new Set(['lap_times_ms', 'race_time_s', 'sim_end_time_s', 'best_lap_ms', 'penalty_s']);
      const bad = allKeys(doc).filter((k) => keyPattern.test(k.split('.').pop() as string) && !raceTimeFields.has(k.split('.').pop() as string));
      check('no key looks like a clock, host or path', bad.length === 0, bad.slice(0, 5).join(', '));
      check('the race-time fields exist', ['lap_times_ms', 'race_time_s'].every((f) => allKeys(doc).some((k) => k.endsWith(`.${f}`) || k === f)));

      const machine = [hostname(), homedir(), process.cwd(), WORLD, scratch].filter((s) => s.length > 3);
      const leaked = machine.filter((m) => text.includes(m));
      check('no host name, home directory, working directory or output path in the bytes', leaked.length === 0, leaked.join(', '));
      const iso = allStrings(doc).filter((s) => /\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}/.test(s));
      check('no timestamp-shaped string value', iso.length === 0, iso.slice(0, 3).join(', '));

      const upstream = JSON.parse(readFileSync(join(WORLD, 'UPSTREAM.json'), 'utf8'));
      check('schema_version is present', typeof doc.schema_version === 'string' && doc.schema_version.length > 0, String(doc.schema_version));
      check('world_commit is the pinned LibreCorsa sha of UPSTREAM.json', doc.world_commit === upstream.pinned_sha, String(doc.world_commit));
      const inp = doc.inputs ?? {};
      check(
        'inputs record track, car, laps, cars, seed, damage, learning=false and the tuning id',
        inp.track === 'rwanda_official_short' &&
          inp.car === 'f12026-car' &&
          inp.laps === 1 &&
          inp.cars === 2 &&
          inp.seed === 1 &&
          inp.damage === 'off' &&
          inp.learning === false &&
          Array.isArray(inp.tuning_id) &&
          inp.tuning_id.length > 0,
        JSON.stringify(inp.tuning_id)
      );
      const cars: any[] = Array.isArray(doc.cars) ? doc.cars : [];
      check('one result per car, two cars', cars.length === 2, `${cars.length}`);
      check(
        'final_order lists every car once, by position',
        Array.isArray(doc.final_order) &&
          doc.final_order.length === cars.length &&
          new Set(doc.final_order).size === cars.length &&
          doc.final_order.every((code: string, i: number) => cars.find((c) => c.code === code)?.position === i + 1),
        JSON.stringify(doc.final_order)
      );
      check(
        'each car has lap times, a total time and its incident counters',
        cars.length > 0 &&
          cars.every(
            (c) =>
              Array.isArray(c.lap_times_ms) &&
              c.lap_times_ms.length >= 1 &&
              c.lap_times_ms.every((x: unknown) => typeof x === 'number' && Number.isFinite(x) && x > 0) &&
              typeof c.race_time_s === 'number' &&
              Number.isFinite(c.race_time_s) &&
              ['off_tracks', 'barrier_hits', 'stuck_recoveries', 'contacts', 'mistakes', 'spins', 'marshal_recoveries', 'passes'].every(
                (k) => typeof c.incidents?.[k] === 'number'
              )
          )
      );
      check(
        'each car has an end-of-race state (lap position, speed, tyres, fuel, energy)',
        cars.length > 0 &&
          cars.every((c) => {
            const e = c.end_state ?? {};
            return (
              Number.isFinite(e.lap_position_m) &&
              Number.isFinite(e.speed_ms) &&
              Array.isArray(e.tyre_wear_pct) &&
              e.tyre_wear_pct.length === 4 &&
              Array.isArray(e.tyre_temp_c) &&
              e.tyre_temp_c.length === 4 &&
              Number.isFinite(e.fuel_kg) &&
              Number.isFinite(e.battery_pct) &&
              Number.isFinite(e.ers_energy_j)
            );
          })
      );
      const probeKeys = allKeys(doc).filter((k) => /entropy|probe|uuid|audit|random/i.test(k));
      check('the race JSON carries no probe or audit data, only simulation inputs and results', probeKeys.length === 0, probeKeys.slice(0, 5).join(', '));
      check(
        'the race JSON has only the expected top-level keys',
        JSON.stringify(Object.keys(doc)) ===
          JSON.stringify(['cars', 'final_order', 'finished', 'inputs', 'not_tracked', 'race_control', 'schema_version', 'sim_end_time_s', 'world_commit'])
      );
    }
  }

  // ---- The run's own audit file (entropy probe counts), separate from the race JSON
  if (a1.auditBytes) {
    const atext = a1.auditBytes.toString('utf8');
    let au: any = null;
    try {
      au = JSON.parse(atext);
    } catch (e) {
      check('the run audit file parses as JSON', false, String(e));
    }
    if (au) {
      check('the run audit file parses as JSON', true);
      check('the run audit file is canonical (re-serialises to the same bytes)', canon(au) === atext);
      check('the run audit file is not the race file', a1.auditHash !== a1.fileHash);
      check('the run audit file has a schema_version and a probe_version', typeof au.schema_version === 'string' && typeof au.probe_version === 'string' && au.probe_version.length > 0, `${au.schema_version} ${au.probe_version}`);
      const upstream = JSON.parse(readFileSync(join(WORLD, 'UPSTREAM.json'), 'utf8'));
      check('the run audit file names the World commit and the race inputs it belongs to', au.world_commit === upstream.pinned_sha && au.race_inputs?.seed === 1 && au.race_inputs?.cars === 2, JSON.stringify(au.race_inputs));
      const dr = au.entropy_probe?.during_race ?? {};
      console.log(`      entropy probe during the race: ${JSON.stringify(dr)}`);
      check(
        'the probe saw no Math.random outside three.js uuids, no clock and no crypto read during the race',
        dr.math_random_other === 0 && dr.system_clock_reads === 0 && dr.monotonic_clock_reads === 0 && dr.crypto_calls === 0,
        JSON.stringify(dr)
      );
      const g = au.entropy_probe?.three_generate_uuid ?? {};
      console.log(`      three.js generateUUID: ${JSON.stringify(g)}`);
      check(
        'generateUUID calls are counted: 4 Math.random draws each, and the counts agree with the probe',
        g.math_random_calls_per_invocation === 4 &&
          Number.isInteger(g.invocations_during_race) &&
          g.invocations_during_race > 0 &&
          g.invocations_during_race * 4 === dr.math_random_three_uuid &&
          Number.isInteger(g.invocations_at_module_load) &&
          g.invocations_at_module_load * 4 === au.entropy_probe?.at_module_load?.math_random_three_uuid,
        JSON.stringify(g)
      );
      const machine = [hostname(), homedir(), process.cwd(), WORLD, scratch].filter((x) => x.length > 3);
      check('no host name, home directory, working directory or output path in the audit bytes', machine.every((m) => !atext.includes(m)));
      const badA = allKeys(au).filter((k) => /time_utc|timestamp|wall|date|host|path/i.test(k.split('.').pop() as string));
      check('no clock, host or path key in the audit file', badA.length === 0, badA.join(', '));
    }
  } else {
    check('the run audit file was written', false);
  }

  // ---- The determinism audit file
  {
    let audit: any = null;
    try {
      audit = JSON.parse(readFileSync(AUDIT, 'utf8'));
    } catch (e) {
      check('determinism-audit.json parses', false, String(e));
    }
    if (audit) {
      check('determinism-audit.json parses', true);
      const STATUSES = new Set(['seeded', 'not_reached', 'harmless_reason', 'UNSEEDED_REACHED']);
      const entries: any[] = Array.isArray(audit.entries) ? audit.entries : [];
      check('the audit has entries', entries.length > 0, `${entries.length}`);
      const malformed = entries.filter(
        (e) =>
          typeof e.id !== 'string' ||
          typeof e.kind !== 'string' ||
          typeof e.file !== 'string' ||
          !Number.isInteger(e.line) ||
          typeof e.match !== 'string' ||
          typeof e.feeds !== 'string' ||
          typeof e.reached_headless_learning_off !== 'string' ||
          typeof e.how_seeded_or_why_harmless !== 'string' ||
          !STATUSES.has(e.status)
      );
      check('every entry has id, kind, file, line, match, feeds, reached, how_seeded_or_why_harmless and a known status', malformed.length === 0, malformed.map((e) => e.id).join(', '));
      const ids = entries.map((e) => e.id);
      check('entry ids are unique', new Set(ids).size === ids.length);
      const wrong: string[] = [];
      for (const e of entries) {
        const p = join(WORLD, e.file);
        if (!existsSync(p)) {
          wrong.push(`${e.id}: no file ${e.file}`);
          continue;
        }
        const line = readFileSync(p, 'utf8').split('\n')[e.line - 1];
        if (line === undefined || !line.includes(e.match)) wrong.push(`${e.id}: ${e.file}:${e.line} does not contain ${JSON.stringify(e.match)}`);
      }
      check('every cited file:line contains the text the entry matches', wrong.length === 0, wrong.slice(0, 3).join(' | '));
      const counts: Record<string, number> = {};
      for (const e of entries) counts[e.status] = (counts[e.status] ?? 0) + 1;
      console.log(`      audit counts: ${JSON.stringify(counts)}`);
      check(
        'audit.summary lists the UNSEEDED_REACHED entries',
        JSON.stringify(audit.summary?.unseeded_reached) === JSON.stringify(entries.filter((e) => e.status === 'UNSEEDED_REACHED').map((e) => e.id))
      );
      check('audit.summary agrees with the entries', JSON.stringify(audit.summary?.counts_by_status) === JSON.stringify(Object.fromEntries(Object.entries(counts).sort(([x], [y]) => (x < y ? -1 : 1)))));
    }
  }

  // ---- Drift guard: the glue race-canonical must repeat is the glue race-headless has
  {
    const headless = readFileSync(join(WORLD, 'scripts', 'race-headless.ts'), 'utf8');
    const mine = existsSync(RACE_CANONICAL) ? readFileSync(RACE_CANONICAL, 'utf8') : '';
    const same = [
      'const DT = 1 / 120;',
      'const limitS = 30 + laps * 180;',
      'env.update(DT, field.sims());',
      'field.update(DT);',
      'field.raceLaps = laps;',
      'field.startRace(true);',
      'new TrackEnvironment(track, { ...DEFAULT_SESSION_CONDITIONS, weather })',
      'new AiOpponentField(track, template, drivers(nCars), env, {',
      'spectate: true,',
      'gridOrder,',
      'damage,',
      'getActiveTrackData(1200)',
      "while (field.phase !== 'finished' && t < limitS) {",
    ];
    const missing = same.filter((s) => !headless.includes(s) || !mine.includes(s));
    check('race-canonical and race-headless share the same loop and field construction', missing.length === 0, missing.join(' | '));
    check('race-canonical never enables learning', mine.length > 0 && /learning:\s*false/.test(mine) && !/--no-learn|learning:\s*true/.test(mine.replace(/\/\/.*$/gm, '')));
  }
} finally {
  rmSync(scratch, { recursive: true, force: true });
}

if (failures.length) {
  console.error(`\nruntime ${((Date.now() - startedAt) / 1000).toFixed(1)} s`);
  console.error(`\n${failures.length} check(s) failed:\n  - ${failures.join('\n  - ')}`);
  process.exit(1);
}
console.log(`\nverify-race-canonical: all checks passed (runtime ${((Date.now() - startedAt) / 1000).toFixed(1)} s)`);
