/**
 * Parc Fermé W2 T6: the DC-bus energy counting convention (conventions 0.2), read by the World side.
 *
 *   node --disable-warning=THREE_CJS_DEPRECATED --import tsx scripts/parc/verify-conventions-v02.ts
 *
 * Reads contracts/fixtures/conventions_v0_2.json (also read by tests/lab/test_conventions_fixture_v02.py), recomputes the
 * DC-bus ledger the way VehiclePhysics.updateStoreOnDcBus does it, written independently (nothing from the World is
 * imported for the arithmetic), and checks the expected values and the conservation relation. It then reads the rules
 * profile and the car config (read-only) and checks that the fixture's efficiencies are the profile's and multiply to the
 * car's own round trips.
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { F12026_CAR_CONFIG } from '../../src/lib/sim/f12026-car/F12026CarConfig';
import { loadRulesProfile } from './rules-profile';

const WORLD = resolve(__dirname, '..', '..');
const fx = JSON.parse(readFileSync(resolve(WORLD, '..', 'contracts', 'fixtures', 'conventions_v0_2.json'), 'utf8'));
const failures: string[] = [];
const check = (name: string, ok: boolean, detail = '') => {
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name.padEnd(82)} ${detail}`);
  if (!ok) failures.push(name);
};
const tol: number = fx.tolerances.energy_j;
const near = (a: number, b: number, t = tol) => Number.isFinite(a) && Math.abs(a - b) <= t;

const L = fx.energy_ledger;
const i = L.inputs;
interface Rec { applied: number; energy: number; lapD: number; lapH: number; spill: number }
const got: Rec[] = [];
{
  let energy: number = i.store_start_j;
  let lapD = 0;
  let lapH = 0;
  (L.steps as { shaft_power_w: number }[]).forEach((s, k) => {
    let applied = s.shaft_power_w;
    let spill = 0;
    if (applied > 0) {
      const room = Math.min(i.deploy_allowance_per_lap_j - lapD, energy * i.store_deploy_efficiency);
      const want = (applied / i.motor_deploy_efficiency) * i.dt_s;
      if (want > room) applied *= Math.max(0, room) / want;
      const bus = (applied / i.motor_deploy_efficiency) * i.dt_s;
      energy = Math.max(0, energy - bus / i.store_deploy_efficiency);
      lapD += bus;
    } else if (applied < 0) {
      const bus = -applied * i.motor_harvest_efficiency * i.dt_s;
      let next = energy + bus * i.store_harvest_efficiency;
      if (next > i.store_max_j) {
        spill = next - i.store_max_j;
        next = i.store_max_j;
      }
      energy = next;
      lapH += bus;
    }
    got.push({ applied, energy, lapD, lapH, spill });
    if (k === i.timing_line_crossed_after_step) {
      lapD = 0;
      lapH = 0;
    }
  });
}
check('fixture is conventions 0.2, counting point dc_bus, car profile f12026-car', fx.conventions_version === '0.2' && fx.energy_counting_point === 'dc_bus' && fx.car_profile === 'f12026-car');
const exp = L.expected as { k: number; applied_shaft_power_w: number; energy_j: number; lap_deploy_j: number; lap_harvest_j: number; spilled_harvest_j: number }[];
check('one expected row per step', got.length === exp.length && exp.length === L.steps.length, `${got.length} steps`);
exp.forEach((e, k) => {
  const g = got[k];
  check(`step ${k}: applied power, store, bus counters, spill`, near(g.applied, e.applied_shaft_power_w) && near(g.energy, e.energy_j) && near(g.lapD, e.lap_deploy_j) && near(g.lapH, e.lap_harvest_j) && near(g.spill, e.spilled_harvest_j), `store ${g.energy.toFixed(3)} J, lapD ${g.lapD.toFixed(3)}, lapH ${g.lapH.toFixed(3)}`);
});
{
  const cut = i.timing_line_crossed_after_step as number;
  const deploy = got[cut].lapD + got[got.length - 1].lapD;
  const harvest = got[cut].lapH + got[got.length - 1].lapH;
  const spilled = got.reduce((a, r) => a + r.spill, 0);
  const delta = got[got.length - 1].energy - i.store_start_j;
  const rhs = harvest * i.store_harvest_efficiency - spilled - deploy / i.store_deploy_efficiency;
  check('conservation at the bus: E_final - E_initial = harvest x storeHarvest - spill - deploy / storeDeploy', near(delta, rhs), `${delta} J vs ${rhs} J`);
  const c = L.expected_conservation;
  check('conservation totals equal the fixture', near(delta, c.energy_final_minus_initial_j) && near(harvest, c.harvest_bus_total_j) && near(deploy, c.deploy_bus_total_j) && near(spilled, c.spilled_total_j));
}
{
  const p = loadRulesProfile();
  const f = p.facts;
  check('fixture efficiencies are the rules profile split (the assumptions file)', f.ers_motor_deploy_efficiency_fraction === i.motor_deploy_efficiency && f.ers_store_deploy_efficiency_fraction === i.store_deploy_efficiency && f.ers_motor_harvest_efficiency_fraction === i.motor_harvest_efficiency && f.ers_store_harvest_efficiency_fraction === i.store_harvest_efficiency);
  const ers = F12026_CAR_CONFIG.ers;
  check('the split multiplies to the World round trips (0.95 deploy, 0.92 harvest) to 1e-12', Math.abs(i.motor_deploy_efficiency * i.store_deploy_efficiency - ers.deployEfficiency) < 1e-12 && Math.abs(i.motor_harvest_efficiency * i.store_harvest_efficiency - ers.harvestEfficiency) < 1e-12 && fx.world_reference.deploy_efficiency_round_trip === ers.deployEfficiency && fx.world_reference.harvest_efficiency_round_trip === ers.harvestEfficiency);
  check('the store window equals the fixture', ers.ERS_MAX_CHARGE === i.store_max_j && fx.world_reference.ers_store_max_j === ers.ERS_MAX_CHARGE);
  check('World config: car profile equals the fixture car_profile', F12026_CAR_CONFIG.screenName === fx.car_profile, F12026_CAR_CONFIG.screenName);
  check('the rules profile counts at the DC bus', f.energy_counting_point === fx.energy_counting_point);
}
if (failures.length > 0) {
  console.log(`\n${failures.length} check(s) FAILED:\n  ${failures.join('\n  ')}`);
  process.exit(1);
}
console.log('\nall DC-bus convention checks passed');
