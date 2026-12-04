/**
 * Parc Fermé W3 stream 2: the ABSTRACT PIT STOP (S2-2, S2-3). A labelled spatial discontinuity, not a driven lane.
 *
 *  - The car leaves the track at pit-entry s (5086 on rwanda_official_short) and re-enters at pit-exit s (346).
 *  - Lane = (L - entryS + exitS) = 600 m at EXACTLY the lane speed limit (80 km/h from RaceControlView.laneSpeedKph) = 27.0 s.
 *  - Stationary 2.5 s ASSUMED, fixed (an optional seeded spread on stream `pit_service` is off by default).
 *  - PHYSICS IS FROZEN IN TRANSIT: the car is not stepped, so tyres, fuel, brakes, ERS and the energy counters do not change
 *    while it is "in the lane". The exported lane samples are synthetic (constant limit speed, the stop at the assumed box).
 *    W4's real lane replaces this with driven speed control.
 *  - A new tyre set is fitted at the exit placement (the World's reset gives a new set in its blankets); a set is never re-fitted.
 *  - MERGE: a car is released after lane + stationary + hold. It yields ONLY to cars arriving at the exit from behind within the
 *    time headway, to a car that was ahead of it in race progress at entry and has not yet passed its re-entry progress
 *    (never re-enter ahead of it), and to a car just ahead that is pulling away; never to a stopped car (deadlock guard), and
 *    never longer than max_merge_hold_s (the release is then recorded hold_capped). Two stops leave the lane one headway apart.
 *  - LAP END (C5.2.2): the lap ends AT PIT ENTRY: the lap clock is moved to the lap boundary at entry (so lap time, lap number,
 *    the World's lap bookkeeping run once, at entry), and the per-lap energy counters are reset on the next frame (after the
 *    exporter has read the lap). The 600 m of the lane count once: (L - entryS) at entry plus exitS at exit.
 *  - PIT LOSS is measured, never configured: entry-to-rejoin time minus the same car's time over the same s interval on a
 *    matched no-stop lap (see counterfactual()).
 * No inherited World file is edited by this module: it runs before each `field.update` and reaches the field's cars the way
 * race-export.ts does (bracket access, shape-checked).
 */
import { createHash } from 'node:crypto';
import { existsSync, readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import type { RaceControlView } from './race-control-types';
import { inventory, type DrySpec, type TyreRules } from './tyre-sets';
import { applyRepair, fieldReferenceLapS, hasPuncture, hasRepairable, needsRepair, type DamageParts, type LapRecord, type PitRepairTuning, type RepairableDamage } from './pit-repair';

const HERE = dirname(fileURLToPath(import.meta.url));
export const PIT_DEFAULTS_JSON = resolve(HERE, '../../../config/world/pit_defaults.json');
export const PIT_DEFAULTS_YAML = resolve(HERE, '../../../config/world/pit_defaults.yaml');

export class PitConfigError extends Error {}

export interface PitDefaults {
  stationary_s: number;
  stationary_spread_s: number;
  merge_headway_s: number;
  merge_exit_accel_mps2: number;
  max_merge_hold_s: number;
  service_box_lane_fraction: number;
  hard_sets: number;
  medium_sets: number;
  soft_sets: number;
  max_dry_sets_used: number;
  min_distinct_dry_specs: number;
}

export function loadPitDefaults(jsonPath = PIT_DEFAULTS_JSON, yamlPath = PIT_DEFAULTS_YAML): PitDefaults {
  if (!existsSync(jsonPath)) throw new PitConfigError(`pit defaults ${jsonPath} do not exist`);
  const doc = JSON.parse(readFileSync(jsonPath, 'utf8')) as { schema: string; yaml_sha256: string; defaults: Record<string, number> };
  if (doc.schema !== 'parc.pit-defaults/1') throw new PitConfigError(`pit defaults: unknown schema ${doc.schema}`);
  if (existsSync(yamlPath)) {
    const sha = 'sha256:' + createHash('sha256').update(readFileSync(yamlPath)).digest('hex');
    if (sha !== doc.yaml_sha256) throw new PitConfigError('pit defaults JSON does not match its YAML: regenerate it');
  }
  return doc.defaults as unknown as PitDefaults;
}

export interface PitConfig {
  entryS: number;
  exitS: number;
  trackLengthM: number;
  /** (L - entryS + exitS), from the track's pitLane */
  laneLengthM: number;
  laneSpeedKph: number;
  stationaryS: number;
  stationarySpreadS: number;
  mergeHeadwayS: number;
  /** assumed acceleration of a car leaving the lane, for the catch-up gap */
  mergeExitAccelMps2: number;
  maxMergeHoldS: number;
  boxFraction: number;
}

export function derivePitConfig(track: { totalLengthM: number; pitLane: { entryS: number; exitS: number; laneLengthM?: number } }, d: PitDefaults, laneSpeedKph: number, overrides: Partial<PitConfig> = {}): PitConfig {
  const L = track.totalLengthM;
  const { entryS, exitS, laneLengthM } = track.pitLane;
  if (!(L > 0) || !(entryS >= 0 && entryS < L) || !(exitS >= 0 && exitS < L)) throw new PitConfigError('pit lane is not on the track');
  if (!(laneSpeedKph > 0)) throw new PitConfigError('lane speed must be positive');
  return {
    entryS, exitS, trackLengthM: L, laneLengthM: laneLengthM !== undefined && laneLengthM > 0 ? laneLengthM : L - entryS + exitS, laneSpeedKph,
    stationaryS: d.stationary_s, stationarySpreadS: d.stationary_spread_s, mergeHeadwayS: d.merge_headway_s, mergeExitAccelMps2: d.merge_exit_accel_mps2,
    maxMergeHoldS: d.max_merge_hold_s, boxFraction: d.service_box_lane_fraction, ...overrides,
  };
}

/** Time to drive the whole lane at the limit: 600 m at 80 km/h = 27.0 s */
export const laneTimeS = (cfg: PitConfig): number => (cfg.laneLengthM * 3.6) / cfg.laneSpeedKph;

export const wrapHalf = (x: number, L: number): number => x - L * Math.round(x / L);

/**
 * Race distance at the end of lap `lapsDone + 1` (the lap boundary the pit entry moves the clock to). The World's LapClock counts
 * laps as Math.floor(distM / L), and L * n / L is not always n in floating point (5793.169 * 3 / 5793.169 = 2.9999999999999996), so the
 * boundary is raised by whole ulps until that floor gives n: otherwise the lap does not end at the entry and ends at the exit instead.
 * Where L * n / L is exact (every Rwanda case) the value is L * n unchanged.
 */
export function lapBoundaryM(L: number, lapsDone: number): number {
  const n = lapsDone + 1;
  let b = L * n;
  while (Math.floor(b / L) < n) b += b * Number.EPSILON;
  return b;
}

/** Seeded uniform stream, named so it does not share draws with other processes (own copy; no import of stream 1) */
export function pitStream(seed: number, name = 'pit_service'): () => number {
  let h = 1779033703 ^ name.length;
  const s = `${seed}:${name}`;
  for (let i = 0; i < s.length; i++) {
    h = Math.imul(h ^ s.charCodeAt(i), 3432918353);
    h = (h << 13) | (h >>> 19);
  }
  let a = (h ^ (h >>> 16)) >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

// ---------------------------------------------------------------------------------------------------------------------
// Merge (pure)
// ---------------------------------------------------------------------------------------------------------------------
export interface TrafficCar {
  id: string;
  /** position on the lap, metres */
  sM: number;
  speedMs: number;
  /** race progress (the lap clock's distM) */
  progressM: number;
}
export type MergeReason = 'behind_arriving' | 'no_leapfrog' | 'ahead_pulling_away' | 'lane_queue';
export interface MergeQuery {
  exitS: number;
  trackLengthM: number;
  headwayS: number;
  exitSpeedMs: number;
  /** acceleration assumed for the released car (m/s^2); 0 keeps the plain headway rule */
  exitAccelMps2: number;
  /** race progress the car would have at the exit (entry lap boundary + exitS) */
  ourExitProgressM: number;
  /** ids that were ahead of the car in race progress when it entered the lane */
  aheadAtEntry: ReadonlySet<string>;
}
/** The reasons to wait now, empty when the way is clear. Stopped cars never block (deadlock guard). */
export function mergeBlockers(q: MergeQuery, others: readonly TrafficCar[]): MergeReason[] {
  const out = new Set<MergeReason>();
  for (const o of others) {
    if (!(o.speedMs > 0.5)) continue;
    const d = wrapHalf(q.exitS - o.sM, q.trackLengthM); // > 0: the other car is behind the exit point
    // a car faster than the released one closes the gap while that one accelerates: the gap must cover the headway and the catch-up
    const catchUpM = q.exitAccelMps2 > 0 && o.speedMs > q.exitSpeedMs ? (o.speedMs - q.exitSpeedMs) ** 2 / (2 * q.exitAccelMps2) : 0;
    if (d >= 0 && d < q.headwayS * o.speedMs + catchUpM) out.add('behind_arriving');
    else if (d < 0 && -d / q.exitSpeedMs < q.headwayS && o.speedMs >= q.exitSpeedMs) out.add('ahead_pulling_away');
    if (q.aheadAtEntry.has(o.id) && o.progressM < q.ourExitProgressM) out.add('no_leapfrog');
  }
  return [...out].sort();
}

/** Synthetic lane samples at the limit: moving, the stop at the assumed box, moving. Speed never exceeds the limit. */
export interface LaneSample { t_s: number; lane_m: number; speed_kph: number }
export function laneSamples(cfg: PitConfig, stationaryS: number, stepS = 0.5): LaneSample[] {
  const v = cfg.laneSpeedKph / 3.6;
  const boxM = cfg.laneLengthM * cfg.boxFraction;
  const t1 = boxM / v;
  const t2 = t1 + stationaryS;
  const end = t2 + (cfg.laneLengthM - boxM) / v;
  const at = (t: number): LaneSample => {
    if (t <= t1) return { t_s: t, lane_m: v * t, speed_kph: cfg.laneSpeedKph };
    if (t <= t2) return { t_s: t, lane_m: boxM, speed_kph: 0 };
    return { t_s: t, lane_m: boxM + v * (t - t2), speed_kph: cfg.laneSpeedKph };
  };
  const ts = new Set<number>([0, t1, t2, end]);
  for (let t = stepS; t < end; t += stepS) ts.add(Math.round(t * 1e6) / 1e6);
  return [...ts].sort((a, b) => a - b).map(at);
}

// ---------------------------------------------------------------------------------------------------------------------
// Controller
// ---------------------------------------------------------------------------------------------------------------------
export interface PitSimView {
  sMeters: number;
  vxMs: number;
  tireCompound: string;
  lateralOffsetM?: number;
  teleportToDistance(sMeters: number, speedMs?: number, lateral?: number): void;
  vehicle?: { fuelMassKg?: number; ersEnergyJ?: number; resetLapEnergy?: () => void; lapDeployJ?: number; lapHarvestJ?: number };
  telemetry?: { tireWearPct?: ArrayLike<number> };
  setDamageEffects?(effects: unknown): void;
  /** The World's own placement that keeps the tyres as they are (F12026CarSim.restorePose; teleportToDistance puts a new set on) */
  restorePose?(pose: { x: number; z: number; yawRad: number; speedMs: number; s?: number }): void;
}
export interface PitCarView {
  id: string;
  code: string;
  sim: PitSimView;
  clock: { distM: number; prevS: number; lapsDone: number; finishTimeS: number | null };
  removed: boolean;
  retired: boolean;
  prevS: number;
  biasM?: number;
  stuckS?: number;
  learner?: { interrupt(): void } | null;
  /** Only read with `--pit-repair on` (the World's CarDamage, through its public members; see applyRepair in pit-repair.ts) */
  damage?: RepairableDamage;
}

/** The ONE place that reaches the World field's private car list (as race-export.ts does); refuses a changed shape. */
export function worldPitCars(field: object): PitCarView[] {
  const cars = (field as Record<string, unknown>)['cars'] as PitCarView[] | undefined;
  if (!Array.isArray(cars) || cars.some((c) => !c || typeof c.clock?.distM !== 'number' || typeof c.sim?.sMeters !== 'number' || typeof c.removed !== 'boolean')) {
    throw new Error('pit-stop: the World field no longer has the private `cars` array with clock, sim and removed (pinned commit 70b4bf7); update worldPitCars');
  }
  return cars;
}

export interface PlannedStop { lap: number; setId: string }
export interface CarPlan { startSet: string; stops: PlannedStop[] }

export interface Counterfactual {
  method: 'own_previous_lap_same_mode' | 'own_green_lap_scaled_by_speed_factor' | 'unavailable';
  time_s: number | null;
  from_lap: number | null;
  mode: string;
  speed_factor_used: number | null;
}
export interface PitStopRecord {
  car: string;
  stop_index: number;
  lap_entry: number;
  set_out: string;
  set_in: string;
  spec_in: string;
  entry_s_actual_m: number;
  exit_s_m: number;
  t_entry_s: number;
  t_ready_s: number;
  t_release_s: number;
  lane_length_m: number;
  lane_speed_kph: number;
  lane_time_s: number;
  stationary_s: number;
  merge_hold_s: number;
  /** lane + stationary + merge hold, and equal to t_release - t_entry */
  pit_time_s: number;
  hold_reasons: string[];
  hold_capped: boolean;
  mode_at_entry: string;
  mode_at_release: string;
  entry_progress_m: number;
  exit_progress_m: number;
  frozen: { entry: Snapshot; exit: Snapshot };
  counterfactual: Counterfactual;
  loss: { total_s: number | null; lane_vs_counterfactual_s: number | null; stationary_s: number; merge_hold_s: number };
  lane_samples: LaneSample[];
  lap_invalid_flag: true;
  /** Only on a stop that repaired damage (`--pit-repair on`): 'damage' for the extra stop, 'plan+damage' when a planned stop did it */
  reason?: 'damage' | 'plan+damage';
  /** Only on a repair stop: did a set go on (false under repair_only without a puncture: set_in equals set_out) and why, and each part of the stop as its own event */
  tyre_changed?: boolean;
  tyre_change_reason?: TyreChangeReason | null;
  events?: StopEvent[];
}
export type TyreChangeReason = 'plan' | 'policy' | 'puncture';
export interface RejoinCheck {
  /** nearest car behind on the road (wrapped to half a lap) at release, null when none within half a lap */
  behind: { car: string; gap_m: number; gap_s: number; closing_mps: number } | null;
  ahead: { car: string; gap_m: number } | null;
  unsafe: boolean;
}
export type StopEvent =
  | { kind: 'repair'; t_s: number; stationary_s: number; damage_before: DamageParts; damage_after: DamageParts; parts_restored: { front: number; rear: number; left: number; right: number; punctures: string[] }; unrepairable: string[]; rejoin: RejoinCheck }
  | { kind: 'tyre_change'; t_s: number; reason: TyreChangeReason; set_out: string; set_in: string; spec_in: string };
export interface Snapshot { fuel_kg: number | null; ers_j: number | null; tyre_wear_pct: number[]; lap_deploy_j: number | null; lap_harvest_j: number | null }
export interface SkippedStop { car: string; lap: number; set_id: string; reason: string }

const snap = (sim: PitSimView): Snapshot => ({
  fuel_kg: sim.vehicle?.fuelMassKg ?? null,
  ers_j: sim.vehicle?.ersEnergyJ ?? null,
  tyre_wear_pct: Array.from(sim.telemetry?.tireWearPct ?? []),
  lap_deploy_j: sim.vehicle?.lapDeployJ ?? null,
  lap_harvest_j: sim.vehicle?.lapHarvestJ ?? null,
});

export interface Mark { kind: 'entry' | 'exit'; lap: number; t: number; mode: string }
interface InLane {
  stop: PlannedStop;
  index: number;
  tEntry: number;
  tReady: number;
  laneS: number;
  stationaryS: number;
  entryActualS: number;
  entryProgress: number;
  exitProgress: number;
  aheadAtEntry: Set<string>;
  modeAtEntry: string;
  lap: number;
  setOut: string;
  frozenEntry: Snapshot;
  cf: Counterfactual;
  reasons: Set<string>;
  /** pit-repair: this stop is not in the plan (it does not use up a planned stop), and/or it repairs the damage */
  unscheduled: boolean;
  repair: boolean;
  tyreChange: boolean;
  tyreReason: TyreChangeReason | null;
}
interface CarState {
  lastS: number | null; lastT: number; marks: Mark[]; stopsDone: number; lane: InLane | null; setNow: string; pendingEnergyReset: boolean;
  /** pit-repair bookkeeping (empty and unused with it off) */
  laps: LapRecord[]; lapsSeen: number; lapStartT: number; lapClean: boolean; repairFromLap: number | null; repairs: number;
}

export interface PitControllerOptions {
  seed?: number;
  plans: ReadonlyMap<string, CarPlan>;
  rules: TyreRules;
  raceLaps: number;
  /** `--pit-repair on`: the unscheduled damage stop (default off: nothing below runs) */
  repair?: PitRepairTuning;
  /** Where the car goes at the lane exit (centreline at exitS, heading along the road): needed by a stop that keeps the tyres (repair_only) */
  exitPose?: (sMeters: number) => { x: number; z: number; yawRad: number };
}

export class PitController {
  readonly records: PitStopRecord[] = [];
  readonly skipped: SkippedStop[] = [];
  /** the set each car was on, in order, including the start set (for the legality check after the race) */
  readonly setHistory = new Map<string, string[]>();
  private readonly st = new Map<string, CarState>();
  private readonly spec: Map<string, DrySpec>;
  private readonly rand: () => number;
  private lastReleaseT = -Infinity;

  constructor(readonly cfg: PitConfig, private readonly opt: PitControllerOptions) {
    this.spec = inventory(opt.rules);
    this.rand = pitStream(opt.seed ?? 0);
  }

  private state(c: PitCarView): CarState {
    let s = this.st.get(c.code);
    if (!s) {
      s = { lastS: null, lastT: 0, marks: [], stopsDone: 0, lane: null, setNow: this.opt.plans.get(c.code)?.startSet ?? '', pendingEnergyReset: false, laps: [], lapsSeen: 0, lapStartT: 0, lapClean: true, repairFromLap: null, repairs: 0 };
      this.st.set(c.code, s);
    }
    return s;
  }

  /** The spec (hard, medium, soft) of a set id */
  specOf(setId: string): DrySpec | undefined {
    return this.spec.get(setId);
  }

  /** Puts every planned car on its start set (call once after field.startRace, before the first update). */
  applyStartSets(cars: readonly PitCarView[]): void {
    for (const c of cars) {
      const plan = this.opt.plans.get(c.code);
      if (!plan) continue;
      const spec = this.spec.get(plan.startSet);
      if (!spec) throw new PitConfigError(`${c.code}: start set ${plan.startSet} is not in the inventory`);
      c.sim.tireCompound = spec;
      this.state(c).setNow = plan.startSet;
      this.setHistory.set(c.code, [plan.startSet]);
    }
  }

  /** Call before every field.update with the race time at the START of the frame. */
  beforeFrame(t: number, cars: readonly PitCarView[], view: RaceControlView | null): void {
    const L = this.cfg.trackLengthM;
    const mode = view?.mode ?? 'GREEN';
    for (const c of cars) {
      const s = this.state(c);
      if (s.pendingEnergyReset) {
        c.sim.vehicle?.resetLapEnergy?.();
        s.pendingEnergyReset = false;
      }
      if (this.opt.repair) this.trackLaps(c, s, t, mode);
      if (s.lane) continue;
      const pos = c.sim.sMeters;
      if (!c.removed && !c.retired && c.clock.finishTimeS === null && s.lastS !== null) {
        const lap = c.clock.lapsDone + 1;
        for (const kind of ['entry', 'exit'] as const) {
          const line = kind === 'entry' ? this.cfg.entryS : this.cfg.exitS;
          const dPrev = wrapHalf(s.lastS - line, L);
          const dNow = wrapHalf(pos - line, L);
          if (dPrev < 0 && dNow >= 0 && dNow - dPrev < L / 4) {
            const tc = s.lastT + (t - s.lastT) * (-dPrev / (dNow - dPrev));
            s.marks.push({ kind, lap, t: tc, mode });
            if (kind === 'entry') this.maybeEnter(c, s, t, lap, mode, cars, view);
          }
        }
      }
      s.lastS = pos;
      s.lastT = t;
    }
    for (const c of cars) {
      const s = this.state(c);
      if (s.lane) this.maybeRelease(c, s, t, mode, cars);
    }
  }

  private maybeEnter(c: PitCarView, s: CarState, t: number, lap: number, mode: string, cars: readonly PitCarView[], view: RaceControlView | null): void {
    const plan = this.opt.plans.get(c.code);
    if (!plan) return;
    let stop: PlannedStop | undefined = plan.stops[s.stopsDone];
    const planned = !!stop && stop.lap === lap;
    // pit-repair (off by default): a car called for repair on an earlier lap stops at the end of this one (never on the last lap)
    const rep = this.opt.repair;
    const repair = !!rep && s.repairFromLap !== null && lap >= s.repairFromLap && lap < this.opt.raceLaps && !!c.damage && !c.damage.terminal && c.damage.overall >= rep.damageThreshold;
    if (!planned && !repair) return;
    const dmg = c.damage;
    if (repair && rep && dmg && !hasRepairable(dmg)) {
      // only unrepairable damage (suspension) is left: a stop would change nothing; do not call the car in again (the one-repair limit)
      s.repairFromLap = null;
      s.repairs = rep.maxRepairsPerCar;
      if (!planned) {
        this.skipped.push({ car: c.code, lap, set_id: '', reason: 'damage stop skipped: only unrepairable damage (suspension) is left' });
        return;
      }
    }
    const doRepair = repair && !!dmg && hasRepairable(dmg);
    let tyreChange = planned;
    let tyreReason: TyreChangeReason | null = planned ? 'plan' : null;
    if (!planned && rep && dmg) {
      tyreChange = rep.repairTyres === 'repair_plus_tyres' || hasPuncture(dmg);
      tyreReason = !tyreChange ? null : rep.repairTyres === 'repair_plus_tyres' ? 'policy' : 'puncture';
      let setId: string | null = s.setNow;
      if (tyreChange) setId = this.freshSet(c.code, s, plan);
      if (!setId) {
        this.skipped.push({ car: c.code, lap, set_id: '', reason: 'damage stop skipped: no unused dry set left' });
        s.repairFromLap = null;
        return;
      }
      stop = { lap, setId };
    }
    stop = stop as PlannedStop;
    const L = this.cfg.trackLengthM;
    const progress = lapBoundaryM(L, c.clock.lapsDone);
    const aheadAtEntry = new Set<string>();
    for (const o of cars) if (o !== c && !o.retired && o.clock.distM > c.clock.distM) aheadAtEntry.add(o.id);
    const spread = this.cfg.stationarySpreadS > 0 ? this.cfg.stationarySpreadS * (2 * this.rand() - 1) : 0;
    const stationaryS = doRepair && rep ? Math.max(this.cfg.stationaryS + spread, rep.repairStationaryS) : this.cfg.stationaryS + spread;
    const laneS = laneTimeS(this.cfg);
    const cf = this.counterfactual(s.marks, lap, mode, view);
    s.lane = {
      stop, index: s.stopsDone, tEntry: t, tReady: t + laneS + stationaryS, laneS, stationaryS, entryActualS: c.sim.sMeters,
      entryProgress: c.clock.distM, exitProgress: progress + this.cfg.exitS, aheadAtEntry, modeAtEntry: mode, lap, setOut: s.setNow,
      frozenEntry: snap(c.sim), cf, reasons: new Set(), unscheduled: !planned, repair: doRepair, tyreChange, tyreReason,
    };
    if (doRepair) {
      s.repairFromLap = null;
      s.repairs++;
    }
    // lap ends at entry: the clock goes to the lap boundary; the World's own update then ends the lap (time, number, new-lap bookkeeping)
    c.clock.distM = progress;
    c.clock.prevS = c.sim.sMeters;
    c.removed = true;
    s.pendingEnergyReset = true;
  }

  private maybeRelease(c: PitCarView, s: CarState, t: number, mode: string, cars: readonly PitCarView[]): void {
    const lane = s.lane as InLane;
    if (t < lane.tReady) return;
    const holdS = t - lane.tReady;
    const exitSpeed = this.cfg.laneSpeedKph / 3.6;
    const others: TrafficCar[] = cars
      .filter((o) => o !== c && !o.removed && !o.retired)
      .map((o) => ({ id: o.id, sM: o.sim.sMeters, speedMs: o.sim.vxMs, progressM: o.clock.distM }));
    const reasons: MergeReason[] = mergeBlockers(
      { exitS: this.cfg.exitS, trackLengthM: this.cfg.trackLengthM, headwayS: this.cfg.mergeHeadwayS, exitSpeedMs: exitSpeed, exitAccelMps2: this.cfg.mergeExitAccelMps2, ourExitProgressM: lane.exitProgress, aheadAtEntry: lane.aheadAtEntry },
      others
    );
    if (t < this.lastReleaseT + this.cfg.mergeHeadwayS) reasons.push('lane_queue');
    reasons.forEach((r) => lane.reasons.add(r));
    const capped = reasons.length > 0 && holdS >= this.cfg.maxMergeHoldS;
    if (reasons.length > 0 && !capped) return;
    this.release(c, s, lane, t, mode, capped, cars);
  }

  private release(c: PitCarView, s: CarState, lane: InLane, t: number, mode: string, capped: boolean, cars: readonly PitCarView[]): void {
    const setIn = lane.stop.setId;
    const spec = this.spec.get(setIn);
    if (!spec) throw new PitConfigError(`${c.code}: set ${setIn} is not in the inventory`);
    const laneSpeedMs = this.cfg.laneSpeedKph / 3.6;
    if (lane.tyreChange) {
      // a new set: the compound goes on, then the placement resets the tyres to a new set in its blankets (fuel, ERS untouched)
      c.sim.tireCompound = spec;
      c.sim.teleportToDistance(this.cfg.exitS, laneSpeedMs, 0);
    } else {
      // repair_only: the same set stays on (the World's own placement that keeps the tyres as they are); fuel, ERS untouched
      if (!this.opt.exitPose || !c.sim.restorePose) throw new PitConfigError(`${c.code}: a stop that keeps the tyres needs the exit pose and sim.restorePose`);
      c.sim.restorePose({ ...this.opt.exitPose(this.cfg.exitS), speedMs: laneSpeedMs, s: this.cfg.exitS });
    }
    if (c.sim.lateralOffsetM !== undefined) c.sim.lateralOffsetM = 0;
    c.clock.distM = lane.exitProgress; // = entry lap boundary + exitS: the lane's L - entryS part was counted at entry
    c.clock.prevS = this.cfg.exitS;
    c.prevS = this.cfg.exitS;
    c.biasM = 0;
    c.stuckS = 0;
    c.learner?.interrupt();
    c.removed = false;
    const events: StopEvent[] = [];
    if (lane.repair && c.damage) {
      // selective repair through CarDamage's public members (applyRepair): wings and bodywork, and the punctures only when a set went on; suspension stays
      const out = applyRepair(c.damage, c.sim, lane.tyreChange);
      events.push({ kind: 'repair', t_s: t, stationary_s: lane.stationaryS, damage_before: out.before, damage_after: out.after, parts_restored: out.restored, unrepairable: out.unrepairable, rejoin: this.rejoinCheck(c, lane, cars) });
      if (lane.tyreChange) events.push({ kind: 'tyre_change', t_s: t, reason: lane.tyreReason as TyreChangeReason, set_out: lane.setOut, set_in: setIn, spec_in: spec });
    }
    const holdS = t - lane.tReady;
    const pitTime = lane.laneS + lane.stationaryS + holdS;
    const cf = lane.cf.time_s;
    this.records.push({
      car: c.code, stop_index: this.records.filter((r) => r.car === c.code).length, lap_entry: lane.lap, set_out: lane.setOut, set_in: setIn, spec_in: spec,
      entry_s_actual_m: lane.entryActualS, exit_s_m: this.cfg.exitS, t_entry_s: lane.tEntry, t_ready_s: lane.tReady, t_release_s: t,
      lane_length_m: this.cfg.laneLengthM, lane_speed_kph: this.cfg.laneSpeedKph, lane_time_s: lane.laneS, stationary_s: lane.stationaryS,
      merge_hold_s: holdS, pit_time_s: pitTime, hold_reasons: [...lane.reasons].sort(), hold_capped: capped,
      mode_at_entry: lane.modeAtEntry, mode_at_release: mode, entry_progress_m: lane.entryProgress, exit_progress_m: lane.exitProgress,
      frozen: { entry: lane.frozenEntry, exit: snap(c.sim) },
      counterfactual: lane.cf,
      loss: {
        total_s: cf === null ? null : pitTime - cf,
        lane_vs_counterfactual_s: cf === null ? null : lane.laneS - cf,
        stationary_s: lane.stationaryS,
        merge_hold_s: holdS,
      },
      lane_samples: laneSamples(this.cfg, lane.stationaryS),
      lap_invalid_flag: true,
      ...(lane.repair ? { reason: lane.unscheduled ? ('damage' as const) : ('plan+damage' as const), tyre_changed: lane.tyreChange, tyre_change_reason: lane.tyreChange ? lane.tyreReason : null, events } : {}),
    });
    if (!lane.unscheduled) s.stopsDone++;
    s.lapClean = false;
    s.setNow = setIn;
    s.lane = null;
    s.lastS = null; // no line crossing is made up from the placement
    this.lastReleaseT = t;
    if (lane.tyreChange) {
      const h = this.setHistory.get(c.code) ?? [lane.setOut];
      h.push(setIn);
      this.setHistory.set(c.code, h);
    }
  }

  /** The cars around the rejoining car at release (wrapped to half a lap, so a lapped car close behind counts): the nearest behind and ahead, and whether the rejoin is unsafe (a car within the gap in seconds or metres behind and closing) */
  private rejoinCheck(c: PitCarView, lane: InLane, cars: readonly PitCarView[]): RejoinCheck {
    const rep = this.opt.repair as PitRepairTuning;
    const L = this.cfg.trackLengthM;
    const ours = c.clock.distM;
    const laneSpeedMs = this.cfg.laneSpeedKph / 3.6;
    let behind: RejoinCheck['behind'] = null;
    let ahead: RejoinCheck['ahead'] = null;
    for (const o of cars) {
      if (o === c || o.removed || o.retired || o.clock.finishTimeS !== null) continue;
      const g = (((ours - o.clock.distM) % L) + L) % L; // metres behind us on the road (0..L)
      if (g < L / 2) {
        if (!behind || g < behind.gap_m) behind = { car: o.code, gap_m: g, gap_s: g / Math.max(o.sim.vxMs, 1), closing_mps: o.sim.vxMs - laneSpeedMs };
      } else if (!ahead || L - g < ahead.gap_m) ahead = { car: o.code, gap_m: L - g };
    }
    const unsafe = !!behind && behind.closing_mps > 0 && (behind.gap_m <= rep.reportUnsafeGapM || behind.gap_s <= rep.reportUnsafeGapS);
    return { behind, ahead, unsafe };
  }

  /** pit-repair: one car's lap records (time, clean) */
  lapsOf(code: string): readonly LapRecord[] {
    return this.st.get(code)?.laps ?? [];
  }

  /** pit-repair: the field's reference lap (s), null until enough clean laps exist */
  referenceLapS(): number | null {
    return this.opt.repair ? fieldReferenceLapS(this.opt.repair, [...this.st.values()].map((x) => x.laps)) : null;
  }

  /** pit-repair: each car's laps, whether each was clean (green throughout, no stop in it), and the call for a repair stop after a clean slow pair */
  private trackLaps(c: PitCarView, s: CarState, t: number, mode: string): void {
    const rep = this.opt.repair as PitRepairTuning;
    if (mode !== 'GREEN' || s.lane || c.removed) s.lapClean = false;
    const done = c.clock.lapsDone;
    if (done === s.lapsSeen) return;
    s.laps.push({ lap: s.lapsSeen + 1, timeS: t - s.lapStartT, clean: s.lapClean && mode === 'GREEN' && done === s.lapsSeen + 1 });
    s.lapsSeen = done;
    s.lapStartT = t;
    s.lapClean = true;
    if (s.repairFromLap !== null || s.repairs >= rep.maxRepairsPerCar || c.retired || !c.damage) return;
    const ref = fieldReferenceLapS(rep, [...this.st.values()].map((x) => x.laps));
    if (needsRepair(rep, c.damage.overall, c.damage.terminal, s.laps, ref)) s.repairFromLap = done + 1;
  }

  /** pit-repair: a dry set the car has not used and does not plan to, the current spec first (the legality is checked after the race as for any stop) */
  private freshSet(code: string, s: CarState, plan: CarPlan): string | null {
    const used = new Set(this.setHistory.get(code) ?? [s.setNow]);
    const planned = new Set(plan.stops.map((x) => x.setId));
    const here = this.spec.get(s.setNow);
    const rank = (sp: DrySpec) => (sp === here ? 0 : sp === 'soft' ? 1 : sp === 'medium' ? 2 : 3);
    const free = [...this.spec.entries()].filter(([id]) => !used.has(id) && !planned.has(id)).sort((a, b) => rank(a[1]) - rank(b[1]) || (a[0] < b[0] ? -1 : 1));
    return free.length > 0 && used.size + planned.size < this.opt.rules.max_dry_sets_used ? free[0][0] : null;
  }

  /** Local entry-to-rejoin counterfactual: the car's own time over the same s interval on a matched no-stop lap. */
  private counterfactual(marks: readonly Mark[], lap: number, mode: string, view: RaceControlView | null): Counterfactual {
    return counterfactualFromMarks(marks, lap, mode, view?.speedFactor ?? 1);
  }
}

export function counterfactualFromMarks(marks: readonly Mark[], stopLap: number, mode: string, speedFactor: number): Counterfactual {
  const pairs: { lap: number; t: number; modeA: string; modeB: string }[] = [];
  for (const e of marks) {
    if (e.kind !== 'entry' || e.lap >= stopLap) continue;
    const x = marks.find((m) => m.kind === 'exit' && m.lap === e.lap + 1 && m.t > e.t);
    if (x) pairs.push({ lap: e.lap, t: x.t - e.t, modeA: e.mode, modeB: x.mode });
  }
  const same = pairs.filter((p) => p.modeA === mode && p.modeB === mode).pop();
  if (same) return { method: 'own_previous_lap_same_mode', time_s: same.t, from_lap: same.lap, mode, speed_factor_used: null };
  const green = pairs.filter((p) => p.modeA === 'GREEN' && p.modeB === 'GREEN').pop();
  if (green && speedFactor > 0) return { method: 'own_green_lap_scaled_by_speed_factor', time_s: green.t / speedFactor, from_lap: green.lap, mode, speed_factor_used: speedFactor };
  return { method: 'unavailable', time_s: null, from_lap: null, mode, speed_factor_used: null };
}
