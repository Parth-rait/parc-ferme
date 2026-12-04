/**
 * Reproduction and check (W3 stream 2): a marshal-recovered car must drive away, with the tyres kept (recoveryKeepsTyres) or not.
 *   node --disable-warning=THREE_CJS_DEPRECATED --import tsx scripts/parc/verify-pit-recovery.ts [keep|new]
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { getActiveTrackData, setActiveTrack, type RawTrackJson } from '../../src/lib/track-data';
import { F12026CarSim } from '../../src/lib/sim/f12026-car/F12026CarSim';
import { AI_DRIVERS, AiOpponentField } from '../../src/lib/sim/ai-opponents';
import { TrackEnvironment } from '../../src/lib/sim/track-environment';
import { DEFAULT_SESSION_CONDITIONS } from '../../src/lib/sim/weather';
import { loadGlbGeometry } from '../lib/glb-geometry';
import { worldPitCars } from './pit-stop';

process.chdir(resolve(__dirname, '..', '..'));
const keep = (process.argv[2] ?? 'keep') === 'keep';
/** third argument: tyre wear fraction (0..1) put on all four wheels when the stall is forced; the 58-lap race runs hards to about 1 */
const wearFraction = process.argv[3] === undefined ? 0 : Number(process.argv[3]);
const trackId = 'rwanda_official_short';
setActiveTrack(trackId, JSON.parse(readFileSync(`public/tracks/${trackId}/track_data.json`, 'utf8')) as RawTrackJson);
const track = getActiveTrackData(1200);
const root = loadGlbGeometry(`public${track.meshUrl}`);
const env = new TrackEnvironment(track, { ...DEFAULT_SESSION_CONDITIONS, weather: 'clear' });
const field = new AiOpponentField(track, new F12026CarSim(track, root), AI_DRIVERS.slice(0, 3), env, { skill: 70, seed: 1, learning: false, spectate: true, trackId, gridOrder: 'pace', damage: 'reduced' });
field.raceLaps = 3;
field.startRace(true);
(field as unknown as { recoveryKeepsTyres: boolean }).recoveryKeepsTyres = keep;
const cars = worldPitCars(field);
const victim = cars[1] as unknown as typeof cars[number] & { control: { stall(): void; needsMarshal: boolean; mode: string }; stats: { marshalRecoveries: number } };
const DT = 1 / 120;
let t = 0;
let forced = false;
let tForce = 0;
const log: string[] = [];
while (t < 140) {
  env.update(DT, field.sims());
  field.update(DT);
  t += DT;
  if (!forced && t > 25) {
    forced = true;
    tForce = t;
    victim.control.stall();
    victim.control.needsMarshal = true; // as after MARSHAL_AFTER_S stuck
    if (wearFraction > 0) for (const w of (victim.sim as unknown as F12026CarSim).vehicle.wheels) w.wear = wearFraction;
    log.push(`t=${t.toFixed(1)} forced stall at s=${victim.sim.sMeters.toFixed(0)} keep=${keep}`);
  }
  if (forced && Math.round((t - tForce) * 120) % 600 === 0 && t - tForce < 100) {
    log.push(`  +${(t - tForce).toFixed(0)}s mode=${victim.control.mode} v=${victim.sim.vxMs.toFixed(1)} s=${victim.sim.sMeters.toFixed(0)} recoveries=${victim.stats.marshalRecoveries} needs=${victim.control.needsMarshal}`);
  }
}
console.log(log.join('\n'));
const moving = victim.sim.vxMs > 15;
console.log(moving ? 'PASS: the recovered car drove away' : 'FAIL: the recovered car is stuck');
process.exit(moving ? 0 : 1);
