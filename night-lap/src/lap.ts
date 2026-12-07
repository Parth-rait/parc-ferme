// The lap: where the car is for a given scroll position. Pure data and arithmetic, no three.js, so it can be checked
// on its own. Distances are metres along the Grand Prix centre line traced from the Shanghai model
// (scripts/build_night_assets.py); s = 0 is the start line on the main straight, heading for Turn 1.

import shanghai from "./data/shanghai.json";

export interface LapData {
  length: number;
  step: number;
  points: [number, number, number][];
  halfWidth: number[];
}

export const LAP = shanghai as unknown as LapData;
export const LENGTH = LAP.length;

const wrap = (s: number) => ((s % LENGTH) + LENGTH) % LENGTH;

/** Catmull-Rom position on the closed centre line at distance s (metres). */
export function pointAt(s: number, out: [number, number, number] = [0, 0, 0]): [number, number, number] {
  const n = LAP.points.length;
  const u = wrap(s) / LAP.step;
  const i = Math.floor(u);
  const t = u - i;
  const p0 = LAP.points[(i - 1 + n) % n];
  const p1 = LAP.points[i % n];
  const p2 = LAP.points[(i + 1) % n];
  const p3 = LAP.points[(i + 2) % n];
  const t2 = t * t;
  const t3 = t2 * t;
  for (let k = 0; k < 3; k++) {
    out[k] =
      0.5 *
      (2 * p1[k] + (-p0[k] + p2[k]) * t + (2 * p0[k] - 5 * p1[k] + 4 * p2[k] - p3[k]) * t2 + (-p0[k] + 3 * p1[k] - 3 * p2[k] + p3[k]) * t3);
  }
  return out;
}

/** Unit tangent (x, z) in the direction of travel. */
export function headingAt(s: number): [number, number] {
  const a = pointAt(s - 1.5);
  const b = pointAt(s + 1.5);
  const dx = b[0] - a[0];
  const dz = b[2] - a[2];
  const l = Math.hypot(dx, dz) || 1;
  return [dx / l, dz / l];
}

export function halfWidthAt(s: number): number {
  const n = LAP.halfWidth.length;
  const u = wrap(s) / LAP.step;
  const i = Math.floor(u);
  const t = u - i;
  return LAP.halfWidth[i % n] * (1 - t) + LAP.halfWidth[(i + 1) % n] * t;
}

// ———————————— corners, as the HUD names them ————————————
// Ranges come from the curvature peaks the build script prints (T6 and T14 are the two ~15 m hairpins).
const CORNERS: [number, number, string][] = [
  [0, 380, "Main straight"],
  [380, 760, "Turns 1 and 2"],
  [760, 990, "Turns 3 and 4"],
  [990, 1430, "Turn 5"],
  [1430, 1570, "Turn 6 · hairpin"],
  [1570, 1780, "Towards Turn 7"],
  [1780, 2080, "Turns 7 and 8"],
  [2080, 2380, "Turn 9"],
  [2380, 2620, "Turn 10"],
  [2620, 2980, "Towards Turn 11"],
  [2980, 3140, "Turns 11 and 12"],
  [3140, 3480, "Turn 13"],
  [3480, 4630, "Back straight"],
  [4630, 4730, "Turn 14 · hairpin"],
  [4730, 4900, "Turn 15"],
  [4900, 5120, "Turn 16"],
  [5120, Infinity, "Main straight"],
];

export function cornerAt(s: number): string {
  const x = wrap(s);
  for (const [a, b, name] of CORNERS) if (x >= a && x < b) return name;
  return "Main straight";
}

// ———————————— stops and the scroll schedule ————————————
export type StopId = "start" | "pitwall" | "world" | "halo";

export interface Stop {
  id: StopId;
  /** Distance driven from the start line. */
  d: number;
  /** Scroll progress at which the car arrives, and at which it leaves again. */
  arrive: number;
  leave: number;
}

// The page drives the first half of the lap only, with the three stops spaced evenly along it (legs of 950, 850 and
// 900 m) and every leg given the same scroll, so the car covers the road at the same rate all the way. The opening is
// the reveal round the car on the grid; the last stop is held to the end of the lap section.
export const HALF = 2700;
const REVEAL = 0.16;
const LEG = 0.2;
const HOLD = 0.08;
export const STOPS: Stop[] = [
  { id: "start", d: 0, arrive: 0, leave: REVEAL },
  { id: "pitwall", d: 950, arrive: REVEAL + LEG, leave: REVEAL + LEG + HOLD },
  { id: "world", d: 1800, arrive: REVEAL + 2 * LEG + HOLD, leave: REVEAL + 2 * LEG + 2 * HOLD },
  { id: "halo", d: HALF, arrive: REVEAL + 3 * LEG + 2 * HOLD, leave: 1 },
];

/** Fraction of a leg covered at time t in [0, 1]: speed ramps up, cruises, and ramps down (a trapezoid). */
export function leg(t: number, ramp = 0.16) {
  const v = 1 / (1 - ramp);
  if (t <= 0) return 0;
  if (t >= 1) return 1;
  if (t < ramp) return (v * t * t) / (2 * ramp);
  if (t > 1 - ramp) return 1 - (v * (1 - t) * (1 - t)) / (2 * ramp);
  return v * (t - ramp / 2);
}

/** Distance driven (metres from the start line) at scroll progress p in [0, 1]. */
export function distanceAt(p: number): number {
  for (let i = 0; i < STOPS.length - 1; i++) {
    const a = STOPS[i];
    const b = STOPS[i + 1];
    if (p <= a.leave) return a.d;
    if (p < b.arrive) return a.d + (b.d - a.d) * leg((p - a.leave) / (b.arrive - a.leave));
  }
  return STOPS[STOPS.length - 1].d;
}

/** The stop the car is parked at, if any, and how far into its hold (0..1). */
export function stopAt(p: number): { stop: Stop; t: number } | null {
  for (const s of STOPS) if (p >= s.arrive && p <= s.leave && s.leave > s.arrive) return { stop: s, t: (p - s.arrive) / (s.leave - s.arrive) };
  return null;
}

// ———————————— gantries: the words over the road between stops ————————————
export interface Gantry {
  s: number;
  text: string;
}

// Two over each leg, read in order on the way to the last stop.
export const GANTRIES: Gantry[] = [
  { s: 200, text: "ONLY WHAT WAS KNOWN AT THE TIME" },
  { s: 780, text: "THE SIMULATOR MAKES THE NUMBERS" },
  { s: 1150, text: "THE AGENTS EXPLAIN THEM" },
  { s: 1660, text: "GOOD CALL · MISTAKE · UNLUCKY · LUCKY" },
  { s: 2150, text: "EVERY NUMBER SAYS WHERE IT CAME FROM" },
  { s: 2610, text: "A PERSON MAKES THE CALL" },
];
