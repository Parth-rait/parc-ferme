/**
 * Parc Fermé W3 stream 1 (S1-4): the safety-car speed constraint. A virtual safety car drives the centreline at the sector
 * pace (reference sector time / `scSpeedFactor`, the config's ASSUMED 1/1.6); the field closes up behind it.
 *
 * FIA B5.13.2b: cars form a queue behind the SC no more than ten car lengths apart; B5.13.2c: nobody passes. Here the leader
 * follows the SC and every other car follows the car ahead of it (order by race distance, ties by car id, so the iteration
 * is stable). A car's upper speed is `min(vAhead + gain * (gap - targetGap), sqrt(vAhead^2 + 2 b (gap - minGap)))`: the first
 * term lets a car far behind catch up quickly and closes to the target gap, the second never asks for more braking than `b`
 * to match the car ahead before the minimum gap, so gaps cannot go negative while the car ahead keeps its speed or slows
 * at no more than the cap's own fall rate. The cap itself falls by at most `maxDecelMps2` per second (no speed step beyond
 * what the car can brake) and is never negative. A stopped car ahead is a stop to approach, not a deadlock: the cap is 0 only
 * at the minimum gap and rises as soon as the car ahead moves.
 *
 * Pure and per frame; the hook (PROPOSED_PATCHES_W3_S1.diff) feeds it from the field. No World code.
 */
import { RaceControlConfigError } from './race-control-types';

export interface ScArbiterConfig {
  trackLengthM: number;
  sectorEndsM: number[];
  referenceSectorTimesS: number[];
  /** Config `sc_speed_factor` (1/1.6 ASSUMED). */
  scSpeedFactor: number;
  carLengthM: number;
  /** Gap the cars close to, nose to tail (m). At most `scMaxGapCarLengths` car lengths (FIA B5.13.2b). */
  targetGapM: number;
  minGapM: number;
  /** Catch-up gain (1/s) on the gap error. */
  gain: number;
  /** The braking the cap may ask of a car to match the car ahead (m/s^2); below what the car can do. */
  comfortBrakeMps2: number;
  /** The fastest the cap itself may fall (m/s^2). */
  maxDecelMps2: number;
  /** Config `sc_max_gap_car_lengths`. */
  scMaxGapCarLengths: number;
  /** Where the SC is put ahead of the leader at deployment (m, nose to tail). */
  initialGapM: number;
}

export interface ScCar {
  id: string;
  distM: number;
  speedMps: number;
  removed?: boolean;
}

export interface ScArbiter {
  start(raceTimeS: number, leaderDistM: number): void;
  /** Advance one frame: moves the safety car and recomputes every car's cap. `dt` > 0. */
  step(dt: number, cars: ReadonlyArray<ScCar>): void;
  /** Upper speed (m/s) for the car: Infinity when the safety car is not out. */
  capMs(carId: string): number;
  scDistanceM(): number;
  scSpeedMps(): number;
  /** Nose-to-tail gaps by car id from the last step (to the SC for the leader). */
  gapsM(): ReadonlyMap<string, number>;
  active(): boolean;
  stop(): void;
}

export function createScArbiter(cfg: ScArbiterConfig): ScArbiter {
  const n = cfg.sectorEndsM.length;
  const bad = (m: string): never => {
    throw new RaceControlConfigError(`sc arbiter: ${m}`);
  };
  if (!(cfg.trackLengthM > 0) || n < 1 || cfg.referenceSectorTimesS.length !== n) bad('sector ends and reference times must match and be non-empty');
  if (!(cfg.scSpeedFactor > 0 && cfg.scSpeedFactor <= 1)) bad('scSpeedFactor must be in (0, 1]');
  if (!(cfg.carLengthM > 0) || !(cfg.minGapM > 0) || !(cfg.targetGapM >= cfg.minGapM)) bad('gaps must satisfy 0 < minGapM <= targetGapM');
  if (cfg.targetGapM > cfg.scMaxGapCarLengths * cfg.carLengthM) bad('targetGapM exceeds the maximum allowable gap (FIA B5.13.2b)');
  if (!(cfg.gain > 0) || !(cfg.comfortBrakeMps2 > 0) || !(cfg.maxDecelMps2 >= cfg.comfortBrakeMps2) || !(cfg.initialGapM > 0)) bad('gain, brake rates and initial gap must be positive, and maxDecel at least the comfort brake');
  const L = cfg.trackLengthM;
  const secStart = (k: number): number => (k === 0 ? 0 : cfg.sectorEndsM[k - 1]);
  const secSpeed = cfg.sectorEndsM.map((e, k) => (e - secStart(k)) / (cfg.referenceSectorTimesS[k] / cfg.scSpeedFactor));
  const speedAt = (distM: number): number => {
    const pos = ((distM % L) + L) % L;
    for (let k = 0; k < n; k++) if (pos < cfg.sectorEndsM[k]) return secSpeed[k];
    return secSpeed[n - 1];
  };
  let out = false;
  let scDist = 0;
  const caps = new Map<string, number>();
  const gaps = new Map<string, number>();

  return {
    start(_t, leaderDistM) {
      out = true;
      scDist = leaderDistM + cfg.initialGapM + cfg.carLengthM;
      caps.clear();
      gaps.clear();
    },
    step(dt, cars) {
      if (!out) return;
      if (!(dt > 0)) bad('dt must be positive');
      scDist += speedAt(scDist) * dt;
      const live = cars.filter((c) => !c.removed).sort((a, b) => b.distM - a.distM || (a.id < b.id ? -1 : 1));
      let predDist = scDist;
      let predSpeed = speedAt(scDist);
      for (const c of live) {
        const gap = predDist - c.distM - cfg.carLengthM;
        gaps.set(c.id, gap);
        const closeUp = predSpeed + cfg.gain * (gap - cfg.targetGapM);
        const brakeSafe = Math.sqrt(predSpeed * predSpeed + 2 * cfg.comfortBrakeMps2 * Math.max(0, gap - cfg.minGapM));
        let target = Math.max(0, Math.min(closeUp, brakeSafe));
        const prev = caps.get(c.id);
        // a fresh cap starts at the car's own speed, so the first frame is no step; then it falls at the limit
        const floor = (prev ?? Math.max(c.speedMps, target)) - cfg.maxDecelMps2 * dt;
        if (target < floor) target = Math.max(target, floor);
        caps.set(c.id, target);
        predDist = c.distM;
        predSpeed = c.speedMps;
      }
    },
    capMs: (id) => (out ? (caps.get(id) ?? Infinity) : Infinity),
    scDistanceM: () => scDist,
    scSpeedMps: () => speedAt(scDist),
    gapsM: () => gaps,
    active: () => out,
    stop() {
      out = false;
      caps.clear();
      gaps.clear();
    },
  };
}
