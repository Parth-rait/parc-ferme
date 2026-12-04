/**
 * Parc Fermé W3C: the optional blue-flag hook (`--blue-flags on`; off by default, and with it off nothing here runs).
 *
 * Why: in the W3B baseline a repaired or damaged lapped car held a leader up for ~100 s at ~20 m (the AI does not pass it). A lapped
 * car shown a blue flag lets the lapping car through. World code is not edited: like traffic-safety.ts this works through the
 * `RaceEventsHook.speedCapMs` lever, and the cap surface is the same (a per-car upper speed, released at once).
 *
 *   Signal   A lapped car C is flagged when another car O is, on the track, `window_m` or less behind C and one lap or more ahead of C
 *            by race distance once it reaches C (O.dist + gap >= C.dist + track length). One lapper per lapped car (the nearest).
 *            Cars in the pit lane, retired, removed, spinning or stopped are never flagged and never lap.
 *   Yield    Only on a straight (centreline curvature below `straight_curvature_max_per_m` at C and `straight_lookahead_m` ahead) C is
 *            held at (the lapper's speed - `yield_delta_mps`): never below `max_lift_fraction` under its own speed at the signal, never
 *            below `min_speed_mps`, and the cap falls at most `max_cap_fall_mps2` per second (a lift, not a brake). In a corner: no cap.
 *   Clear    When O is past C (its nose one car length ahead): `pass`; when O has dropped back out of the window: `cleared_gap`;
 *            `timeout_s` after the signal: `timeout`; any VSC, safety car or restart: `cleared_mode` (SC unlapping is separate).
 *            After a pass or a timeout the same pair is not flagged again for `cooldown_s`.
 * Every event goes to `blue_flag_report.json`. All tuning is ASSUMED (config/world/blue_flag_defaults.json).
 * Structural types only: no World code is imported.
 */
import { readFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import type { RaceEventsHookShape } from './race-events-hook';
import type { TrafficCar } from './traffic-safety';

export const BLUE_FLAG_JSON = join(resolve(__dirname, '..', '..', '..'), 'config', 'world', 'blue_flag_defaults.json');

export interface BlueFlagTuning {
  windowM: number;
  yieldDeltaMps: number;
  maxLiftFraction: number;
  maxCapFallMps2: number;
  minSpeedMps: number;
  straightCurvatureMaxPerM: number;
  straightLookaheadM: number;
  timeoutS: number;
  cooldownS: number;
  carLengthM: number;
}

const KEYS: Array<[keyof BlueFlagTuning, string]> = [
  ['windowM', 'window_m'],
  ['yieldDeltaMps', 'yield_delta_mps'],
  ['maxLiftFraction', 'max_lift_fraction'],
  ['maxCapFallMps2', 'max_cap_fall_mps2'],
  ['minSpeedMps', 'min_speed_mps'],
  ['straightCurvatureMaxPerM', 'straight_curvature_max_per_m'],
  ['straightLookaheadM', 'straight_lookahead_m'],
  ['timeoutS', 'timeout_s'],
  ['cooldownS', 'cooldown_s'],
  ['carLengthM', 'car_length_m'],
];

export function loadBlueFlagTuning(path = BLUE_FLAG_JSON): BlueFlagTuning {
  const doc = JSON.parse(readFileSync(path, 'utf8')) as { schema?: string; defaults?: Record<string, number>; entries?: Record<string, { status?: string }> };
  if (doc.schema !== 'parc.blue-flag-defaults/1' || !doc.defaults || !doc.entries) throw new Error(`${path}: not a blue-flag defaults file`);
  const out = {} as BlueFlagTuning;
  for (const [k, name] of KEYS) {
    const v = doc.defaults[name];
    if (typeof v !== 'number' || !Number.isFinite(v) || v <= 0) throw new Error(`${path}: ${name} must be a positive number`);
    if (doc.entries[name]?.status !== 'ASSUMED') throw new Error(`${path}: ${name} must be labelled ASSUMED with a source`);
    out[k] = v;
  }
  if (out.maxLiftFraction >= 1) throw new Error(`${path}: max_lift_fraction must be below 1`);
  return out;
}

export type BlueFlagEventKind = 'signal' | 'yield' | 'pass' | 'cleared_gap' | 'timeout' | 'cleared_mode';
export interface BlueFlagEvent {
  t_s: number;
  kind: BlueFlagEventKind;
  lapped: string;
  lapper: string;
  gap_m: number | null;
  lapper_speed_mps: number;
  lapped_speed_mps: number;
  cap_mps: number | null;
}

export interface BlueFlagHook extends RaceEventsHookShape {
  events(): readonly BlueFlagEvent[];
  /** The report body (the exporter adds nothing to it): config, events, episodes, stats */
  report(): Record<string, unknown>;
}

export interface BlueFlagOptions {
  /** The race-control mode now: only 'GREEN' lets a flag be shown (a VSC, SC or restart clears every flag) */
  mode: () => string;
  /** Whether the road is straight at lap position sM (m); built from the track centreline curvature */
  straightAt: (sM: number) => boolean;
}

interface Active {
  lapper: string;
  lapper_code: string;
  signalT: number;
  vSignal: number;
  prevCap: number | null;
  yielded: boolean;
  lastD: number;
  minGapM: number;
}

export function createBlueFlag(t: BlueFlagTuning, trackLengthM: number, opts: BlueFlagOptions): BlueFlagHook {
  const L = trackLengthM;
  const active = new Map<string, Active>();
  const cooldown = new Map<string, number>(); // "lapped|lapper" -> not before
  const caps = new Map<string, number>();
  const events: BlueFlagEvent[] = [];
  const episodes: Record<string, unknown>[] = [];
  let lastT = -1;
  let capFrames = 0;
  let maxFall = 0;
  const ahead = (from: number, to: number): number => (((to - from) % L) + L) % L;
  const out = (c: TrafficCar): boolean => c.removed || c.retired === true || c.control?.mode === 'retired' || c.control?.mode === 'spinning' || c.control?.mode === 'stopped' || c.sim.vxMs < 1;

  function log(time: number, kind: BlueFlagEventKind, lapped: TrafficCar, lapper: TrafficCar | undefined, d: number | null, cap: number | null): void {
    events.push({ t_s: time, kind, lapped: lapped.code, lapper: lapper?.code ?? '', gap_m: d, lapper_speed_mps: lapper?.sim.vxMs ?? 0, lapped_speed_mps: lapped.sim.vxMs, cap_mps: cap });
  }
  function end(time: number, kind: BlueFlagEventKind, lapped: TrafficCar, a: Active, d: number | null, lapperCar?: TrafficCar): void {
    log(time, kind, lapped, lapperCar, d, null);
    events[events.length - 1].lapper = a.lapper_code;
    episodes.push({ lapped: lapped.code, lapper: a.lapper_code, signal_t_s: a.signalT, end_t_s: time, duration_s: time - a.signalT, ended_by: kind, held_below_own_speed: a.yielded, min_gap_m: a.minGapM });
    active.delete(lapped.id);
    if (kind === 'pass' || kind === 'timeout') cooldown.set(`${lapped.code}|${a.lapper_code}`, time + t.cooldownS);
  }

  return {
    update(raceTimeS, cars) {
      const dt = lastT < 0 ? 0 : raceTimeS - lastT;
      lastT = raceTimeS;
      caps.clear();
      const live = (cars as ReadonlyArray<TrafficCar>).filter((c) => !out(c));
      const byId = new Map(live.map((c) => [c.id, c]));
      const green = opts.mode() === 'GREEN';
      if (!green) {
        for (const [id, a] of [...active]) {
          const c = (cars as ReadonlyArray<TrafficCar>).find((x) => x.id === id);
          if (c) end(raceTimeS, 'cleared_mode', c, a, null);
          else active.delete(id);
        }
        return;
      }
      if (dt <= 0) return;
      for (const c of live) {
        // the nearest car on the track behind c that is a lap or more ahead of it by race distance once it gets there
        let best: TrafficCar | null = null;
        let bestD = Infinity;
        for (const o of live) {
          if (o === c) continue;
          const d = ahead(o.sim.sMeters, c.sim.sMeters);
          if (d > t.windowM * 1.5 || d <= 0 || d >= bestD) continue;
          if (o.distM + d < c.distM + L - 1e-6) continue; // not a lapper
          best = o;
          bestD = d;
        }
        const a = active.get(c.id);
        if (a) {
          const lapper = byId.get(a.lapper);
          const d = lapper ? ahead(lapper.sim.sMeters, c.sim.sMeters) : Infinity;
          // pass: the lapper was just behind and is now (one car length or more) ahead on the track
          if (lapper && a.lastD < t.windowM * 1.5 && d > L / 2) {
            end(raceTimeS, 'pass', c, a, a.lastD, lapper);
            continue;
          }
          if (!lapper || d > t.windowM * 1.5) {
            end(raceTimeS, 'cleared_gap', c, a, Number.isFinite(d) ? d : null, lapper);
            continue;
          }
          if (raceTimeS - a.signalT > t.timeoutS) {
            end(raceTimeS, 'timeout', c, a, d, lapper);
            continue;
          }
          a.lastD = d;
          a.minGapM = Math.min(a.minGapM, d - t.carLengthM);
          // the yield: a gentle cap, only on a straight
          if (d <= t.windowM && opts.straightAt(c.sim.sMeters) && opts.straightAt((c.sim.sMeters + t.straightLookaheadM) % L)) {
            const floor = Math.max(t.minSpeedMps, a.vSignal * (1 - t.maxLiftFraction));
            let target = Math.max(floor, lapper.sim.vxMs - t.yieldDeltaMps);
            const p = a.prevCap ?? Math.max(c.sim.vxMs, target);
            const fall = t.maxCapFallMps2 * dt;
            if (target < p - fall) target = p - fall;
            maxFall = Math.max(maxFall, (p - target) / dt);
            a.prevCap = target;
            caps.set(c.id, target); // a cap above the car's own speed does nothing; kept so the fall stays smooth
            if (target < c.sim.vxMs) {
              capFrames++;
              if (!a.yielded) {
                a.yielded = true;
                log(raceTimeS, 'yield', c, lapper, d, target);
              }
            }
          } else a.prevCap = null; // corner: released at once
          continue;
        }
        if (!best || bestD > t.windowM) continue;
        const key = `${c.code}|${best.code}`;
        if ((cooldown.get(key) ?? -Infinity) > raceTimeS) continue;
        active.set(c.id, { lapper: best.id, lapper_code: best.code, signalT: raceTimeS, vSignal: c.sim.vxMs, prevCap: null, yielded: false, lastD: bestD, minGapM: bestD - t.carLengthM });
        log(raceTimeS, 'signal', c, best, bestD, null);
      }
      // a flagged car that left the list (pit, retired) is dropped quietly
      for (const id of [...active.keys()]) if (!byId.has(id)) active.delete(id);
    },
    overtakingAllowed: () => true,
    speedCapMs: (car) => caps.get(car.id) ?? Infinity,
    events: () => events,
    report() {
      const n = (k: BlueFlagEventKind): number => events.filter((e) => e.kind === k).length;
      return {
        schema: 'parc.blue-flag-report/0',
        label: 'ASSUMED tuning (config/world/blue_flag_defaults.json); every number in this file is MODELLED',
        config: { ...t },
        stats: { signals: n('signal'), yields: n('yield'), passes: n('pass'), cleared_gap: n('cleared_gap'), timeouts: n('timeout'), cleared_mode: n('cleared_mode'), cap_frames: capFrames, max_cap_fall_mps2: maxFall, still_flagged_at_end: active.size },
        episodes,
        events,
      };
    },
  };
}
