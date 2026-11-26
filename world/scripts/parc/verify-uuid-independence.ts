/**
 * Parc Fermé: the race does not depend on three.js's unseeded Math.random uuids.
 *
 *   node --disable-warning=THREE_CJS_DEPRECATED --import tsx scripts/parc/verify-uuid-independence.ts
 *
 * three.js names every Object3D and BufferGeometry with generateUUID, which draws four unseeded Math.random values
 * (node_modules/three/build/three.core.js lines 2313 to 2316). determinism-audit.json calls that harmless because no
 * race code reads a uuid. This script tests the claim: each case runs scripts/parc/race-canonical.ts once with the real
 * Math.random and once with an injected, different Math.random stream (the test-only PARC_PROBE_RANDOM switch of
 * determinism-probe.ts), and the race hashes must be identical. The audit files (probe counts, with the number of
 * generateUUID calls) must be identical too, and must show that uuids were in fact drawn.
 *
 * Cases (f12026-car, 1 lap, damage off):
 *   rwanda_official_short, 2 cars, seeds 1, 2 and 3
 *   rwanda_official, 2 cars, seed 1
 *   rwanda_official_short, 12 cars (the roster maximum), seed 1
 *
 * Runs go four at a time, each in its own process. Runtime is printed at the end. Not named scripts/verify-*.ts, so
 * `npm run verify` is unchanged.
 */
import { spawn } from 'node:child_process';
import { createHash } from 'node:crypto';
import { cpus, tmpdir } from 'node:os';
import { existsSync, mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { join, resolve } from 'node:path';

const startedAt = Date.now();
const failures: string[] = [];
const check = (name: string, ok: boolean, detail = '') => {
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name.padEnd(78)} ${detail}`);
  if (!ok) failures.push(name);
};

const WORLD = resolve(__dirname, '..', '..');
const RACE_CANONICAL = join(__dirname, 'race-canonical.ts');
const scratch = mkdtempSync(join(tmpdir(), 'parc-uuid-independence-'));

interface Case {
  id: string;
  track: string;
  cars: number;
  seed: number;
  /** The Math.random stream injected into the second run (the first uses the real one) */
  stream: number;
}
const CASES: Case[] = [
  { id: 'short-2c-seed1', track: 'rwanda_official_short', cars: 2, seed: 1, stream: 1001 },
  { id: 'short-2c-seed2', track: 'rwanda_official_short', cars: 2, seed: 2, stream: 1002 },
  { id: 'short-2c-seed3', track: 'rwanda_official_short', cars: 2, seed: 3, stream: 1003 },
  { id: 'full-2c-seed1', track: 'rwanda_official', cars: 2, seed: 1, stream: 1004 },
  { id: 'short-12c-seed1', track: 'rwanda_official_short', cars: 12, seed: 1, stream: 1005 },
];

interface Result {
  status: number | null;
  stderr: string;
  lastLine: string;
  auditLine: string;
  fileHash: string | null;
  auditHash: string | null;
  audit: any;
  seconds: number;
}

function run(c: Case, variant: 'real' | 'injected'): Promise<Result> {
  const out = join(scratch, `${c.id}-${variant}.json`);
  const auditOut = join(scratch, `${c.id}-${variant}.audit.json`);
  const args = ['--disable-warning=THREE_CJS_DEPRECATED', '--import', 'tsx', RACE_CANONICAL, '--track', c.track, '--car', 'f12026-car', '--laps', '1', '--cars', String(c.cars), '--seed', String(c.seed), '--damage', 'off', '--out', out, '--audit-out', auditOut];
  const env: NodeJS.ProcessEnv = { ...process.env, NEXT_PUBLIC_HOSTED_CONTENT: '0' };
  delete env.PARC_PROBE_RANDOM;
  if (variant === 'injected') env.PARC_PROBE_RANDOM = String(c.stream);
  const t0 = Date.now();
  return new Promise((done) => {
    const child = spawn(process.execPath, args, { cwd: WORLD, env });
    let stdout = '';
    let stderr = '';
    child.stdout.on('data', (d) => (stdout += d));
    child.stderr.on('data', (d) => (stderr += d));
    child.on('close', (status) => {
      const lines = stdout.split('\n').filter((l) => l.length > 0);
      const bytes = existsSync(out) ? readFileSync(out) : null;
      const abytes = existsSync(auditOut) ? readFileSync(auditOut) : null;
      let audit: any = null;
      try {
        audit = abytes ? JSON.parse(abytes.toString('utf8')) : null;
      } catch {
        audit = null;
      }
      done({
        status,
        stderr,
        lastLine: lines[lines.length - 1] ?? '',
        auditLine: lines[lines.length - 2] ?? '',
        fileHash: bytes ? createHash('sha256').update(bytes).digest('hex') : null,
        auditHash: abytes ? createHash('sha256').update(abytes).digest('hex') : null,
        audit,
        seconds: (Date.now() - t0) / 1000,
      });
    });
  });
}

/** Runs the jobs `limit` at a time, keeping their order in the result */
async function pool<T>(jobs: (() => Promise<T>)[], limit: number): Promise<T[]> {
  const results: T[] = new Array(jobs.length);
  let next = 0;
  await Promise.all(
    Array.from({ length: Math.min(limit, jobs.length) }, async () => {
      while (next < jobs.length) {
        const i = next++;
        results[i] = await jobs[i]();
      }
    })
  );
  return results;
}

async function main() {
  const jobs = CASES.flatMap((c) => [() => run(c, 'real'), () => run(c, 'injected')]);
  const limit = Math.max(1, Math.min(4, cpus().length - 1));
  const res = await pool(jobs, limit);
  const hashes: Record<string, string | null> = {};
  CASES.forEach((c, i) => {
    const real = res[2 * i];
    const inj = res[2 * i + 1];
    const label = `${c.track} · ${c.cars} cars · seed ${c.seed}`;
    check(`${label}: both runs exit 0`, real.status === 0 && inj.status === 0, `exit ${real.status} / ${inj.status}${real.status === 0 && inj.status === 0 ? '' : ` ${(real.stderr || inj.stderr).trim().split('\n').slice(-2).join(' | ')}`}`);
    check(`${label}: the printed hashes are those of the files`, real.fileHash !== null && real.lastLine === `sha256:${real.fileHash}` && inj.fileHash !== null && inj.lastLine === `sha256:${inj.fileHash}` && real.auditLine === `audit-sha256:${real.auditHash}`);
    check(`${label}: another Math.random stream gives the same race hash`, real.fileHash !== null && real.fileHash === inj.fileHash, `${real.fileHash}`);
    check(`${label}: and the same audit hash (same counts)`, real.auditHash !== null && real.auditHash === inj.auditHash, `${real.auditHash}`);
    const g = real.audit?.entropy_probe?.three_generate_uuid;
    const dr = real.audit?.entropy_probe?.during_race;
    check(
      `${label}: uuids were drawn (the test had something to perturb), none from other code`,
      g?.invocations_during_race > 0 && dr?.math_random_other === 0 && dr?.system_clock_reads === 0 && dr?.monotonic_clock_reads === 0 && dr?.crypto_calls === 0,
      `generateUUID calls during the race ${g?.invocations_during_race}, at load ${g?.invocations_at_module_load}; ${real.seconds.toFixed(0)} s + ${inj.seconds.toFixed(0)} s`
    );
    hashes[c.id] = real.fileHash;
  });
  check(
    'seeds 1, 2 and 3 on the short circuit are three different races',
    new Set([hashes['short-2c-seed1'], hashes['short-2c-seed2'], hashes['short-2c-seed3']]).size === 3 && hashes['short-2c-seed1'] !== null,
    [hashes['short-2c-seed1'], hashes['short-2c-seed2'], hashes['short-2c-seed3']].map((h) => (h ?? 'null').slice(0, 12)).join(' ')
  );
  for (const c of CASES) console.log(`      ${c.id}: sha256:${hashes[c.id]}`);
}

main()
  .catch((e) => {
    failures.push(`script error: ${e}`);
    console.error(e);
  })
  .finally(() => {
    rmSync(scratch, { recursive: true, force: true });
    const runtime = ((Date.now() - startedAt) / 1000).toFixed(1);
    if (failures.length) {
      console.error(`\nruntime ${runtime} s\n${failures.length} check(s) failed:\n  - ${failures.join('\n  - ')}`);
      process.exit(1);
    }
    console.log(`\nverify-uuid-independence: all checks passed (runtime ${runtime} s)`);
  });
