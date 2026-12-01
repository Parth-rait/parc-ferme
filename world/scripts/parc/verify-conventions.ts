/**
 * Parc Fermé W1-f: the World-Lab conventions fixture, read by the World side.
 *
 *   node --disable-warning=THREE_CJS_DEPRECATED --import tsx scripts/parc/verify-conventions.ts
 *
 * Reads contracts/fixtures/conventions_v0_1.json (also read by tests/lab/test_conventions_fixture.py) and checks:
 *   - the energy ledger, recomputed here as VehiclePhysics.ts:3420-3439 does it per step, written independently (nothing
 *     is imported from the World for the arithmetic), against the fixture's expected values;
 *   - E_final - E_initial = E_harvest_stored - E_deploy_withdrawn on the fixture;
 *   - lap counting from lights out (standing start, distance L + grid offset, timing-line reset), the distance
 *     definition, and which lap carries a hypothetical stop;
 *   - the World's own configuration and track pack equal the fixture's reference values (read-only imports).
 * The Python side checks the same expected values, so the two agree through the fixture.
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { F12026_CAR_CONFIG } from '../../src/lib/sim/f12026-car/F12026CarConfig';

const WORLD = resolve(__dirname, '..', '..');
const fixture = JSON.parse(readFileSync(resolve(WORLD, '..', 'contracts', 'fixtures', 'conventions_v0_1.json'), 'utf8'));
const failures: string[] = [];
const check = (name: string, ok: boolean, detail = '') => {
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name.padEnd(80)} ${detail}`);
  if (!ok) failures.push(name);
};
const tol = fixture.tolerances as { energy_j: number; distance_m: number; time_s: number };
const near = (a: number, b: number, t: number) => Number.isFinite(a) && Math.abs(a - b) <= t;
const allNear = (a: number[], b: number[], t: number) => a.length === b.length && a.every((x, i) => near(x, b[i], t));

// ---- energy ledger
const L = fixture.energy_ledger;
const inp = L.inputs;
interface Rec { applied: number; energy: number; lapD: number; lapH: number; spill: number }
function replay(): Rec[] {
  let energy: number = inp.store_start_j;
  let lapD = 0;
  let lapH = 0;
  const out: Rec[] = [];
  (L.steps as { k: number; shaft_power_w: number }[]).forEach((s, k) => {
    let applied = s.shaft_power_w;
    let spill = 0;
    if (applied > 0) {
      const room = Math.min(inp.deploy_cap_per_lap_store_side_j + inp.extra_deploy_j - lapD, energy);
      const want = (applied / inp.deploy_efficiency) * inp.dt_s;
      if (want > room) applied *= Math.max(0, room) / want;
      const e = (applied / inp.deploy_efficiency) * inp.dt_s;
      energy = Math.max(0, energy - e);
      lapD += e;
    } else if (applied < 0) {
      const e = -applied * inp.harvest_efficiency * inp.dt_s;
      let next = energy + e;
      if (next > inp.store_max_j) {
        spill = next - inp.store_max_j;
        next = inp.store_max_j;
      }
      energy = next;
      lapH += e;
    }
    out.push({ applied, energy, lapD, lapH, spill });
    if (k === inp.timing_line_crossed_after_step) {
      lapD = 0;
      lapH = 0;
    }
  });
  return out;
}
const got = replay();
const exp = L.expected as { k: number; applied_shaft_power_w: number; energy_j: number; lap_deploy_j: number; lap_harvest_j: number; spilled_harvest_j: number }[];
check('ledger: one expected row per step', got.length === exp.length && exp.length === L.steps.length, `${got.length} steps`);
exp.forEach((e, k) => {
  const g = got[k];
  check(`ledger step ${k}: applied power, store, lap counters, spill`,
    near(g.applied, e.applied_shaft_power_w, tol.energy_j) && near(g.energy, e.energy_j, tol.energy_j) && near(g.lapD, e.lap_deploy_j, tol.energy_j) && near(g.lapH, e.lap_harvest_j, tol.energy_j) && near(g.spill, e.spilled_harvest_j, tol.energy_j),
    `store ${g.energy.toFixed(3)} J, lapD ${g.lapD.toFixed(3)}, lapH ${g.lapH.toFixed(3)}`);
});
{
  const cut = inp.timing_line_crossed_after_step as number;
  const deploy = got[cut].lapD + got[got.length - 1].lapD;
  const harvest = got[cut].lapH + got[got.length - 1].lapH;
  const spilled = got.reduce((a, r) => a + r.spill, 0);
  const delta = got[got.length - 1].energy - inp.store_start_j;
  check('conservation: E_final - E_initial = E_harvest_stored - E_deploy_withdrawn', near(delta, harvest - spilled - deploy, tol.energy_j), `${delta} J vs ${harvest - spilled - deploy} J (tolerance ${tol.energy_j} J)`);
  const c = L.expected_conservation;
  check('conservation: totals equal the fixture', near(delta, c.energy_final_minus_initial_j, tol.energy_j) && near(harvest, c.harvest_counters_total_j, tol.energy_j) && near(spilled, c.spilled_total_j, tol.energy_j) && near(harvest - spilled, c.harvest_stored_total_j, tol.energy_j) && near(deploy, c.deploy_withdrawn_total_j, tol.energy_j));
  check('store stays within [0, store_max_j] on every step', got.every((r) => r.energy >= 0 && r.energy <= inp.store_max_j));
}

// ---- lap clock
{
  const lc = fixture.lap_clock;
  const e = lc.expected;
  const Lm = lc.inputs.track_length_m as number;
  let dist = lc.inputs.grid_lap_position_m > Lm / 2 ? lc.inputs.grid_lap_position_m - Lm : lc.inputs.grid_lap_position_m;
  check('lap clock: start distance is behind the line (s - L)', near(dist, e.start_distance_m, tol.distance_m) && near(-dist, e.grid_offset_m, tol.distance_m));
  const dists: number[] = [];
  const laps: number[] = [];
  const pos: number[] = [];
  const completions: number[] = [];
  let lapsDone = 0;
  for (let k = 0; k < lc.inputs.frames; k++) {
    if (k > 0) {
      dist += lc.inputs.advance_per_frame_m;
      const n = Math.floor(dist / Lm);
      if (n > lapsDone) {
        lapsDone = n;
        completions.push(k);
      }
    }
    dists.push(dist);
    laps.push(lapsDone);
    pos.push(((dist % Lm) + Lm) % Lm);
  }
  check('lap clock: race distance per frame', allNear(dists, e.distance_m, tol.distance_m));
  check('lap clock: laps done per frame', JSON.stringify(laps) === JSON.stringify(e.laps_done));
  check('lap clock: lap position resets at the timing line', allNear(pos, e.lap_position_m, tol.distance_m));
  check('lap clock: completion frames', JSON.stringify(completions) === JSON.stringify(e.completion_frames));
  const times = completions.map((k) => k * lc.inputs.frame_dt_s);
  const lapTimes = times.map((t: number, i: number) => t - (i === 0 ? 0 : times[i - 1]));
  check('lap clock: completion times and lap times (lap 1 from lights out)', allNear(times, e.completion_race_time_s, tol.time_s) && allNear(lapTimes, e.lap_time_s, tol.time_s));
  check('lap clock: sum of lap times equals the last completion time', near(lapTimes.reduce((a, b) => a + b, 0), e.sum_lap_time_s, tol.time_s) && near(times[times.length - 1], e.sum_lap_time_s, tol.time_s));
  check('lap 1 nominal distance is L + grid offset, later laps L', allNear([Lm + e.grid_offset_m, Lm], e.nominal_lap_distance_m, tol.distance_m));
}

// ---- stop rule
{
  const r = fixture.stop_rule;
  const Lm = r.inputs.track_length_m as number;
  const lapOf = (d: number) => Math.floor(d / Lm) + 1;
  const entry = r.inputs.pit_entry_lap_position_m as number;
  const exit = Lm + r.inputs.pit_exit_lap_position_m;
  const e = r.expected;
  check('stop: entry and exit laps; out-lap is the lap after the in-lap', lapOf(entry) === e.pit_entry_lap && e.pit_entry_lap === e.in_lap && lapOf(exit) === e.pit_exit_lap && e.out_lap === e.in_lap + 1 && entry === e.entry_distance_m && exit === e.exit_distance_m);
  check('stop: the timing line is crossed inside the pit lane', (entry < Lm && Lm < exit) === e.line_crossed_in_pit_lane);
  for (const v of r.inputs.variants as { name: string; box_lap_position_m: number }[]) {
    const bd = (v.box_lap_position_m < entry ? Lm : 0) + v.box_lap_position_m;
    check(`stop: stationary lap with ${v.name}; the stop stays on the entry lap`, bd === e.variants[v.name].box_distance_m && lapOf(bd) === e.variants[v.name].stationary_lap && e.pit_entry_lap === 1);
  }
}

// ---- the World itself (read-only)
{
  const ref = fixture.world_reference;
  const ers = F12026_CAR_CONFIG.ers;
  check('World config: car profile equals the fixture car_profile (fixture values are for this profile only)', F12026_CAR_CONFIG.screenName === fixture.car_profile && fixture.car_profile === ref.car_profile, `${F12026_CAR_CONFIG.screenName}`);
  check('fixture conventions_version is major.minor (contract pattern)', /^\d+\.\d+$/.test(fixture.conventions_version), fixture.conventions_version);
  check('World config: deploy efficiency equals the fixture', ers.deployEfficiency === ref.deploy_efficiency && ers.deployEfficiency === inp.deploy_efficiency, `${ers.deployEfficiency}`);
  check('World config: harvest efficiency equals the fixture', ers.harvestEfficiency === ref.harvest_efficiency && ers.harvestEfficiency === inp.harvest_efficiency, `${ers.harvestEfficiency}`);
  check('World config: store window and per-lap caps equal the fixture', ers.ERS_MAX_CHARGE === ref.ers_store_max_j && ers.ERS_MAX_CHARGE === inp.store_max_j && ers.deployPerLapJ === ref.deploy_cap_per_lap_store_side_j && ers.deployPerLapJ === inp.deploy_cap_per_lap_store_side_j && ers.harvestPerLapJ === ref.harvest_cap_per_lap_store_side_j, `${ers.ERS_MAX_CHARGE} / ${ers.deployPerLapJ} / ${ers.harvestPerLapJ}`);
  const track = JSON.parse(readFileSync(resolve(WORLD, ref.track_file), 'utf8'));
  check('World track pack: length, grid slot 1 and pit lane positions equal the fixture',
    track.metadata.lengthMeters === ref.track_length_m && track.spawnGrid[0].s === ref.grid_slot1_s_m && track.pitLane.entryS === ref.pit_entry_s_m && track.pitLane.exitS === ref.pit_exit_s_m,
    `${track.metadata.lengthMeters} / ${track.spawnGrid[0].s} / ${track.pitLane.entryS} / ${track.pitLane.exitS}`);
  check('fixture grid offset equals track length minus grid slot 1', near(ref.track_length_m - ref.grid_slot1_s_m, fixture.lap_clock.expected.grid_offset_m, tol.distance_m));
}

if (failures.length > 0) {
  console.log(`\n${failures.length} check(s) FAILED:\n  ${failures.join('\n  ')}`);
  process.exit(1);
}
console.log('\nall conventions checks passed');
