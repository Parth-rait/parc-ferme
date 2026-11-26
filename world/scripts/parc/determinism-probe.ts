/**
 * Parc Fermé: counts every read of an entropy source (Math.random, the system clock, the monotonic clock, crypto)
 * while the headless race loads and runs. It changes nothing: each wrapper calls the original and adds one to a counter.
 *
 * Import it FIRST in a script, so that it is in place before any module the race loads. race-canonical.ts reports
 * the counts, split into "while the modules load" and "during the race", in a separate canonical audit file, and
 * determinism-audit.json cites them. race-canonical writes them to its own audit file (--audit-out), never into the race JSON. With PARC_ENTROPY_TRACE=1 the first call sites of each source go to stderr.
 */

/** Bump when the counting changes, so an audit file says which probe wrote it */
export const PROBE_VERSION = 'parc.determinism-probe/2';

export type EntropyKind = 'math_random_three_uuid' | 'math_random_other' | 'system_clock_reads' | 'monotonic_clock_reads' | 'crypto_calls';
export type EntropyCounts = Record<EntropyKind, number>;
export type EntropyPhase = 'load' | 'race';

const KINDS: EntropyKind[] = ['math_random_three_uuid', 'math_random_other', 'system_clock_reads', 'monotonic_clock_reads', 'crypto_calls'];
const zero = (): EntropyCounts => ({ math_random_three_uuid: 0, math_random_other: 0, system_clock_reads: 0, monotonic_clock_reads: 0, crypto_calls: 0 });

let phase: EntropyPhase = 'load';
const counts: Record<EntropyPhase, EntropyCounts> = { load: zero(), race: zero() };
const traced: Record<string, number> = {};
const TRACE = process.env.PARC_ENTROPY_TRACE === '1';
const TRACE_LIMIT = Number(process.env.PARC_ENTROPY_TRACE_LIMIT ?? 6);

function hit(kind: EntropyKind): void {
  counts[phase][kind]++;
  if (TRACE) {
    const key = `${phase}:${kind}`;
    traced[key] = (traced[key] ?? 0) + 1;
    if (traced[key] <= TRACE_LIMIT) {
      const stack = (new Error().stack ?? '').split('\n').slice(3, 6).map((l) => l.trim()).join(' <- ');
      process.stderr.write(`[entropy ${key} #${traced[key]}] ${stack}\n`);
    }
  }
}

export function setEntropyPhase(p: EntropyPhase): void {
  phase = p;
}

export function entropyCounts(p: EntropyPhase): EntropyCounts {
  return { ...counts[p] };
}

// ---- Math.random
// Calls from three.js's generateUUID (the id every Object3D and BufferGeometry gets) are counted apart from the rest:
// they only name objects. PARC_PROBE_RANDOM=<n> (test only) replaces the source with a seeded stream, so that two
// runs can be given different Math.random values and compared; a race that does not use them gives the same bytes.
const realRandom = Math.random;
let injected: (() => number) | null = null;
if (process.env.PARC_PROBE_RANDOM !== undefined) {
  let st = Number(process.env.PARC_PROBE_RANDOM) >>> 0;
  injected = () => {
    st = (st + 0x6d2b79f5) >>> 0;
    let x = st;
    x = Math.imul(x ^ (x >>> 15), x | 1);
    x ^= x + Math.imul(x ^ (x >>> 7), x | 61);
    return ((x ^ (x >>> 14)) >>> 0) / 4294967296;
  };
}
Math.random = function random(): number {
  const frames = (new Error().stack ?? '').split('\n');
  const caller = frames[2] ?? '';
  hit(/generateUUID/.test(caller) && /three[\\/]build/.test(caller) ? 'math_random_three_uuid' : 'math_random_other');
  return injected ? injected() : realRandom.call(Math);
};

// ---- The system clock: Date.now and a zero-argument `new Date()`
const RealDate = Date;
const realNow = RealDate.now;
class CountingDate extends RealDate {
  constructor(...args: unknown[]) {
    if (args.length === 0) hit('system_clock_reads');
    // @ts-expect-error the spread of unknown[] into the Date constructor is what a subclass has to do
    super(...args);
  }
  static now(): number {
    hit('system_clock_reads');
    return realNow.call(RealDate);
  }
}
globalThis.Date = CountingDate as unknown as DateConstructor;

// ---- The monotonic clock
if (typeof performance !== 'undefined' && typeof performance.now === 'function') {
  const realPerfNow = performance.now.bind(performance);
  performance.now = function now(): number {
    hit('monotonic_clock_reads');
    return realPerfNow();
  };
}

// ---- crypto (node:crypto and the global Web Crypto); require, so that the patched object is the shared one
// eslint-disable-next-line @typescript-eslint/no-require-imports
const nodeCrypto = require('node:crypto') as Record<string, unknown>;
for (const name of ['randomBytes', 'randomInt', 'randomUUID', 'randomFillSync', 'randomFill', 'getRandomValues'] as const) {
  const target = nodeCrypto;
  const original = target[name];
  if (typeof original !== 'function') continue;
  try {
    target[name] = function counted(this: unknown, ...a: unknown[]) {
      hit('crypto_calls');
      return (original as (...x: unknown[]) => unknown).apply(this, a);
    };
  } catch {
    // an exports object that cannot be patched: the grep half of the audit still covers it
  }
}
const webCrypto = (globalThis as unknown as { crypto?: Record<string, unknown> }).crypto;
if (webCrypto) {
  for (const name of ['getRandomValues', 'randomUUID']) {
    const original = webCrypto[name];
    if (typeof original !== 'function') continue;
    try {
      webCrypto[name] = function counted(this: unknown, ...a: unknown[]) {
        hit('crypto_calls');
        return (original as (...x: unknown[]) => unknown).apply(webCrypto, a);
      };
    } catch {
      // see above
    }
  }
}

export const ENTROPY_KINDS = KINDS;
