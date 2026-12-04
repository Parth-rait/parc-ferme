/**
 * Parc Fermé: the optional traffic-safety hook (`--traffic-safety on`; off by default, and with it off nothing here runs).
 *
 * Why: in a 12-car World race the upstream AI crashes in a cascade (diag-stability.ts, .parc/handoff report): a car spins, brakes to
 * a stop on the racing line, and the pack behind, 1 to 5 m apart in the braking zones, cannot avoid it. This hook gives each car a
 * speed cap through the existing `RaceEventsHook.speedCapMs` lever (world/src is not edited): the field already takes the lower of
 * its own traffic cap and the hook's.
 *
 *   1. Local yellow. A hazard is a car that is spinning, stopped, retired, going backwards or slower than `hazard_speed_mps` on the
 *      road (after the first 10 s and the first 150 m, as the World's own rule). A car within `zone_length_m` behind a hazard is held
 *      to the speed from which it can still brake, at `brake_mps2`, to the zone ceiling by the hazard (beside it: `lateral_clear_m`
 *      away) or to a stop `stop_gap_m` short of it (in its lane), never below the creep floor.
 *   2. Green-flag anti-rear-end. A car closing on the nearest car ahead in its lane faster than `closing_trigger_mps`, within
 *      `gap_trigger_m`, is held to the braking-distance cap of the follow law (sc-arbiter.ts `gapLawCapMs`, the same law as the safety
 *      car) on the gap predicted one step ahead, so the nose-to-tail gap stays at least `min_gap_m`. A car clear to the side is passing,
 *      and a slower closing speed is racing: no cap, so slipstreaming and passes on straights are left alone.
 *   The cap falls by at most `max_cap_fall_mps2` per second and is released at once.
 *
 * Not done: "no overtaking in the zone". `RaceEventsHook.overtakingAllowed` is one flag for the whole field; a car held to the zone speed
 * does not pass on the straight, but it may still go round a hazard. All tuning is ASSUMED (config/world/traffic_safety_defaults.json).
 * Structural types only: no World code is imported.
 */
import { readFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { gapLawCapMs, type GapLaw } from './sc-arbiter';
import type { RaceEventsHookShape, HookCar } from './race-events-hook';

export const TRAFFIC_SAFETY_JSON = join(resolve(__dirname, '..', '..', '..'), 'config', 'world', 'traffic_safety_defaults.json');

export interface TrafficSafetyTuning {
  zoneLengthM: number;
  zoneCeilingMps: number;
  hazardSpeedMps: number;
  creepFloorMps: number;
  lateralClearM: number;
  closingTriggerMps: number;
  gapTriggerM: number;
  minGapM: number;
  stopGapM: number;
  brakeMps2: number;
  gainPerS: number;
  maxCapFallMps2: number;
  carLengthM: number;
  /** Wreck recovery only: how long a retired car stays a hazard before the marshals have cleared it (s) */
  marshalClearS: number;
}

const KEYS: Array<[keyof TrafficSafetyTuning, string]> = [
  ['zoneLengthM', 'zone_length_m'],
  ['zoneCeilingMps', 'zone_ceiling_mps'],
  ['hazardSpeedMps', 'hazard_speed_mps'],
  ['creepFloorMps', 'creep_floor_mps'],
  ['lateralClearM', 'lateral_clear_m'],
  ['closingTriggerMps', 'closing_trigger_mps'],
  ['gapTriggerM', 'gap_trigger_m'],
  ['minGapM', 'min_gap_m'],
  ['stopGapM', 'stop_gap_m'],
  ['brakeMps2', 'brake_mps2'],
  ['gainPerS', 'gain_per_s'],
  ['maxCapFallMps2', 'max_cap_fall_mps2'],
  ['carLengthM', 'car_length_m'],
  ['marshalClearS', 'marshal_clear_s'],
];

export function loadTrafficSafetyTuning(path = TRAFFIC_SAFETY_JSON): TrafficSafetyTuning {
  const doc = JSON.parse(readFileSync(path, 'utf8')) as { schema?: string; defaults?: Record<string, number>; entries?: Record<string, { status?: string }> };
  if (doc.schema !== 'parc.traffic-safety-defaults/1' || !doc.defaults || !doc.entries) throw new Error(`${path}: not a traffic-safety defaults file`);
  const out = {} as TrafficSafetyTuning;
  for (const [k, name] of KEYS) {
    const v = doc.defaults[name];
    if (typeof v !== 'number' || !Number.isFinite(v) || v <= 0) throw new Error(`${path}: ${name} must be a positive number`);
    if (doc.entries[name]?.status !== 'ASSUMED') throw new Error(`${path}: ${name} must be labelled ASSUMED with a source`);
    out[k] = v;
  }
  return out;
}

/** What the hook reads of a field car (the World's FieldCar has all of these at run time; bracket-free: they are public or typed by the caller) */
export interface TrafficCar extends HookCar {
  sim: { sMeters: number; vxMs: number; lateralOffsetM: number };
  retired?: boolean;
  distM: number;
  control?: { mode: string } | null;
}

export interface TrafficSafetyHook extends RaceEventsHookShape {
  /** Counters for the report: frames a cap was set, hazard episodes started, smallest nose-to-tail gap to a car ahead in lane seen */
  stats(): { capFrames: number; zoneFrames: number; rearFrames: number; hazardStarts: number; hazardFrames: number };
}

/**
 * `wreckRecovery` (default off: today's behaviour, every output unchanged): a retired car is a hazard only for `marshal_clear_s`
 * of race time after the hook first sees it retired; after that it is ignored here (no yellow zone, no car ahead). The exporter
 * removes the same car from the track at that time (race-export.ts `--wreck-recovery on`), so it is also out of everyone's way.
 */
export function createTrafficSafety(t: TrafficSafetyTuning, trackLengthM: number, opts: { wreckRecovery?: boolean } = {}): TrafficSafetyHook {
  const recovery = opts.wreckRecovery === true;
  const retiredSeenS = new Map<string, number>();
  const L = trackLengthM;
  const law: GapLaw = { targetGapM: 1, minGapM: t.minGapM, gain: t.gainPerS, comfortBrakeMps2: t.brakeMps2 };
  const caps = new Map<string, number>();
  const prev = new Map<string, number>();
  const wasHazard = new Set<string>();
  let lastT = -1;
  let capFrames = 0;
  let zoneFrames = 0;
  let rearFrames = 0;
  let hazardStarts = 0;
  let hazardFrames = 0;
  const ahead = (from: number, to: number): number => (((to - from) % L) + L) % L;

  return {
    update(raceTimeS, cars) {
      const dt = lastT < 0 ? 0 : raceTimeS - lastT;
      lastT = raceTimeS;
      caps.clear();
      let live = (cars as ReadonlyArray<TrafficCar>).filter((c) => !c.removed);
      if (recovery) {
        for (const c of live) if ((c.retired || c.control?.mode === 'retired') && !retiredSeenS.has(c.id)) retiredSeenS.set(c.id, raceTimeS);
        live = live.filter((c) => {
          const at = retiredSeenS.get(c.id);
          return at === undefined || raceTimeS - at <= t.marshalClearS;
        });
      }
      if (dt <= 0 || live.length < 2) return;
      const isHazard = (c: TrafficCar): boolean => {
        if (c.retired || c.control?.mode === 'spinning' || c.control?.mode === 'stopped' || c.control?.mode === 'retired') return true;
        if (c.sim.vxMs < 0) return true;
        // as the World's own rule: nothing is a hazard off the grid in the first 10 s or the first 150 m
        return raceTimeS >= 10 && c.distM >= 150 && c.sim.vxMs < t.hazardSpeedMps;
      };
      const haz = new Set<string>();
      for (const c of live) if (isHazard(c)) haz.add(c.id);
      for (const id of haz) {
        hazardFrames++;
        if (!wasHazard.has(id)) hazardStarts++;
      }
      wasHazard.clear();
      for (const id of haz) wasHazard.add(id);
      for (const c of live) {
        if (haz.has(c.id)) continue; // a hazard is steered by its own control (spin, stop, rejoin)
        const sc = c.sim.sMeters;
        const vc = c.sim.vxMs;
        let target = Infinity;
        let nearestD = Infinity;
        let nearest: TrafficCar | null = null;
        for (const o of live) {
          if (o === c) continue;
          const d = ahead(sc, o.sim.sMeters); // metres ahead along the lap, 0..L
          if (d > t.zoneLengthM && d > t.gapTriggerM) continue;
          const gap = d - t.carLengthM;
          const dLat = Math.abs(o.sim.lateralOffsetM - c.sim.lateralOffsetM);
          const inLane = dLat < t.lateralClearM;
          if (haz.has(o.id)) {
            // 1. local yellow: from the zone's start to the hazard
            if (d > t.zoneLengthM) continue;
            const vh = Math.max(0, o.sim.vxMs);
            const capH = inLane
              ? Math.max(t.creepFloorMps, Math.sqrt(vh * vh + 2 * t.brakeMps2 * Math.max(0, gap - t.stopGapM)))
              : Math.sqrt(t.zoneCeilingMps * t.zoneCeilingMps + 2 * t.brakeMps2 * Math.max(0, gap));
            if (capH < target) {
              target = capH;
              zoneFrames++;
            }
          } else if (inLane && d <= t.gapTriggerM && d < nearestD) {
            nearestD = d;
            nearest = o;
          }
        }
        // 2. green-flag anti-rear-end, against the nearest car ahead in the lane, only while closing fast
        if (nearest) {
          const closing = vc - nearest.sim.vxMs;
          if (closing > t.closingTriggerMps) {
            const capR = gapLawCapMs(law, nearestD - t.carLengthM, nearest.sim.vxMs, vc, dt);
            if (capR < target) {
              target = capR;
              rearFrames++;
            }
          }
        }
        if (!Number.isFinite(target)) {
          prev.delete(c.id);
          continue;
        }
        // the cap falls at most as fast as the car can follow; a fresh cap starts from the car's own speed
        const p = prev.get(c.id);
        const floor = (p ?? Math.max(vc, target)) - t.maxCapFallMps2 * dt;
        if (target < floor) target = floor;
        prev.set(c.id, target);
        caps.set(c.id, target);
        capFrames++;
      }
      // a car that left the list or has no cap now is released
      for (const id of [...prev.keys()]) if (!caps.has(id)) prev.delete(id);
    },
    overtakingAllowed: () => true,
    speedCapMs: (car) => caps.get(car.id) ?? Infinity,
    stats: () => ({ capFrames, zoneFrames, rearFrames, hazardStarts, hazardFrames }),
  };
}

/** Both hooks at once: every update goes to both, the lower cap wins, and overtaking is allowed only if both allow it */
export function composeRaceEventsHooks(a: RaceEventsHookShape, b: RaceEventsHookShape): RaceEventsHookShape {
  return {
    update(t, cars) {
      a.update(t, cars);
      b.update(t, cars);
    },
    overtakingAllowed: () => a.overtakingAllowed() && b.overtakingAllowed(),
    speedCapMs: (car) => Math.min(a.speedCapMs(car), b.speedCapMs(car)),
  };
}
