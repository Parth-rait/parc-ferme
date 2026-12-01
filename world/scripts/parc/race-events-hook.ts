/**
 * Parc Fermé W3 stream 1 (S1-5): the RaceEventsHook the exporter installs on AiOpponentField (`field.raceEvents`).
 *
 * Owns the race-control machine, the VSC arbiter and the SC arbiter and blends them into one per-car speed cap.
 * Green reference sector times (the VSC and SC pace is derived from them) are the BEST sector times the field has driven in
 * GREEN so far, measured here from the cars' own race distance (a sector counts only if the car and the machine stayed in
 * GREEN from its start to its end, and a car's first, partial sector is skipped). A sector with no green time yet falls back to
 * its length over the field's average speed since lights out (slower than the real pace, so the neutralised pace is
 * conservative), unless the caller passes fixed reference times. The arbiters are built at each deployment with the
 * references at that moment, and the references used are recorded for the audit.
 * No inherited World code is imported: the field is read through the structural types of the hook interface.
 */
import { readFileSync } from 'node:fs';
import { createRaceControl, DEFAULTS_JSON, loadRaceControlDefaults } from './race-control';
import type { RaceControl, RaceControlRun, RaceControlTransition, RaceControlView } from './race-control-types';
import { RaceControlConfigError } from './race-control-types';
import { createScArbiter, type ScArbiter, type ScArbiterConfig } from './sc-arbiter';
import { createVscArbiter, type SectorRecord, type VscArbiter } from './vsc-arbiter';

/** The hook shape of ai-opponents.ts (structural copy: this module imports no World code). */
export interface HookCar {
  id: string;
  code: string;
  distM: number;
  removed: boolean;
  sim: { sMeters: number; vxMs: number };
}
export interface RaceEventsHookShape {
  update(raceTimeS: number, cars: ReadonlyArray<HookCar>): void;
  overtakingAllowed(): boolean;
  speedCapMs(car: { id: string; distM: number; sim: { sMeters: number; vxMs: number } }): number;
}

/** The safety-car follow controller's tuning, from the same defaults file as the machine (all ASSUMED there). */
export interface ScTuning {
  carLengthM: number;
  targetGapM: number;
  minGapM: number;
  gain: number;
  comfortBrakeMps2: number;
  maxDecelMps2: number;
  initialGapM: number;
  /** Config `vsc_target_margin_s`: the VSC cap aims this long after the minimum-time deadline. */
  vscTargetMarginS: number;
}

export function loadScTuning(jsonPath = DEFAULTS_JSON): ScTuning {
  loadRaceControlDefaults(jsonPath); // refuses a JSON that does not match its YAML
  const d = (JSON.parse(readFileSync(jsonPath, 'utf8')) as { defaults: Record<string, number> }).defaults;
  const need = (k: string): number => {
    if (typeof d[k] !== 'number') throw new RaceControlConfigError(`race-control defaults: ${k} is missing`);
    return d[k];
  };
  return {
    carLengthM: need('car_length_m'),
    targetGapM: need('sc_target_gap_m'),
    minGapM: need('sc_min_gap_m'),
    gain: need('sc_gap_gain_per_s'),
    comfortBrakeMps2: need('sc_comfort_brake_mps2'),
    maxDecelMps2: need('sc_max_decel_mps2'),
    initialGapM: need('sc_initial_gap_m'),
    vscTargetMarginS: need('vsc_target_margin_s'),
  };
}

export interface RaceEventsHookOptions {
  run: RaceControlRun;
  /** Cumulative sector ends in metres (1379, 3493, 5340 on rwanda_official_short). */
  sectorEndsM: number[];
  tuning: ScTuning;
  /** Fixed green reference sector times (s). Default: measured from the field in GREEN. */
  referenceSectorTimesS?: number[];
}

export interface Deployment {
  kind: 'vsc' | 'sc';
  raceTimeS: number;
  referenceSectorTimesS: number[];
  referenceSource: 'measured' | 'fallback_average_speed' | 'fixed' | 'mixed';
}

export interface RaceEventsHookObject extends RaceEventsHookShape {
  readonly machine: RaceControl;
  log(): readonly RaceControlTransition[];
  view(): RaceControlView;
  /** Per sector, the best green time seen (null until one exists). */
  bestGreenSectorTimesS(): (number | null)[];
  deployments(): readonly Deployment[];
  vscRecords(): readonly SectorRecord[];
  /** Smallest nose-to-tail gap seen under the SC (m); Infinity if no SC ran. */
  scMinGapM(): number;
  /** The largest fall of any car's SC cap in one frame, per second (m/s^2); the arbiter limits it. */
  scMaxCapFallMps2(): number;
  /** How many times an earned Overtake grant was cleared because the state forbids the mode. */
  overtakeGrantsCleared(): number;
}

interface SectorWatch {
  sector: number;
  enteredS: number | null;
  clean: boolean;
}

export function createRaceEventsHook(opts: RaceEventsHookOptions): RaceEventsHookObject {
  const { run, sectorEndsM, tuning } = opts;
  const L = run.trackLengthM;
  const n = sectorEndsM.length;
  if (n < 1 || Math.abs(sectorEndsM[n - 1] - L) > 1e-6) throw new RaceControlConfigError('race events hook: sector ends must end at the track length');
  if (opts.referenceSectorTimesS && opts.referenceSectorTimesS.length !== n) throw new RaceControlConfigError('race events hook: reference sector times must match the sector ends');
  const machine = createRaceControl(run);
  const d = run.defaults;
  const secStart = (k: number): number => (k === 0 ? 0 : sectorEndsM[k - 1]);
  const sectorAt = (pos: number): number => {
    for (let k = 0; k < n; k++) if (pos < sectorEndsM[k]) return k;
    return n - 1;
  };

  const best: (number | null)[] = Array.from({ length: n }, () => null);
  const watch = new Map<string, SectorWatch>();
  const deployments: Deployment[] = [];
  const vscRecords: SectorRecord[] = [];
  let vsc: VscArbiter | null = null;
  let sc: ScArbiter | null = null;
  let lastT = 0;
  let nowT = 0;
  let view: RaceControlView = machine.view();
  let leadDist = 0;
  let scMinGap = Infinity;
  let overtakeCleared = 0;
  let scMaxFall = 0;
  const prevCap = new Map<string, number>();

  function references(): { times: number[]; source: Deployment['referenceSource'] } {
    if (opts.referenceSectorTimesS) return { times: [...opts.referenceSectorTimesS], source: 'fixed' };
    const avg = nowT > 0 && leadDist > 0 ? leadDist / nowT : 40;
    let measured = 0;
    const times = best.map((b, k) => {
      if (b !== null) {
        measured++;
        return b;
      }
      return (sectorEndsM[k] - secStart(k)) / avg;
    });
    return { times, source: measured === n ? 'measured' : measured === 0 ? 'fallback_average_speed' : 'mixed' };
  }

  function observeSectors(cars: ReadonlyArray<HookCar>, t: number, green: boolean): void {
    for (const c of cars) {
      if (c.removed) continue;
      const pos = ((c.distM % L) + L) % L;
      const k = sectorAt(pos);
      const w = watch.get(c.id);
      if (!w) {
        watch.set(c.id, { sector: k, enteredS: null, clean: green });
        continue;
      }
      if (!green) w.clean = false;
      if (k !== w.sector) {
        if (w.enteredS !== null && w.clean && k === (w.sector + 1) % n) {
          const time = t - w.enteredS;
          if (time > 0 && (best[w.sector] === null || time < (best[w.sector] as number))) best[w.sector] = time;
        }
        w.sector = k;
        w.enteredS = t;
        w.clean = green;
      }
    }
  }

  function scConfig(refs: number[]): ScArbiterConfig {
    return {
      trackLengthM: L,
      sectorEndsM,
      referenceSectorTimesS: refs,
      scSpeedFactor: d.scSpeedFactor,
      carLengthM: tuning.carLengthM,
      targetGapM: tuning.targetGapM,
      minGapM: tuning.minGapM,
      gain: tuning.gain,
      comfortBrakeMps2: tuning.comfortBrakeMps2,
      maxDecelMps2: tuning.maxDecelMps2,
      scMaxGapCarLengths: d.scMaxGapCarLengths,
      initialGapM: tuning.initialGapM,
    };
  }

  function stopVsc(): void {
    if (vsc) {
      vscRecords.push(...vsc.records().filter((r) => !vscRecords.includes(r)));
      vsc.stop();
    }
    vsc = null;
  }

  function apply(tr: RaceControlTransition, cars: ReadonlyArray<HookCar>, t: number): void {
    const live = cars.filter((c) => !c.removed);
    switch (tr.kind) {
      case 'vsc_deployed': {
        const r = references();
        deployments.push({ kind: 'vsc', raceTimeS: t, referenceSectorTimesS: r.times, referenceSource: r.source });
        vsc = createVscArbiter({ trackLengthM: L, sectorEndsM, referenceSectorTimesS: r.times, vscSpeedFactor: d.vscSpeedFactor, targetMarginS: tuning.vscTargetMarginS });
        vsc.start(t, live.map((c) => ({ id: c.id, distM: c.distM })));
        break;
      }
      case 'sc_deployed':
      case 'event_escalated': {
        stopVsc();
        const r = references();
        deployments.push({ kind: 'sc', raceTimeS: t, referenceSectorTimesS: r.times, referenceSource: r.source });
        sc = createScArbiter(scConfig(r.times));
        sc.start(t, Math.max(...live.map((c) => c.distM)));
        prevCap.clear();
        break;
      }
      case 'vsc_green':
        stopVsc();
        break;
      case 'restart_green':
      case 'chequered':
        stopVsc();
        if (sc) sc.stop();
        sc = null;
        break;
      default:
        break;
    }
  }

  return {
    machine,
    update(raceTimeS, cars) {
      lastT = nowT;
      nowT = raceTimeS;
      const live = cars.filter((c) => !c.removed);
      if (live.length === 0) return;
      // W3 S2: monotone: a leader entering the pit lane leaves `live` and must not make the leader distance fall
      leadDist = Math.max(leadDist, ...live.map((c) => c.distM));
      const step = machine.update({ raceTimeS, leaderDistanceM: leadDist });
      observeSectors(cars, raceTimeS, step.view.mode === 'GREEN' && !step.view.vscEnding);
      for (const tr of step.transitions) apply(tr, cars, raceTimeS);
      view = step.view;
      // FIA B7.2.2c: Overtake Mode is not available under a safety car (nor in the restart window until the next detection point).
      // No inherited edit: the grant is a public flag (`earned`) on each car's own OvertakeGrant, held in the car's `overtake` member
      // (TypeScript-private, read at run time); clearing it every frame keeps the mode off, and the next detection crossing after the restart re-earns it.
      if (!view.overtakeModeAllowed) {
        for (const c of cars) {
          const grant = (c.sim as unknown as { overtake?: { earned: boolean } }).overtake;
          if (grant && grant.earned) {
            grant.earned = false;
            overtakeCleared++;
          }
        }
      }
      if (vsc) for (const c of live) vsc.observe(c.id, c.distM, raceTimeS);
      if (sc) {
        const dt = raceTimeS - lastT;
        if (dt > 0) {
          sc.step(dt, live.map((c) => ({ id: c.id, distM: c.distM, speedMps: c.sim.vxMs })));
          for (const g of sc.gapsM().values()) if (g < scMinGap) scMinGap = g;
          for (const c of live) {
            const cap = sc.capMs(c.id);
            const p = prevCap.get(c.id);
            if (p !== undefined && Number.isFinite(cap) && Number.isFinite(p) && (p - cap) / dt > scMaxFall) scMaxFall = (p - cap) / dt;
            prevCap.set(c.id, cap);
          }
        }
      }
    },
    overtakingAllowed: () => view.overtakingAllowed,
    speedCapMs(car) {
      let cap = Infinity;
      if (vsc) cap = Math.min(cap, vsc.capMs(car.id, car.distM, nowT));
      if (sc) cap = Math.min(cap, sc.capMs(car.id));
      return cap;
    },
    log: () => machine.log(),
    view: () => view,
    bestGreenSectorTimesS: () => [...best],
    deployments: () => deployments,
    vscRecords: () => {
      const all = [...vscRecords];
      if (vsc) for (const r of vsc.records()) if (!all.includes(r)) all.push(r);
      return all;
    },
    scMinGapM: () => scMinGap,
    scMaxCapFallMps2: () => scMaxFall,
    overtakeGrantsCleared: () => overtakeCleared,
  };
}
