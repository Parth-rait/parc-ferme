/**
 * Checks the five W2 rules hooks that Parc Fermé added to VehiclePhysics.ts and F12026CarSim.ts (PROPOSED_PATCHES.diff, T5).
 *
 *   npx tsx scripts/parc/verify-rules-hooks.ts
 *
 * Off means off: with no hook set, and with identity hooks installed, a two-car race gives byte-identical reports. With
 * a hook set it does what the diff says. The race hashes with hooks unset (seed 1 dcad55fe..., seed 2 bb75c5d6...) are
 * checked by verify-race-canonical.ts, verify-race-export.ts and tests/world/test_engine.py.
 * The hooks are reached through a cast, so this file also compiles against the unpatched sources and fails there.
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { DEFAULT_TRACK_ID, getActiveTrackData, setActiveTrack, type RawTrackJson } from '../../src/lib/track-data';
import { F12026CarSim } from '../../src/lib/sim/f12026-car/F12026CarSim';
import { AI_DRIVERS, AiOpponentField } from '../../src/lib/sim/ai-opponents';
import { TrackEnvironment } from '../../src/lib/sim/track-environment';
import { DEFAULT_SESSION_CONDITIONS } from '../../src/lib/sim/weather';
import { loadGlbGeometry } from '../lib/glb-geometry';
import { createFlatTestTrack } from '../lib/flat-track';
import { canonicalJson } from './rules-adapter';

let failed = 0;
function check(name: string, ok: boolean, detail = ''): void {
  console.log(`${ok ? 'ok  ' : 'FAIL'} ${name}${detail ? ' (' + detail + ')' : ''}`);
  if (!ok) failed++;
}

interface Hooks {
  ersCapDcW?: (speedKmh: number, progress: number, mode: string) => number;
  ersBus?: { motorDeploy: number; storeDeploy: number; motorHarvest: number; storeHarvest: number; controllerFactor: number };
  extraEnergyIsRecharge: boolean;
  iceFuelFlowCapW?: (rpm: number, iceCrankW: number) => number;
  busPeak: { deployW: number; harvestW: number };
  ersEnergyJ: number;
  lapDeployJ: number;
  lapHarvestJ: number;
}
type Sim = F12026CarSim;
const hooks = (c: F12026CarSim): Hooks => c.vehicle as unknown as Hooks;
const DT = 1 / 120;
const pad = createFlatTestTrack(40_000, 3000);

function padCar(mode = 'PSH', speed = 60): Sim {
  const car = new F12026CarSim(pad) as Sim;
  (car as unknown as { assistPreset: string }).assistPreset = 'semi_pro';
  car.autoGearbox = true;
  car.setLiveTuner({ ersMode: mode });
  car.teleportToDistance(1500, speed, 0);
  return car;
}
function run(car: F12026CarSim, seconds: number, input: { throttle?: number; brake?: number }, each?: (c: F12026CarSim) => void): void {
  for (let t = 0; t < seconds; t += DT) {
    car.step(DT, { ...input, analogSteer: 0 });
    each?.(car);
  }
}

// ---- defaults ---------------------------------------------------------------------------------------------------------
const base = padCar();
const h0 = hooks(base);
check('hooks default to off', h0.ersCapDcW === undefined && h0.ersBus === undefined && h0.iceFuelFlowCapW === undefined && h0.extraEnergyIsRecharge === false && base.fuelBurnKgS === undefined && h0.busPeak?.deployW === 0 && h0.busPeak?.harvestW === 0);

// ---- H1: the DC cap ---------------------------------------------------------------------------------------------------
/** Largest MGU-K power over the whole run, and over the last second only (after the turbo has spooled) */
function maxMguk(c: F12026CarSim): { all: number; steady: number } {
  const r = { all: 0, steady: 0 };
  let n = 0;
  run(c, 2.5, { throttle: 1 }, (x) => {
    n++;
    r.all = Math.max(r.all, x.telemetry.mgukPowerKw);
    if (n * DT > 1.5) r.steady = Math.max(r.steady, x.telemetry.mgukPowerKw);
  });
  return r;
}
const freeKw = maxMguk(padCar()).all;
const cappedCar = padCar();
hooks(cappedCar).ersCapDcW = () => 100_000;
const capped = maxMguk(cappedCar);
check('H1: a 100 kW cap holds steady deployment at or under 100 kW; unhooked it is far higher', capped.steady <= 100.5 && freeKw > 250, `steady ${capped.steady.toFixed(2)} kW, free ${freeKw.toFixed(1)} kW`);
// The second DC cap (after the turbo-lag torque fill) closes the old gap. The +0.37 kW over 100 is the cap's omega at the start of a 0.5 ms
// sub-step against the omega at its end (the power is counted after the engine speed moved), so the tolerance stays 0.5 kW.
check('H1: no deployment above the cap at any step (the cap also bounds the turbo-lag torque fill)', capped.all <= 100.5, `peak ${capped.all.toFixed(2)} kW against a 100 kW cap`);
const factorCar = padCar();
hooks(factorCar).ersCapDcW = () => 100_000;
hooks(factorCar).ersBus = { motorDeploy: Math.sqrt(0.95), storeDeploy: Math.sqrt(0.95), motorHarvest: Math.sqrt(0.92), storeHarvest: Math.sqrt(0.92), controllerFactor: 0.97 };
const factorKw = maxMguk(factorCar).steady;
check('H1: with ersBus the steady shaft-side target is controllerFactor x the DC cap', factorKw <= 97.5 && factorKw > 90, `${factorKw.toFixed(2)} kW`);

// ---- H4: the ICE ceiling -----------------------------------------------------------------------------------------------
function maxIce(c: F12026CarSim): number {
  let m = 0;
  run(c, 1.5, { throttle: 1 }, (x) => (m = Math.max(m, x.telemetry.icePowerKw)));
  return m;
}
const iceFree = maxIce(padCar('RAC'));
const iceCar = padCar('RAC');
hooks(iceCar).iceFuelFlowCapW = () => 150_000;
const iceCapped = maxIce(iceCar);
check('H4: a 150 kW ICE ceiling lowers ICE power well below the free value', iceCapped < 0.7 * iceFree && iceCapped < 175, `capped ${iceCapped.toFixed(0)} kW, free ${iceFree.toFixed(0)} kW`);

// ---- H5: fuel burn ------------------------------------------------------------------------------------------------------
const fuelCar = padCar('RAC');
const fuel0 = fuelCar.telemetry.fuelKg;
fuelCar.fuelBurnKgS = () => 0.05;
let crankArg = Number.NaN;
const burn = fuelCar.fuelBurnKgS;
fuelCar.fuelBurnKgS = (rpm: number, w: number, throttle: number) => {
  if (throttle > 0.99) crankArg = w;
  return burn ? burn(rpm, w, throttle) : 0.05;
};
run(fuelCar, 2, { throttle: 1 });
check('H5: the ICE crank power given to the fuel-burn hook is finite and positive at full throttle', Number.isFinite(crankArg) && crankArg > 0, `argument ${crankArg}`);
check('H5: the fuel-burn hook sets the burn (0.05 kg/s for 2 s)', Math.abs(fuel0 - fuelCar.telemetry.fuelKg - 0.1) < 0.02, `${(fuel0 - fuelCar.telemetry.fuelKg).toFixed(3)} kg`);

// ---- H3: the extra 0.5 MJ is recharge allowance with the flag on --------------------------------------------------------------
function granted(c: Sim): void {
  (c as unknown as { overtake: { extraDeployJ: () => number } }).overtake.extraDeployJ = () => 500_000;
}
function harvestGain(flag: boolean): number {
  const c = padCar('RAC', 70);
  granted(c);
  hooks(c).extraEnergyIsRecharge = flag;
  hooks(c).ersEnergyJ = 2_000_000; // not full: a full store stops harvest by itself
  hooks(c).lapHarvestJ = 8_600_000; // over the 8.5 MJ limit, under 9.0
  const before = hooks(c).lapHarvestJ;
  run(c, 0.6, { brake: 1 });
  return hooks(c).lapHarvestJ - before;
}
function deployGain(flag: boolean): number {
  const c = padCar('PSH', 60);
  granted(c);
  hooks(c).extraEnergyIsRecharge = flag;
  hooks(c).lapDeployJ = 9_200_000; // over the 9 MJ allowance, under 9.5
  const before = hooks(c).lapDeployJ;
  run(c, 0.6, { throttle: 1 });
  return hooks(c).lapDeployJ - before;
}
check('H3: flag off, an extra grant raises the DEPLOY allowance and not the recharge one', harvestGain(false) === 0 && deployGain(false) > 1000, `harvest +${harvestGain(false)}, deploy +${deployGain(false).toFixed(0)} J`);
check('H3: flag on, the same grant raises the RECHARGE allowance and not the deploy one', harvestGain(true) > 1000 && deployGain(true) === 0, `harvest +${harvestGain(true).toFixed(0)}, deploy +${deployGain(true)} J`);

// ---- H2: DC-bus counters, same store trace -------------------------------------------------------------------------------------
function storeRun(bus: boolean): { store: number[]; dep: number; har: number; peak: { deployW: number; harvestW: number } } {
  const c = padCar('PSH', 60);
  if (bus) hooks(c).ersBus = { motorDeploy: Math.sqrt(0.95), storeDeploy: Math.sqrt(0.95), motorHarvest: Math.sqrt(0.92), storeHarvest: Math.sqrt(0.92), controllerFactor: 1 };
  const store: number[] = [];
  const rec = (x: F12026CarSim): void => void store.push(hooks(x).ersEnergyJ);
  run(c, 3, { throttle: 1 }, rec);
  run(c, 2, { brake: 1 }, rec);
  return { store, dep: hooks(c).lapDeployJ, har: hooks(c).lapHarvestJ, peak: { ...hooks(c).busPeak } };
}
const legacy = storeRun(false);
const viaBus = storeRun(true);
const maxDiff = Math.max(...legacy.store.map((s, i) => Math.abs(s - viaBus.store[i])));
check('H2: with split efficiencies whose products are 0.95 and 0.92 the STORE trace equals the legacy one', maxDiff < 0.05, `max ${maxDiff.toExponential(2)} J over ${legacy.store.length} frames`);
check('H2: the deploy counter is the bus energy: legacy store-side counter x sqrt(0.95)', Math.abs(viaBus.dep / (legacy.dep * Math.sqrt(0.95)) - 1) < 1e-6, `${viaBus.dep.toFixed(1)} vs ${(legacy.dep * Math.sqrt(0.95)).toFixed(1)}`);
check('H2: the harvest counter is the bus energy: legacy store-side counter / sqrt(0.92)', Math.abs(viaBus.har / (legacy.har / Math.sqrt(0.92)) - 1) < 1e-6, `${viaBus.har.toFixed(1)} vs ${(legacy.har / Math.sqrt(0.92)).toFixed(1)}`);
check('H2: busPeak records the largest bus power (deploy under 350 kW / sqrt(0.95), harvest above zero)', viaBus.peak.deployW > 1e5 && viaBus.peak.deployW <= 350_000 / Math.sqrt(0.95) + 1 && viaBus.peak.harvestW > 1e4, `${viaBus.peak.deployW.toFixed(0)} W / ${viaBus.peak.harvestW.toFixed(0)} W`);

// ---- off means off: a two-car race with no hook and with identity hooks -------------------------------------------------------
const WORLD = resolve(__dirname, '..', '..');
process.chdir(WORLD);
setActiveTrack(DEFAULT_TRACK_ID, JSON.parse(readFileSync(`public/tracks/${DEFAULT_TRACK_ID}/track_data.json`, 'utf8')) as RawTrackJson);
const track = getActiveTrackData(1200);
const root = loadGlbGeometry(`public${track.meshUrl}`);
function race(identity: boolean): string {
  const template = new F12026CarSim(track, root);
  const env = new TrackEnvironment(track, { ...DEFAULT_SESSION_CONDITIONS, weather: 'clear' });
  const field = new AiOpponentField(track, template, AI_DRIVERS.slice(0, 2), env, { skill: 70, seed: 1, learning: false, spectate: true, trackId: DEFAULT_TRACK_ID, gridOrder: 'pace', damage: 'off' });
  field.raceLaps = 1;
  if (identity) {
    for (const s of field.sims()) {
      const sim = s as Sim;
      const v = hooks(sim);
      v.ersCapDcW = () => Number.POSITIVE_INFINITY;
      v.iceFuelFlowCapW = () => Number.POSITIVE_INFINITY;
      v.extraEnergyIsRecharge = false;
      const mapMult = (): number => {
        const m = (sim.vehicle as unknown as { engineMap: number }).engineMap;
        return m === 1 ? 1.04 : m === 2 ? 1.0 : m === 3 ? 0.96 : m === 4 ? 0.9 : 0.85;
      };
      sim.fuelBurnKgS = (_rpm: number, _w: number, throttle: number) => 0.0278 * mapMult() * throttle;
    }
  }
  field.startRace(true);
  let t = 0;
  while (field.phase !== 'finished' && t < 30 + 180) {
    env.update(DT, field.sims());
    field.update(DT);
    t += DT;
  }
  return canonicalJson(field.report());
}
const plain = race(false);
const ident = race(true);
check('off means off: the field report is byte-identical with identity hooks installed', plain === ident, `${plain.length} bytes`);

if (failed) {
  console.log(`\n${failed} check(s) failed`);
  process.exit(1);
}
console.log(`\nverify-rules-hooks: all checks passed`);
