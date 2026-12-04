// Real position samples on the track map (D69). Pure functions, no React and no network.
//
// The API sends each car's measured samples `[t_s, x_m, y_m]` for the cut lap, with `gaps_before`
// (the index of the sample after each gap in the feed). Nothing here computes a number the API did
// not send: the trail is the samples; the only arithmetic is the straight-line display position
// between TWO ADJACENT samples while a car is animated, and never across a gap.

import type { PlotData } from "plotly.js";
import { PALETTE, evidenceSummary, type EvidenceSummary, type MapCar } from "./charts";
import type { PositionSamplesPayload } from "./types";

/** A step's positions that arrive later than this after the lap-end jump are not animated: the map stays
 * on the lap end. Within it the animation starts from t = 0 and still lasts the whole lap (real time). */
export const ANIMATE_IF_READY_MS = 1000;
/** Rest after a lap's animation has finished, before Play moves to the next lap. */
export const REST_AFTER_MS = 300;
/** Pause between laps when nothing is animated (jump to the lap end). */
export const STEP_MS = 600;

/** The speed buttons; 1x is real time (a 90 s lap takes 90 s). */
export const SPEEDS = [1, 1.5, 2, 3, 5, 10] as const;
export type Speed = (typeof SPEEDS)[number];
export const DEFAULT_SPEED: Speed = 1;
export const SPEED_KEY = "parc.replaySpeed";

export function isSpeed(v: unknown): v is Speed {
  return typeof v === "number" && (SPEEDS as readonly number[]).includes(v);
}
export function speedLabel(s: Speed): string {
  return `${s}x`;
}
export function loadSpeed(storage?: Pick<Storage, "getItem">): Speed {
  try {
    const st = storage ?? (typeof window === "undefined" ? undefined : window.localStorage);
    const v = Number(st?.getItem(SPEED_KEY));
    return isSpeed(v) ? v : DEFAULT_SPEED;
  } catch {
    return DEFAULT_SPEED;
  }
}
export function saveSpeed(s: Speed, storage?: Pick<Storage, "setItem">): void {
  try {
    const st = storage ?? (typeof window === "undefined" ? undefined : window.localStorage);
    st?.setItem(SPEED_KEY, String(s));
  } catch {
    /* private mode or blocked storage: the choice just is not remembered */
  }
}

export interface TrailCar {
  driver: string;
  t: number[];
  x: number[];
  y: number[];
  /** Indexes i where the step from sample i-1 to sample i is a gap: never joined, never interpolated. */
  gaps: Set<number>;
}

/** The positions of one cut: from the end of lap cut-1 to the end of lap cut. */
export interface PositionLap {
  raceId: string;
  cut: number;
  cars: TrailCar[];
  /** The latest sample time of any car, in the API's `t_s` (the time axis of the animation). */
  duration: number;
  /** The window length in seconds from the API's own figures (window_end_s minus window_start_s), or
   * null when the response does not carry both. */
  windowS: number | null;
  message: string | null;
}

/** Turn a response into samples, or null when it does not belong to this race and cut (a stale or
 * wrong answer is ignored, never drawn) or the cut is 0. Rows that are not finite numbers, or whose time does
 * not rise, are dropped (the gaps are re-indexed so they still mark the same pair of samples). */
export function parsePositions(
  payload: PositionSamplesPayload | null | undefined,
  raceId: string,
  cut: number,
): PositionLap | null {
  if (!payload || cut < 1) return null;
  if (payload.race_id !== raceId || payload.cut_lap !== cut) return null;
  const cars: TrailCar[] = [];
  for (const d of payload.drivers ?? []) {
    const cols = d.samples?.columns ?? [];
    const it = cols.indexOf("t_s");
    const ix = cols.indexOf("x_m");
    const iy = cols.indexOf("y_m");
    if (it < 0 || ix < 0 || iy < 0) continue;
    const car: TrailCar = { driver: d.driver, t: [], x: [], y: [], gaps: new Set() };
    const gapAt = new Set(d.gaps_before ?? []);
    let pendingGap = false;
    (d.samples.values ?? []).forEach((row, i) => {
      if (gapAt.has(i)) pendingGap = true;
      const t = row[it];
      const x = row[ix];
      const y = row[iy];
      const ok = [t, x, y].every((v) => typeof v === "number" && Number.isFinite(v));
      if (!ok || (car.t.length > 0 && t <= car.t[car.t.length - 1])) {
        return; // dropped; a gap that fell on it moves to the next kept sample
      }
      if (pendingGap && car.t.length > 0) car.gaps.add(car.t.length);
      pendingGap = false;
      car.t.push(t);
      car.x.push(x);
      car.y.push(y);
    });
    if (car.t.length > 0) cars.push(car);
  }
  const duration = cars.reduce((m, c) => Math.max(m, c.t[c.t.length - 1]), 0);
  const a = payload.window_start_s?.figure?.value;
  const b = payload.window_end_s?.figure?.value;
  const windowS = typeof a === "number" && typeof b === "number" && Number.isFinite(a) && Number.isFinite(b) && b > a ? b - a : null;
  return { raceId, cut, cars, duration, windowS, message: payload.message };
}

/** The car's samples as runs of [x, y]: a new run starts after every gap. Samples up to `uptoT` only
 * when given (the part of the lap driven so far). */
export function runsOf(car: TrailCar, uptoT?: number): [number, number][][] {
  const runs: [number, number][][] = [];
  let cur: [number, number][] = [];
  for (let i = 0; i < car.t.length; i++) {
    if (uptoT !== undefined && car.t[i] > uptoT && i > 0) break;
    if (car.gaps.has(i) && cur.length > 0) {
      runs.push(cur);
      cur = [];
    }
    cur.push([car.x[i], car.y[i]]);
  }
  if (cur.length > 0) runs.push(cur);
  return runs;
}

export interface CarPoint {
  x: number;
  y: number;
  /** The two adjacent samples the point lies between; both the same sample when it is on one. */
  i0: number;
  i1: number;
  /** True when the time falls inside a gap: the car stays on the sample before it. */
  held: boolean;
}

/** Where the car is drawn at lap time `tm`: on a sample, or on the straight line between two adjacent
 * samples. Inside a gap it stays on the sample before the gap, then moves to the one after it. Before
 * its first sample it sits on the first; after its last, on the last. */
export function positionAt(car: TrailCar, tm: number): CarPoint | null {
  const n = car.t.length;
  if (n === 0) return null;
  const on = (i: number, held = false): CarPoint => ({ x: car.x[i], y: car.y[i], i0: i, i1: i, held });
  if (tm <= car.t[0]) return on(0);
  if (tm >= car.t[n - 1]) return on(n - 1);
  let i = 1;
  while (car.t[i] <= tm) i++; // car.t[i-1] <= tm < car.t[i]
  if (car.gaps.has(i)) return on(i - 1, true);
  const f = (tm - car.t[i - 1]) / (car.t[i] - car.t[i - 1]);
  return {
    x: car.x[i - 1] + f * (car.x[i] - car.x[i - 1]),
    y: car.y[i - 1] + f * (car.y[i] - car.y[i - 1]),
    i0: i - 1,
    i1: i,
    held: false,
  };
}

/** The runs of a car's trail driven up to `tm`: its samples so far, then the display point if it is
 * between two samples of one run. */
export function trailAt(car: TrailCar, tm: number): [number, number][][] {
  const runs = runsOf(car, tm);
  const p = positionAt(car, tm);
  if (p && p.i0 !== p.i1 && !p.held && runs.length > 0) runs[runs.length - 1].push([p.x, p.y]);
  return runs;
}

/** Cars on the map: at rest (`tm` null) each is on its last sample; during the animation on its display
 * point. A car in the state without samples keeps the state's lap-end point. */
export function carsAt(lap: PositionLap | null, tm: number | null, stateCars: MapCar[]): MapCar[] {
  if (!lap) return stateCars;
  const byDriver = new Map(lap.cars.map((c) => [c.driver, c]));
  return stateCars.map((c) => {
    const car = byDriver.get(c.driver);
    if (!car) return c;
    const p = tm === null ? positionAt(car, Infinity) : positionAt(car, tm);
    return p ? { driver: c.driver, x: p.x, y: p.y } : c;
  });
}

/** One Plotly line per car (a `null` between runs, so a gap is a break in the line). */
export function trailTraces(
  lap: PositionLap | null,
  tm: number | null,
  pinned: string | null,
  colours: Record<string, string>,
  only?: Set<string>,
): Partial<PlotData>[] {
  if (!lap) return [];
  return lap.cars
    .filter((c) => !only || only.has(c.driver))
    .map((car) => {
      const runs = tm === null ? runsOf(car) : trailAt(car, tm);
      const x: (number | null)[] = [];
      const y: (number | null)[] = [];
      runs.forEach((run, k) => {
        if (k > 0) {
          x.push(null);
          y.push(null);
        }
        for (const [a, b] of run) {
          x.push(a);
          y.push(b);
        }
      });
      return {
        type: "scatter",
        mode: "lines",
        name: `trail ${car.driver}`,
        x,
        y,
        connectgaps: false,
        line: { color: colours[car.driver] ?? PALETTE.dark, width: car.driver === pinned ? 3.5 : 1.8 },
        opacity: pinned && car.driver !== pinned ? 0.55 : 0.9,
        hoverinfo: "skip",
      } as Partial<PlotData>;
    });
}

// ---- animation ----

export function progressAt(elapsedMs: number, durationMs: number): number {
  if (!(durationMs > 0)) return 1;
  return Math.min(1, Math.max(0, elapsedMs / durationMs));
}

/** The lap's length on the API's own time axis, in seconds: the window length, else the latest sample time. */
export function lapSeconds(lap: PositionLap): number {
  return lap.windowS ?? lap.duration;
}

/** How long the lap takes on screen at a speed: the lap's own length divided by the speed. */
export function animationMs(lapS: number, speed: number): number {
  return speed > 0 ? (lapS * 1000) / speed : 0;
}

/** "1:21.4": minutes, seconds and tenths of a lap-time value the API sent. */
export function formatClock(s: number): string {
  const tenths = Math.max(0, Math.round(s * 10));
  const m = Math.floor(tenths / 600);
  const rest = (tenths - m * 600) / 10;
  return `${m}:${rest < 10 ? "0" : ""}${rest.toFixed(1)}`;
}

/** The lap clock text while animating (`tS` the sample time now) or at rest (`tS` null). */
export function clockText(tS: number | null, totalS: number): string {
  return tS === null ? `lap time ${formatClock(totalS)}` : `lap time ${formatClock(Math.min(tS, totalS))} of ${formatClock(totalS)}`;
}

export interface StepFacts {
  playing: boolean;
  reducedMotion: boolean;
  /** The cut shown before this one, or null if none. */
  fromCut: number | null;
  toCut: number;
  /** How long after the lap-end jump the samples arrived. */
  waitedMs: number;
  hasSamples: boolean;
}

/** Animate only a one-lap step forward while playing, with samples at hand soon enough, and never when
 * the person prefers reduced motion (then the map jumps to the lap end). */
export function shouldAnimate(f: StepFacts): boolean {
  return (
    f.playing &&
    !f.reducedMotion &&
    f.hasSamples &&
    f.toCut >= 1 &&
    f.fromCut !== null &&
    f.toCut === f.fromCut + 1 &&
    f.waitedMs <= ANIMATE_IF_READY_MS
  );
}

export function prefersReducedMotion(win: { matchMedia?: (q: string) => { matches: boolean } } | undefined = typeof window === "undefined" ? undefined : window): boolean {
  try {
    return !!win?.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  } catch {
    return false;
  }
}

export interface RunnerEnv {
  raf: (cb: (now: number) => void) => number;
  caf: (id: number) => void;
}

/** The animation clock. Sample time `t` (the API's t_s) runs from `startS` to `totalS` at real speed times
 * `getSpeed()`, read every frame, so a speed change continues from the current time without a jump.
 * `onFrame(t)` for t < totalS, then `onDone()`. Returns a cancel that stops it without calling `onDone`. */
export function runLapClock(
  env: RunnerEnv,
  totalS: number,
  getSpeed: () => number,
  onFrame: (tS: number) => void,
  onDone: (overshootS: number) => void,
  startS = 0,
): () => void {
  let id = 0;
  let last: number | null = null;
  let t = startS;
  let live = true;
  const tick = (now: number) => {
    if (!live) return;
    if (last !== null) t += ((now - last) / 1000) * getSpeed();
    last = now;
    if (!(t < totalS)) {
      live = false;
      onDone(t - totalS); // the time past the lap end, carried into the next lap's start
      return;
    }
    onFrame(t);
    id = env.raf(tick);
  };
  id = env.raf(tick);
  return () => {
    live = false;
    env.caf(id);
  };
}

/** Where the next lap's clock starts: the time the last frame overshot the lap end, so the clock runs on
 * without a gap. Never negative, never more than a second (a hidden tab must not skip into the next lap). */
export function carryStartS(overshootS: number): number {
  return Number.isFinite(overshootS) ? Math.min(1, Math.max(0, overshootS)) : 0;
}

/** The lap clock the views draw: the running clock of this lap; the carried start while its first frame is
 * not yet in; null (at rest, the last sample) when paused or when this lap is not animated. */
export function displayClock(f: {
  playing: boolean;
  animatable: boolean;
  clock: { key: string; t: number } | null;
  key: string;
  startS: number;
}): number | null {
  if (!f.playing || !f.animatable) return null;
  return f.clock && f.clock.key === f.key ? f.clock.t : f.startS;
}

/** How far through the lap the clock is, 0 to 1; null at rest. Display only: it moves the gap line's tip. */
export function lapFraction(tm: number | null, totalS: number): number | null {
  if (tm === null) return null;
  if (!(totalS > 0)) return 1;
  return Math.min(1, Math.max(0, tm / totalS));
}

export type MotionStatus = "none" | "running" | "done" | "idle";

/** How long Play waits at the cut now shown before moving to the next lap, or null to keep waiting for
 * the animation to finish (it then reports `done` and the rest follows). `idle` is a lap that is not
 * animated (jump); `none` is no report yet: the samples may still be arriving, so allow the late-fetch
 * window before stepping on. */
export function stepDelayMs(f: { replay: boolean; reducedMotion: boolean; status: MotionStatus }): number | null {
  if (!f.replay || f.reducedMotion) return STEP_MS;
  switch (f.status) {
    case "running":
      return null;
    case "done":
      return REST_AFTER_MS;
    case "idle":
      return STEP_MS;
    default:
      return ANIMATE_IF_READY_MS + STEP_MS;
  }
}

/** How long Play waits before moving to the next lap. While playing there is no rest between laps: when the
 * lap's animation is done and the next lap's data is already in the buffer, the next lap starts at once.
 * Null means keep waiting (the lap is running, or the next lap is not here yet: the last frame stays on
 * screen). A lap that was not animated keeps the plain pause, except the first step after Play is pressed. */
export function playStepDelayMs(f: {
  replay: boolean;
  reducedMotion: boolean;
  status: MotionStatus;
  ready: boolean;
  first: boolean;
}): number | null {
  if (!f.replay || f.reducedMotion) return f.ready ? STEP_MS : null;
  if (!f.ready) return null;
  switch (f.status) {
    case "running":
      return null;
    case "done":
      return 0;
    case "idle":
      return f.first ? 0 : STEP_MS;
    default:
      return ANIMATE_IF_READY_MS + STEP_MS; // no report yet: the samples may still be arriving
  }
}

/** Evidence tags, modes and caveats of the state's map plus the position samples. */
export function mapSummary(stateOutline: unknown, payload: PositionSamplesPayload | null): EvidenceSummary {
  return evidenceSummary(payload ? [stateOutline, payload] : stateOutline);
}

/** The one request the map may make: the positions of the cut now shown. Never a lap after it, and
 * none at cut 0 (the race has not started). */
export function positionsRequest(raceId: string | null, shownCut: number): { raceId: string; cut: number } | null {
  if (!raceId || !Number.isInteger(shownCut) || shownCut < 1) return null;
  return { raceId, cut: shownCut };
}

/** A parsed answer counts only while it is for the race and cut now shown; a late answer to an earlier
 * cut is ignored. */
export function currentLap(lap: PositionLap | null, raceId: string | null, shownCut: number): PositionLap | null {
  return lap && lap.raceId === raceId && lap.cut === shownCut ? lap : null;
}
