/**
 * W2 T8 stint probes (the sim runs; minutes, so not part of the quick verify list):
 *
 *   node --disable-warning=THREE_CJS_DEPRECATED --import tsx scripts/parc/verify-compound-stint.ts [--laps 30]
 *
 * Runs one car on rwanda_official_short for each of soft, medium and hard, twice: with the rules profile's compound profiles
 * (heating multiplier and wear curve) and with the same heating but no wear curve (today's generic wear). Reports and checks:
 *   window   the lap-mean core temperature of the front-left and rear-left tyre is inside the compound's window by lap 5 and stays
 *            5 C under the top of it;
 *   wear     the wear grip never rises lap to lap;
 *   cost     T8-c: the lap-time cost of the wear curves over the stint (mean lap time with minus without, per lap and in total),
 *            as numbers for the owner. Not a pass/fail on size.
 * Children are started as `--one <compound> <wear 0|1> <laps>` and print one JSON line.
 */
import { spawn } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';

const argv = process.argv;
const oneAt = argv.indexOf('--one');
const SLOTS = ['soft', 'medium', 'hard'] as const;

if (oneAt >= 0) {
  const [comp, withWear, lapsS] = argv.slice(oneAt + 1);
  void (async () => {
    const { DEFAULT_TRACK_ID, getActiveTrackData, setActiveTrack } = await import('../../src/lib/track-data');
    const { F12026CarSim } = await import('../../src/lib/sim/f12026-car/F12026CarSim');
    const { AI_DRIVERS, AiOpponentField } = await import('../../src/lib/sim/ai-opponents');
    const { TrackEnvironment } = await import('../../src/lib/sim/track-environment');
    const { DEFAULT_SESSION_CONDITIONS } = await import('../../src/lib/sim/weather');
    const { loadGlbGeometry } = await import('../lib/glb-geometry');
    const { loadRulesProfile } = await import('./rules-profile');
    process.chdir(resolve(__dirname, '..', '..'));
    setActiveTrack(DEFAULT_TRACK_ID, JSON.parse(readFileSync(`public/tracks/${DEFAULT_TRACK_ID}/track_data.json`, 'utf8')));
    const track = getActiveTrackData(1200);
    const root = loadGlbGeometry(`public${track.meshUrl}`);
    const rp = loadRulesProfile();
    const laps = Number(lapsS);
    if (withWear === '0') for (const s of SLOTS) delete rp.profile.config.tyreCompounds[rp.profile.config.compoundSlots[s]]!.wear;
    const template = new F12026CarSim(track, root, rp.profile);
    const env = new TrackEnvironment(track, { ...DEFAULT_SESSION_CONDITIONS, weather: 'clear' });
    const field = new AiOpponentField(track, template, AI_DRIVERS.slice(0, 1), env, { skill: 70, seed: 1, learning: false, spectate: true, trackId: DEFAULT_TRACK_ID, gridOrder: 'pace', damage: 'off' });
    field.raceLaps = laps;
    field.startRace(true);
    const sim = field.sims()[0] as InstanceType<typeof F12026CarSim>;
    rp.install(sim);
    sim.tireCompound = comp as never;
    const v = sim.vehicle as unknown as { trackProgress: number; wheels: Array<{ coreTempC: number; surfaceTempC: number; wear: number; thermalGrip: number }> };
    const rows: Array<Record<string, number>> = [];
    let acc = { n: 0, cf: 0, cr: 0, g: 0 };
    let prev = 0;
    let tl = 0;
    let t = 0;
    while (field.phase !== 'finished' && t < 95 * (laps + 3)) {
      env.update(1 / 120, field.sims());
      field.update(1 / 120);
      t += 1 / 120;
      const p = v.trackProgress;
      acc.n++;
      acc.cf += v.wheels[0].coreTempC;
      acc.cr += v.wheels[2].coreTempC;
      acc.g += v.wheels[0].thermalGrip;
      if (p < prev - 0.5 * (prev || 1) && acc.n > 600) {
        rows.push({ lapS: t - tl, coreFL: acc.cf / acc.n, coreRL: acc.cr / acc.n, gripFL: acc.g / acc.n, wearFL: v.wheels[0].wear, wearRL: v.wheels[2].wear });
        tl = t;
        acc = { n: 0, cf: 0, cr: 0, g: 0 };
      }
      prev = p;
    }
    console.log(JSON.stringify({ comp, withWear, rows: rows.slice(1) }));
  })();
} else {
  const li = argv.indexOf('--laps');
  const LAPS = li >= 0 ? Number(argv[li + 1]) : 30;
  const run = (comp: string, w: string): Promise<{ comp: string; withWear: string; rows: Array<Record<string, number>> }> =>
    new Promise((res, rej) => {
      const c = spawn(process.execPath, ['--disable-warning=THREE_CJS_DEPRECATED', '--import', 'tsx', __filename, '--one', comp, w, String(LAPS)], { cwd: resolve(__dirname, '..', '..') });
      let out = '';
      c.stdout.on('data', (d) => (out += d));
      c.on('close', (code) => (code === 0 ? res(JSON.parse(out.trim().split('\n').pop()!)) : rej(new Error(`${comp} ${w}: exit ${code}`))));
    });
  void (async () => {
    const results = await Promise.all(SLOTS.flatMap((s) => [run(s, '1'), run(s, '0')]));
    const get = (c: string, w: string) => results.find((r) => r.comp === c && r.withWear === w)!.rows;
    const WIN: Record<string, [number, number]> = { soft: [95, 115], medium: [100, 120], hard: [105, 125] };
    let failed = 0;
    const check = (name: string, ok: boolean, detail = ''): void => {
      console.log(`${ok ? 'ok  ' : 'FAIL'} ${name}${detail ? ' (' + detail + ')' : ''}`);
      if (!ok) failed++;
    };
    // The AI field pits a worn car: the stint ends at the first lap whose wear is lower than the lap before (a new set)
    const stintOf = (rows: Array<Record<string, number>>): Array<Record<string, number>> => {
      const i = rows.findIndex((x, j) => j > 0 && (x.wearFL < rows[j - 1].wearFL || x.wearRL < rows[j - 1].wearRL));
      return i < 0 ? rows : rows.slice(0, i - 1);
    };
    for (const s of SLOTS) {
      const full = get(s, '1');
      const r = stintOf(full);
      console.log(`  ${s}: stint of ${r.length} flying laps of ${full.length}${r.length < full.length - 1 ? ` (the AI changed tyres after lap ${r.length + 2}; its pit threshold now reacts to the wear value)` : ''}`);
      const [lo, hi] = WIN[s];
      const from5 = r.slice(4); // lap 6 on (row 0 is lap 2)
      check(`${s}: front and rear core are inside ${lo}-${hi} C from lap 6 on and 5 C under its top`, from5.every((x) => x.coreFL >= lo && x.coreRL >= lo && x.coreFL <= hi - 5 && x.coreRL <= hi - 5), `lap 6 FL ${from5[0].coreFL.toFixed(1)} RL ${from5[0].coreRL.toFixed(1)}; last FL ${r.at(-1)!.coreFL.toFixed(1)} RL ${r.at(-1)!.coreRL.toFixed(1)}`);
      check(`${s}: the wear never falls back (wear only rises)`, r.every((x, i) => i === 0 || (x.wearFL >= r[i - 1].wearFL && x.wearRL >= r[i - 1].wearRL)), `FL wear ${r.at(-1)!.wearFL.toFixed(3)}, RL ${r.at(-1)!.wearRL.toFixed(3)} after ${r.length + 1} laps`);
    }
    console.log('\nT8-c: lap-time cost of the wear curves (same heating, rules profile; mean lap time with the curve minus without)');
    for (const s of SLOTS) {
      const w = stintOf(get(s, '1'));
      const n = get(s, '0');
      const k = Math.min(w.length, n.length);
      const d = (a: number, b: number) => w.slice(a, b).reduce((x, y) => x + y.lapS, 0) / (b - a) - n.slice(a, b).reduce((x, y) => x + y.lapS, 0) / (b - a);
      const tot = w.slice(0, k).reduce((x, y) => x + y.lapS, 0) - n.slice(0, k).reduce((x, y) => x + y.lapS, 0);
      const at = (i: number) => (w[i] ? w[i].lapS - n[i].lapS : NaN);
      console.log(`  ${s}: laps 2-${k + 1}: total ${tot.toFixed(2)} s; per-lap difference at lap 10 ${at(8).toFixed(2)} s, 20 ${at(18).toFixed(2)} s, 25 ${at(23).toFixed(2)} s, ${k + 1} ${at(k - 1).toFixed(2)} s; wear grip FL at last lap ~ ${(100 * w[k - 1].gripFL).toFixed(1)}% thermal; mean difference first 10 laps ${d(0, Math.min(10, k)).toFixed(3)} s/lap`);
    }
    console.log('\n' + JSON.stringify({ laps: LAPS, lapTimesS: Object.fromEntries(results.map((r) => [`${r.comp}_wear${r.withWear}`, r.rows.map((x) => Number(x.lapS.toFixed(2)))])) }));
    if (failed) process.exit(1);
    console.log('\nverify-compound-stint: all checks passed');
  })();
}
