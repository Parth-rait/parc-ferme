/**
 * Parc Fermé diagnostic: how far is the car the rules profile races from the car the AI plans for?
 *
 *   node --disable-warning=THREE_CJS_DEPRECATED --import tsx scripts/parc/diag-ggv.ts [--speeds 25,45,65] [--fuel 84] [--wear 0..1] [--rules on|off]
 *
 * The AI plans its corner and braking speeds from the fixed g-g-v table in src/lib/sim/ai/ggv.ts (measured 2026-11-07 on the stock
 * f12026-car, warm tyres, 35 kg of fuel, new tyres). This measures the same lateral and braking limits (scripts/ai/measure-ggv.ts's
 * method, flat pad) on the car as a rules_2026_v1 race runs it: the start fuel the profile installs (ASSUMED 84 kg) and, with --wear,
 * a tyre set worn to that fraction. It prints the ratio to the planned table: a ratio under the planned grip share
 * (0.97 x pace^2 x ..., i.e. 0.81 to 0.92 for the field) means the plan asks for more than the car has.
 * Results are MODELLED (World physics on a flat pad).
 */
import { F12026CarSim } from '../../src/lib/sim/f12026-car/F12026CarSim';
import { GGV_TABLES } from '../../src/lib/sim/ai/ggv';
import { createFlatTestTrack } from '../lib/flat-track';
import { steadyRamp } from '../lib/handling-tests';
import { loadRulesProfile } from './rules-profile';

const argv = process.argv.slice(2);
const opt = (n: string, d: string): string => {
  const i = argv.indexOf(`--${n}`);
  return i >= 0 && argv[i + 1] !== undefined ? argv[i + 1] : d;
};
const speeds = opt('speeds', '15,25,35,45,55,65,75,85').split(',').map(Number);
const rulesMode = opt('rules', 'on');
const fuel = opt('fuel', '');
const wear = Number(opt('wear', '0'));
const pad = createFlatTestTrack(40_000, 3000);
const DT = 1 / 240;
const rp = rulesMode === 'on' ? loadRulesProfile() : null;
const startFuel = fuel === '' ? Number((rp?.facts as Record<string, number> | undefined)?.race_start_fuel_kg ?? 35) : Number(fuel);

function make(): F12026CarSim {
  const car = new F12026CarSim(pad, null, rp?.profile);
  if (rp) {
    rp.install(car);
    if (fuel !== '') {
      const chassis = (car as unknown as { chassis: Parameters<F12026CarSim['applyChassisSetup']>[0] }).chassis;
      car.applyChassisSetup({ ...chassis, fuelDeltaKg: startFuel - 35 });
    }
  }
  if (wear > 0) {
    // a teleport resets the tyres (wear 0), so the wear is set again after every teleport
    const tp = car.teleportToDistance.bind(car);
    car.teleportToDistance = ((...a: Parameters<F12026CarSim['teleportToDistance']>) => {
      tp(...a);
      for (const w of car.vehicle.wheels) w.wear = wear;
    }) as F12026CarSim['teleportToDistance'];
  }
  return car;
}

function brakeG(vMs: number): number {
  const car = make();
  car.assistPreset = 'semi_pro';
  car.autoGearbox = true;
  car.teleportToDistance(1500, vMs, 0);
  for (let t = 0; t < 1.0; t += DT) car.step(DT, { throttle: 0.6 * (vMs / 90) + 0.2, analogSteer: 0 });
  car.teleportToDistance(car.sMeters, vMs, 0);
  for (let t = 0; t < 0.3; t += DT) car.step(DT, { throttle: 0.6 * (vMs / 90) + 0.2, analogSteer: 0 });
  let t = 0;
  let v0 = car.vxMs;
  for (; t < 0.15 + 0.35; t += DT) {
    if (t < 0.15) v0 = car.vxMs;
    car.step(DT, { brake: 1, analogSteer: 0 });
  }
  return -((car.vxMs - v0) / 0.35 / 9.81);
}

const table = GGV_TABLES['f12026-car'];
const lerp = (xs: readonly number[], ys: readonly number[], x: number): number => {
  if (x <= xs[0]) return ys[0];
  for (let i = 1; i < xs.length; i++) if (x <= xs[i]) return ys[i - 1] + ((ys[i] - ys[i - 1]) * (x - xs[i - 1])) / (xs[i] - xs[i - 1]);
  return ys[ys.length - 1];
};
console.log(`car: rules ${rulesMode}, fuel ${startFuel} kg, tyre wear ${wear}; planned table = stock car, 35 kg, new tyres`);
console.log('speed  lat_g(meas)  lat_g(plan)  ratio   brake_g(meas)  brake_g(plan)  ratio');
for (const v of speeds) {
  const lat = steadyRamp(make, v, 10).maxG;
  const br = brakeG(v);
  const pl = lerp(table.speedsMs, table.latG, v);
  const pb = lerp(table.speedsMs, table.brakeG, v);
  console.log(`${String(v).padStart(5)}  ${lat.toFixed(3).padStart(11)}  ${pl.toFixed(3).padStart(11)}  ${(lat / pl).toFixed(3)}  ${br.toFixed(3).padStart(13)}  ${pb.toFixed(3).padStart(13)}  ${(br / pb).toFixed(3)}`);
}
