/**
 * Checks the blue-flag hook (blue-flag.ts) on a FAKE one-lane field, the racecraft tuning loader, and a short real export with both flags on.
 * node --import tsx scripts/parc/verify-blue-flag.ts
 * Nothing here is World code except the final export, which runs race-export.ts as a child process.
 */
import { spawnSync } from 'node:child_process';
import { existsSync, mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createBlueFlag, loadBlueFlagTuning, BLUE_FLAG_JSON, type BlueFlagTuning } from './blue-flag';
import { loadRacecraftTuning, RACECRAFT_JSON } from './racecraft-tuning';

let failed = 0;
function check(name: string, ok: boolean, detail = ''): void {
  console.log(`${ok ? 'ok  ' : 'FAIL'} ${name}${detail && !ok ? `  (${detail})` : ''}`);
  if (!ok) failed++;
}

const L = 5340;
const DT = 1 / 30;
const t0 = loadBlueFlagTuning();
type C = { id: string; code: string; distM: number; removed: boolean; retired?: boolean; control?: { mode: string } | null; sim: { sMeters: number; vxMs: number; lateralOffsetM: number } };
const mk = (id: string, distM: number, v: number): C => ({ id, code: id.toUpperCase(), distM, removed: false, sim: { sMeters: ((distM % L) + L) % L, vxMs: v, lateralOffsetM: 0 } });

// ---- config
check('tuning loads: ten positive ASSUMED values', Object.values(t0).length === 10 && Object.values(t0).every((v) => v > 0));
{
  const doc = JSON.parse(readFileSync(BLUE_FLAG_JSON, 'utf8'));
  check('every blue-flag entry is labelled ASSUMED with a source', Object.values(doc.entries as Record<string, { status: string; source: string }>).every((e) => e.status === 'ASSUMED' && e.source.length > 10));
  const tmp = mkdtempSync(join(tmpdir(), 'bf-'));
  doc.entries.window_m.status = 'CITED';
  writeFileSync(join(tmp, 'x.json'), JSON.stringify(doc));
  let refused = false;
  try {
    loadBlueFlagTuning(join(tmp, 'x.json'));
  } catch {
    refused = true;
  }
  check('a value not labelled ASSUMED is refused', refused);
  const rc = JSON.parse(readFileSync(RACECRAFT_JSON, 'utf8'));
  check('racecraft tuning loads and every entry is ASSUMED with the world default named', Object.keys(loadRacecraftTuning()).length > 0 && Object.values(rc.entries as Record<string, { status: string; world_default: number }>).every((e) => e.status === 'ASSUMED' && typeof e.world_default === 'number'));
  rc.defaults.plannerIntent = 4;
  rc.entries.plannerIntent = { status: 'ASSUMED' };
  writeFileSync(join(tmp, 'rc.json'), JSON.stringify(rc));
  let refusedKnob = false;
  try {
    loadRacecraftTuning(join(tmp, 'rc.json'));
  } catch {
    refusedKnob = true;
  }
  check('a racecraft knob that is not following distance or overtake willingness is refused', refusedKnob);
}

/** Run a scenario: the lapper starts `gap` m behind the lapped car one lap up; both run at the given speeds; the cap is applied as the World does (speed = min(own, cap)). */
function run(opts: { gap: number; vLapper: number; vLapped: number; lapsAhead?: number; seconds: number; mode?: (t: number) => string; straight?: (s: number) => boolean; tuning?: BlueFlagTuning; lapperFollows?: boolean; lapperPit?: boolean; lappedRetired?: boolean; extra?: C[] }) {
  const tun = opts.tuning ?? t0;
  let now = 0;
  const hook = createBlueFlag(tun, L, { mode: () => (opts.mode ? opts.mode(now) : 'GREEN'), straightAt: opts.straight ?? (() => true) });
  const lapped = mk('lapped', 2000 + 3 * L, opts.vLapped);
  const lapper = mk('lapper', 2000 + 3 * L + (opts.lapsAhead ?? 1) * L - opts.gap, opts.vLapper);
  if (opts.lapperPit) lapper.removed = true;
  if (opts.lappedRetired) lapped.retired = true;
  const cars = [lapped, lapper, ...(opts.extra ?? [])];
  const caps: number[] = [];
  let falls = 0;
  let prev = Infinity;
  let minCap = Infinity;
  for (let i = 0; i < opts.seconds / DT; i++) {
    now = i * DT;
    hook.update(now, cars as never);
    const cap = hook.speedCapMs(lapped as never);
    caps.push(cap);
    if (Number.isFinite(cap)) {
      minCap = Math.min(minCap, cap);
      if (Number.isFinite(prev) && prev - cap > falls * DT) falls = (prev - cap) / DT;
    }
    prev = cap;
    for (const c of cars) {
      const v = c.id === 'lapped' ? Math.min(opts.vLapped, cap) : c.id === 'lapper' ? (opts.lapperFollows ? Math.min(opts.vLapper, lapped.sim.vxMs) : opts.vLapper) : c.sim.vxMs;
      c.sim.vxMs = v;
      c.distM += v * DT;
      c.sim.sMeters = ((c.distM % L) + L) % L;
    }
  }
  return { hook, caps, falls, minCap, lapped, lapper };
}
const kinds = (h: ReturnType<typeof createBlueFlag>) => h.events().map((e) => e.kind);

// ---- signal, yield, pass
{
  const r = run({ gap: 100, vLapper: 80, vLapped: 76, seconds: 40 });
  const k = kinds(r.hook);
  check('a lapper 100 m behind a car one lap down: signal, yield, pass in that order', k[0] === 'signal' && k[1] === 'yield' && k.includes('pass'), k.join(','));
  check('the lapped car is held below the lapper by the ASSUMED delta, never below its own floor or the minimum speed', r.minCap >= Math.max(t0.minSpeedMps, 76 * (1 - t0.maxLiftFraction)) - 1e-9 && r.minCap <= 80 - t0.yieldDeltaMps + 1e-9, `minCap ${r.minCap}`);
  check('the cap falls at most max_cap_fall_mps2 per second (a lift, not a brake)', r.falls <= t0.maxCapFallMps2 + 1e-6, `fall ${r.falls}`);
  check('the cap is released at once after the pass', r.caps.slice(-30).every((c) => c === Infinity));
  const rep = r.hook.report() as { stats: { signals: number; passes: number } };
  check('the report counts one signal and one pass', rep.stats.signals === 1 && rep.stats.passes === 1, JSON.stringify(rep.stats));
}
{
  const r = run({ gap: 100, vLapper: 80, vLapped: 76, seconds: 50 });
  const sig = r.hook.events().filter((e) => e.kind === 'signal').length;
  check('the same pair is not flagged again inside the cooldown after a pass', sig === 1);
}
// ---- who is flagged
check('a car less than a lap down is not flagged', kinds(run({ gap: 100, vLapper: 80, vLapped: 76, lapsAhead: 0, seconds: 10 }).hook).length === 0);
check('a lapper outside the window is not flagged', kinds(run({ gap: t0.windowM + 20, vLapper: 70, vLapped: 76, seconds: 0.2 }).hook).length === 0);
check('a lapper two laps ahead is flagged too', kinds(run({ gap: 100, vLapper: 80, vLapped: 76, lapsAhead: 2, seconds: 3 }).hook)[0] === 'signal');
check('a car in the pit lane (removed) is never flagged', kinds(run({ gap: 100, vLapper: 80, vLapped: 76, seconds: 5, lapperPit: true }).hook).length === 0);
check('a retired lapped car is never flagged', kinds(run({ gap: 100, vLapper: 80, vLapped: 76, seconds: 5, lappedRetired: true }).hook).length === 0);
// ---- corners and flag states
{
  const r = run({ gap: 100, vLapper: 80, vLapped: 76, seconds: 6, straight: () => false });
  check('on a corner there is a signal but no cap', kinds(r.hook)[0] === 'signal' && r.caps.every((c) => c === Infinity));
}
for (const m of ['VSC', 'SC', 'RESTART']) {
  const r = run({ gap: 100, vLapper: 80, vLapped: 76, seconds: 6, mode: () => m });
  check(`no flag and no cap under ${m}`, kinds(r.hook).length === 0 && r.caps.every((c) => c === Infinity));
}
{
  const r = run({ gap: 100, vLapper: 80, vLapped: 76, seconds: 6, mode: (t) => (t < 2 ? 'GREEN' : 'SC') });
  check('a flag shown in green is cleared the moment the safety car comes out', kinds(r.hook).includes('cleared_mode') && r.caps.slice(-30).every((c) => c === Infinity), kinds(r.hook).join(','));
}
// ---- timeout: a lapper that cannot pass is released after timeout_s
{
  const r = run({ gap: 40, vLapper: 80, vLapped: 76, lapperFollows: true, seconds: t0.timeoutS + 5 });
  const e = r.hook.events().find((x) => x.kind === 'timeout');
  check('a pair that never passes is released at timeout_s', !!e && Math.abs(e.t_s - (r.hook.events()[0].t_s + t0.timeoutS)) < 0.2, JSON.stringify(e));
}
// ---- determinism
{
  const a = JSON.stringify(run({ gap: 100, vLapper: 80, vLapped: 76, seconds: 30 }).hook.report());
  const b = JSON.stringify(run({ gap: 100, vLapper: 80, vLapped: 76, seconds: 30 }).hook.report());
  check('the same inputs give the same report', a === b);
}

// ---- a short real export with both flags on (2 laps, 4 cars): flags land in the manifest, the report exists, the off run has neither
{
  const world = join(__dirname, '..', '..');
  const tmp = mkdtempSync(join(tmpdir(), 'bfexp-'));
  const exp = (name: string, extra: string[]) =>
    spawnSync(process.execPath, ['--disable-warning=THREE_CJS_DEPRECATED', '--import', 'tsx', 'scripts/parc/race-export.ts', '--track', 'rwanda_official_short', '--laps', '2', '--cars', '4', '--seed', '1', '--out-dir', join(tmp, name), '--trace-hz', '2', ...extra], { cwd: world, encoding: 'utf8', maxBuffer: 256 * 1024 * 1024 });
  const on = exp('on', ['--blue-flags', 'on', '--racecraft', 'on']);
  const off = exp('off', []);
  check('the export with --blue-flags on --racecraft on runs', on.status === 0, (on.stderr || '').slice(-300));
  check('the default export runs', off.status === 0, (off.stderr || '').slice(-300));
  if (on.status === 0 && off.status === 0) {
    const mOn = JSON.parse(readFileSync(join(tmp, 'on', 'manifest.json'), 'utf8'));
    const mOff = JSON.parse(readFileSync(join(tmp, 'off', 'manifest.json'), 'utf8'));
    const inp = mOn.replay.inputs;
    check('the manifest inputs name blue_flags on and racecraft on with their config hashes', inp.blue_flags === 'on' && inp.racecraft === 'on' && /^[0-9a-f]{64}$/.test(inp.blue_flag_sha256) && /^[0-9a-f]{64}$/.test(inp.racecraft_sha256) && typeof inp.racecraft_reactGapS === 'number');
    check('the manifest records the aggression each AI car actually holds (read from the live cars)', typeof inp.ai_aggression === 'string' && inp.ai_aggression.split(',').length === 4 && /^[A-Z0-9]+:-?[0-9.]+$/.test(inp.ai_aggression.split(',')[0]), String(inp.ai_aggression));
    check('every manifest input is a JSON scalar (the Python manifest contract takes nothing else)', Object.values(inp).every((v) => v === null || ['string', 'number', 'boolean'].includes(typeof v)));
    check('the default manifest has neither flag, and the race ids differ', mOff.replay.inputs.blue_flags === undefined && mOff.replay.inputs.racecraft === undefined && mOn.race_id !== mOff.race_id);
    check('blue_flag_report.json is written and listed only when on', existsSync(join(tmp, 'on', 'blue_flag_report.json')) && !existsSync(join(tmp, 'off', 'blue_flag_report.json')));
    const rep = JSON.parse(readFileSync(join(tmp, 'on', 'blue_flag_report.json'), 'utf8'));
    check('the report has the schema, the ASSUMED label and the config', rep.schema === 'parc.blue-flag-report/0' && /ASSUMED/.test(rep.label) && rep.config.windowM === t0.windowM);
  }
}
console.log(failed === 0 ? '\nall checks passed' : `\n${failed} check(s) failed`);
process.exit(failed === 0 ? 0 : 1);
