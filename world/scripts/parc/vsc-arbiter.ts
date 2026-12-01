/**
 * Parc Fermé W3 stream 1 (S1-3): the VSC speed constraint as a per-sector minimum time (owner decision, 2026-12-01).
 *
 * FIA B5.12.2b: under a VSC every car must stay above the minimum time at least once in each marshalling sector. The FIA
 * gives no number, so the minimum time of a sector is the green reference sector time divided by the VSC factor (config
 * `vsc_speed_factor`, 1/1.4, ASSUMED). It is enforced on CUMULATIVE elapsed time: the schedule of a car is fixed when the
 * VSC starts for it (`deadline_k = deadline_{k-1} + reference_k / factor`), a car that is late may catch up, a car that
 * arrives early is a recorded violation and the schedule is NOT moved to excuse it (no recovery of a negative delta).
 * The cap on speed inside a sector is the average speed that makes the car arrive exactly at its deadline:
 * `cap = distance_left / (deadline - now)`; with no time left (the car is late) the cap is off.
 *
 * Pure and per car: no World code, no clock. The hook (PROPOSED_PATCHES_W3_S1.diff) feeds it from the field.
 */
import { RaceControlConfigError } from './race-control-types';

export interface VscArbiterConfig {
  trackLengthM: number;
  /** Cumulative sector end positions in metres along the centreline, increasing, the last equal to the track length. */
  sectorEndsM: number[];
  /** Green reference time of each sector in seconds (for example the field's best green sector times). */
  referenceSectorTimesS: number[];
  /** The VSC speed factor (0, 1]: minimum sector time = reference / factor. */
  vscSpeedFactor: number;
  /** A car this much early at a sector end (s) is a violation; float noise only. */
  toleranceS?: number;
  /** The cap aims at deadline + this margin (config `vsc_target_margin_s`, ASSUMED): a car on the cap keeps a positive delta. Default 0. */
  targetMarginS?: number;
}

export interface SectorRecord {
  carId: string;
  sector: number;
  /** Race time the car crossed the sector end. */
  arrivalS: number;
  deadlineS: number;
  /** arrival - deadline: negative means faster than the minimum time. */
  deltaS: number;
  violation: boolean;
}

interface CarState {
  sector: number;
  deadlineS: number;
  lastPosM: number;
  /** Position in the lap where this car's current sector ends, as a race distance. */
  endDistM: number;
}

export interface VscArbiter {
  /** The VSC is deployed: every listed car gets its schedule from its position and the clock. */
  start(raceTimeS: number, cars: ReadonlyArray<{ id: string; distM: number }>): void;
  /** Every field step while the VSC runs: records crossed sector ends. */
  observe(carId: string, distM: number, raceTimeS: number): void;
  /** The upper speed (m/s) for this car now, or Infinity when it is late. Call `observe` first in the same step. */
  capMs(carId: string, distM: number, raceTimeS: number): number;
  /** The VSC is over: forget the schedules. The records stay. */
  stop(): void;
  records(): readonly SectorRecord[];
  violations(): readonly SectorRecord[];
  active(): boolean;
}

export function createVscArbiter(cfg: VscArbiterConfig): VscArbiter {
  const n = cfg.sectorEndsM.length;
  if (!(cfg.trackLengthM > 0) || n < 1 || cfg.referenceSectorTimesS.length !== n) throw new RaceControlConfigError('vsc arbiter: sector ends and reference times must match and be non-empty');
  if (cfg.sectorEndsM.some((e, i) => !(e > (i ? cfg.sectorEndsM[i - 1] : 0))) || Math.abs(cfg.sectorEndsM[n - 1] - cfg.trackLengthM) > 1e-9) throw new RaceControlConfigError('vsc arbiter: sector ends must increase and end at the track length');
  if (cfg.referenceSectorTimesS.some((t) => !(t > 0)) || !(cfg.vscSpeedFactor > 0 && cfg.vscSpeedFactor <= 1)) throw new RaceControlConfigError('vsc arbiter: reference times must be positive and the factor in (0, 1]');
  const L = cfg.trackLengthM;
  const tol = cfg.toleranceS ?? 1e-6;
  const margin = cfg.targetMarginS ?? 0;
  const min = cfg.referenceSectorTimesS.map((t) => t / cfg.vscSpeedFactor);
  const start0 = (k: number): number => (k === 0 ? 0 : cfg.sectorEndsM[k - 1]);
  const cars = new Map<string, CarState>();
  const recs: SectorRecord[] = [];
  let running = false;

  const sectorAt = (posM: number): number => {
    for (let k = 0; k < n; k++) if (posM < cfg.sectorEndsM[k]) return k;
    return n - 1;
  };

  function begin(id: string, distM: number, t: number): void {
    const lap = Math.floor(distM / L);
    const pos = distM - lap * L;
    const k = sectorAt(pos);
    const len = cfg.sectorEndsM[k] - start0(k);
    const fracLeft = (cfg.sectorEndsM[k] - pos) / len;
    cars.set(id, { sector: k, deadlineS: t + fracLeft * min[k], lastPosM: pos, endDistM: lap * L + cfg.sectorEndsM[k] });
  }

  return {
    start(t, list) {
      cars.clear();
      for (const c of list) begin(c.id, c.distM, t);
      running = true;
    },
    observe(id, distM, t) {
      const s = cars.get(id);
      if (!running) return;
      if (!s) {
        begin(id, distM, t);
        return;
      }
      while (distM >= s.endDistM) {
        const delta = t - s.deadlineS;
        recs.push({ carId: id, sector: s.sector + 1, arrivalS: t, deadlineS: s.deadlineS, deltaS: delta, violation: delta < -tol });
        const k = (s.sector + 1) % n;
        s.deadlineS += min[k]; // the schedule is fixed: an early arrival is not forgiven by moving it
        s.endDistM += cfg.sectorEndsM[k] - start0(k);
        s.sector = k;
      }
    },
    capMs(id, distM, t) {
      const s = cars.get(id);
      if (!running || !s) return Infinity;
      const left = s.endDistM - distM;
      const time = s.deadlineS + margin - t;
      if (!(time > 1e-9)) return Infinity;
      return Math.max(0, left) / time;
    },
    stop() {
      running = false;
      cars.clear();
    },
    records: () => recs,
    violations: () => recs.filter((r) => r.violation),
    active: () => running,
  };
}
