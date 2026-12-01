/**
 * End-to-end check of the abstract pit stop on the real World (W3 stream 2): 3 cars, 3 laps, one stop on lap 2.
 *   node --disable-warning=THREE_CJS_DEPRECATED --import tsx scripts/parc/verify-pit-world.ts      (about 2 minutes)
 * Needs no inherited edit (the controller runs before field.update); the stuck-recovery hunk is checked at the sim level:
 * restorePose keeps the tyres, teleportToDistance gives a new set (that is the free tyre set the hunk removes).
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { getActiveTrackData, setActiveTrack, type RawTrackJson } from '../../src/lib/track-data';
import { F12026CarSim } from '../../src/lib/sim/f12026-car/F12026CarSim';
import { AI_DRIVERS, AiOpponentField } from '../../src/lib/sim/ai-opponents';
import { TrackEnvironment } from '../../src/lib/sim/track-environment';
import { DEFAULT_SESSION_CONDITIONS } from '../../src/lib/sim/weather';
import { loadGlbGeometry } from '../lib/glb-geometry';
import { PitController, derivePitConfig, loadPitDefaults, worldPitCars, type CarPlan } from './pit-stop';
import { buildPitsJson } from './export-pits';
import { legalityAfterRace } from './pit-plan';
import { tyreRulesFromDefaults } from './tyre-sets';

process.chdir(resolve(__dirname, '..', '..'));
let failed = 0;
const check = (name: string, ok: boolean, detail = ''): void => {
  if (!ok) failed++;
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${ok ? '' : ' ' + detail}`);
};

const trackId = 'rwanda_official_short';
const rawTrack = JSON.parse(readFileSync(`public/tracks/${trackId}/track_data.json`, 'utf8')) as RawTrackJson & { pitLane: { entryS: number; exitS: number } };
setActiveTrack(trackId, rawTrack);
const track = getActiveTrackData(1200);
const root = loadGlbGeometry(`public${track.meshUrl}`);
const LAPS = 3;
const env = new TrackEnvironment(track, { ...DEFAULT_SESSION_CONDITIONS, weather: 'clear' });
const field = new AiOpponentField(track, new F12026CarSim(track, root), AI_DRIVERS.slice(0, 3), env, { skill: 70, seed: 1, learning: false, spectate: true, trackId, gridOrder: 'pace', damage: 'reduced' });
field.raceLaps = LAPS;
field.startRace(true);

const defaults = loadPitDefaults();
const rules = tyreRulesFromDefaults(defaults as unknown as Record<string, number>);
const cfg = derivePitConfig({ totalLengthM: track.totalLengthM, pitLane: rawTrack.pitLane }, defaults, 80);
const cars = worldPitCars(field);
const pitCode = cars[0].code;
const plans = new Map<string, CarPlan>([[pitCode, { startSet: 'M1', stops: [{ lap: 2, setId: 'H1' }] }]]);
const ctl = new PitController(cfg, { plans, rules, raceLaps: LAPS, seed: 1 });
ctl.applyStartSets(cars);
const car0 = cars[0];
check('start set fitted: medium', car0.sim.tireCompound === 'medium');

const DT = 1 / 120;
let t = 0;
let lapsAtEntryFrame: number[] = [];
let wearBefore: number[] = [];
while (field.phase !== 'finished' && t < 30 + LAPS * 180) {
  const lapsBefore = car0.clock.lapsDone;
  const wasRemoved = car0.removed;
  ctl.beforeFrame(t, cars, null);
  if (!wasRemoved && car0.removed) wearBefore = Array.from(car0.sim.telemetry?.tireWearPct ?? []);
  env.update(DT, field.sims());
  field.update(DT);
  if (!wasRemoved && car0.removed) lapsAtEntryFrame = [lapsBefore, car0.clock.lapsDone];
  t += DT;
}
check('the race finished', field.phase === 'finished', `phase ${field.phase} at ${t}`);
const r = ctl.records[0];
check('one stop recorded for the planned car', ctl.records.length === 1 && r.car === pitCode && r.lap_entry === 2);
if (r) {
  check('lap ends at pit entry: the World lap counter went 1 -> 2 on the entry frame', lapsAtEntryFrame[0] === 1 && lapsAtEntryFrame[1] === 2, JSON.stringify(lapsAtEntryFrame));
  check('lane 27.0 s + stationary 2.5 s + hold = pit time', r.lane_time_s === 27 && r.stationary_s === 2.5 && Math.abs(r.lane_time_s + r.stationary_s + r.merge_hold_s - r.pit_time_s) < 1e-9, JSON.stringify([r.merge_hold_s, r.pit_time_s]));
  check('fuel and ERS store identical across the stop (frozen)', r.frozen.entry.fuel_kg === r.frozen.exit.fuel_kg && r.frozen.entry.ers_j === r.frozen.exit.ers_j, JSON.stringify([r.frozen.entry.fuel_kg, r.frozen.exit.fuel_kg, r.frozen.entry.ers_j, r.frozen.exit.ers_j]));
  check('old set had worn, the new set starts at zero wear', wearBefore.some((w) => w > 0) && r.frozen.exit.tyre_wear_pct.every((w) => w < 0.5), JSON.stringify([wearBefore, r.frozen.exit.tyre_wear_pct]));
  check('hard set on after the stop', car0.sim.tireCompound === 'hard');
  check('the pit jump was not counted as a stuck recovery (car.prevS re-set)', (cars[0] as unknown as { stats: { stuckRecoveries: number } }).stats.stuckRecoveries === 0);
  check('counterfactual measured from the car own lap 1', r.counterfactual.method === 'own_previous_lap_same_mode' && (r.counterfactual.time_s as number) > 4 && (r.counterfactual.time_s as number) < 20, JSON.stringify(r.counterfactual));
  console.log(`      pit time ${r.pit_time_s.toFixed(3)} s, counterfactual ${r.counterfactual.time_s?.toFixed(3)} s, loss ${r.loss.total_s?.toFixed(3)} s, hold ${r.merge_hold_s.toFixed(3)} s`);
}
const legality = legalityAfterRace(ctl.setHistory, new Map(cars.map((c) => [c.code, c.clock.finishTimeS !== null])), rules);
check('legality after the race: the planned car used two specs, no violation', (legality[pitCode] ?? []).length === 0, JSON.stringify(legality));
const doc = buildPitsJson({ track: trackId, cfg, controller: ctl, legality, assumed: {} });
check('pits.json builds', (doc.stops as unknown[]).length === 1);

// ---- the recovery hook's mechanism: restorePose keeps the tyres, teleportToDistance gives a new set
{
  const sim = cars[1].sim as unknown as F12026CarSim;
  const wear = (): number => Math.max(...Array.from(sim.telemetry.tireWearPct));
  const w0 = wear();
  const p = track.getSampleAtDistance(sim.sMeters);
  const b = p.binormal;
  const bl = Math.hypot(b.x, b.z) || 1;
  sim.restorePose({ x: p.position.x + (b.x / bl) * 0, z: p.position.z + (b.z / bl) * 0, yawRad: Math.atan2(p.tangent.x, p.tangent.z), speedMs: 0, s: sim.sMeters });
  const w1 = wear();
  sim.teleportToDistance(sim.sMeters, 0, 0);
  const w2 = wear();
  check('recovery: restorePose keeps the wear, teleportToDistance resets it (the free tyre set)', w0 > 0 && Math.abs(w1 - w0) < 1e-9 && w2 < w0, JSON.stringify([w0, w1, w2]));
}
console.log(failed === 0 ? 'ALL PASS' : `${failed} FAILED`);
process.exit(failed === 0 ? 0 : 1);
