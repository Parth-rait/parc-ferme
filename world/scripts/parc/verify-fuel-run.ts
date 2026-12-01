/**
 * W2 T7, end to end: one car, two laps, the rules_2026_v1 profile with its fuel hooks. Needs the H5 fix (iceCrankW).
 *
 *   node --disable-warning=THREE_CJS_DEPRECATED --import tsx scripts/parc/verify-fuel-run.ts [--laps 2]
 *
 * Checks, every control tick: the energy flow EF = P_crank / eta never exceeds EF_max(rpm, P) (C5.2.3 to C5.2.5), and at
 * the end the fuel mass has fallen by exactly the fuel the hook burnt (sum of burn x dt) and by a plausible amount.
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { DEFAULT_TRACK_ID, getActiveTrackData, setActiveTrack, type RawTrackJson } from '../../src/lib/track-data';
import { F12026CarSim } from '../../src/lib/sim/f12026-car/F12026CarSim';
import { AI_DRIVERS, AiOpponentField } from '../../src/lib/sim/ai-opponents';
import { TrackEnvironment } from '../../src/lib/sim/track-environment';
import { DEFAULT_SESSION_CONDITIONS } from '../../src/lib/sim/weather';
import { loadGlbGeometry } from '../lib/glb-geometry';
import { efMaxMjH, loadFuelRules } from './fuel-energy';
import { loadRulesProfile } from './rules-profile';

process.chdir(resolve(__dirname, '..', '..'));
const li = process.argv.indexOf('--laps');
const LAPS = li >= 0 ? Number(process.argv[li + 1]) : 2;
setActiveTrack(DEFAULT_TRACK_ID, JSON.parse(readFileSync(`public/tracks/${DEFAULT_TRACK_ID}/track_data.json`, 'utf8')) as RawTrackJson);
const track = getActiveTrackData(1200);
const root = loadGlbGeometry(`public${track.meshUrl}`);
const profile = loadRulesProfile();
if (!profile.fuelHooksInstalled) throw new Error('the profile installed no fuel hooks');
const rules = loadFuelRules();
const eta = 0.5; // the owner's ASSUMED_FUEL_ETA_THERMAL; the profile's own hooks are what is measured

const template = new F12026CarSim(track, root, profile.profile);
const env = new TrackEnvironment(track, { ...DEFAULT_SESSION_CONDITIONS, weather: 'clear' });
const field = new AiOpponentField(track, template, AI_DRIVERS.slice(0, 1), env, { skill: 70, seed: 1, learning: false, spectate: true, trackId: DEFAULT_TRACK_ID, gridOrder: 'pace', damage: 'off' });
field.raceLaps = LAPS;
const sim = field.sims()[0] as F12026CarSim;
profile.install(sim);
const hook = sim.fuelBurnKgS!;
const DT = 0.002;
// The cap acts with the engine speed at the start of a sub-step (VehiclePhysics.solveDrivetrain), and iceCrankW is that sub-step's
// power, so the limit is compared at that same rpm; the hook's own rpm argument is the speed after the whole tick.
const veh = sim.vehicle as unknown as { engineOmega: number; substep: (h: number, inp: unknown) => unknown };
let rpmAtLastSubstepStart = 0;
const origSub = veh.substep.bind(veh);
veh.substep = (h, inp) => {
  rpmAtLastSubstepStart = (Math.max(50, veh.engineOmega) * 60) / (2 * Math.PI);
  return origSub(h, inp);
};
let burntKg = 0;
let ticks = 0;
let worstMargin = Infinity;
let maxEf = 0;
let overrun = 0;
sim.fuelBurnKgS = (rpm, w, thr) => {
  const b = hook(rpm, w, thr);
  burntKg += b * DT;
  ticks++;
  const efMj = (Math.max(0, w) / 1000 / eta) * 3.6;
  const lim = efMaxMjH(rules, rpmAtLastSubstepStart, w / 1000);
  maxEf = Math.max(maxEf, efMj);
  worstMargin = Math.min(worstMargin, lim - efMj);
  if (efMj > lim + 1e-6) overrun++;
  return b;
};
field.startRace(true);
const fuel0 = (sim as unknown as { fuelKg: number }).fuelKg;
let t = 0;
while (field.phase !== 'finished' && t < 600) {
  env.update(1 / 120, field.sims());
  field.update(1 / 120);
  t += 1 / 120;
}
const fuel1 = (sim as unknown as { fuelKg: number }).fuelKg;
let failed = 0;
const check = (name: string, ok: boolean, detail: string): void => {
  console.log(`${ok ? 'ok  ' : 'FAIL'} ${name} (${detail})`);
  if (!ok) failed++;
};
check('the car carried the profile all race', profile.carriesProfile(sim), '');
check('the race starts with the profile\'s 84 kg of fuel (1.40 kg/lap x 58 + 2.5 kg margin)', fuel0 === 84, `${fuel0} kg`);
check('fuel was burnt on many ticks', ticks > 10_000, `${ticks} ticks`);
check('EF <= EF_max on every tick', overrun === 0, `max EF ${maxEf.toFixed(1)} MJ/h, smallest margin ${worstMargin.toFixed(2)} MJ/h, over EF_max on ${overrun} ticks`);
check('the fuel mass fell by exactly the fuel burnt', Math.abs(fuel0 - fuel1 - burntKg) < 1e-9, `fell ${(fuel0 - fuel1).toFixed(6)} kg, burnt ${burntKg.toFixed(6)} kg, ${((fuel0 - fuel1) / LAPS).toFixed(3)} kg per lap`);
check('the burn per lap leaves a margin over 58 laps in the start fuel', burntKg > 0 && (burntKg / LAPS) * 58 < fuel0, `${(burntKg / LAPS).toFixed(3)} kg per lap x 58 = ${((burntKg / LAPS) * 58).toFixed(1)} kg of ${fuel0} kg; start-fuel margin ${(fuel0 - (burntKg / LAPS) * 58).toFixed(1)} kg`);
if (failed) process.exit(1);
console.log('\nverify-fuel-run: all checks passed');
