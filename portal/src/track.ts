// The racing line for the Yeddah circuit (public/models/track), as the road's centreline.
// Computed once from the road mesh (`Object_4`, laid flat with no extra rotation): 240 samples along a hand-traced line,
// each snapped to the midpoint between the road's two edges by casting rays down onto the road, two passes, then a light
// 1-2-1 smoothing. Each point is [x, y, z, width]: y is the road surface height there, width the road width (clamped to
// 17..19 where the road widens at junctions). World units; the car is about 4.6 long and 1.8 wide.

import * as THREE from "three";

export const CENTRE: [number, number, number, number][] = [
  [-794.8, 1.3, 377.5, 17.3], [-798.3, 1.3, 362.5, 17.3], [-796.2, 1.3, 346.8, 17.3], [-790.9, 1.6, 331.8, 17.4], [-784.4, 1.6, 317.1, 17.4], [-777.6, 1.6, 302.6, 17.4],
  [-770.8, 1.6, 288.1, 17.4], [-763.7, 1.6, 273.7, 17.4], [-756, 1.6, 259.6, 17.4], [-747.7, 1.6, 246, 17.4], [-738.5, 1.6, 232.8, 17.4], [-728.7, 1.6, 220.1, 17.4],
  [-718.3, 1.6, 207.9, 17.4], [-707.1, 1.6, 196.4, 17.4], [-695.3, 1.6, 185.6, 17.4], [-683, 1.6, 175.4, 17.4], [-670, 1.6, 166, 17.4], [-656.5, 1.6, 157.3, 17.4],
  [-642.6, 1.6, 149.3, 17.4], [-628.3, 1.6, 142.1, 17.4], [-613.8, 1.6, 135.3, 17.4], [-599.2, 1.6, 128.5, 17.4], [-584.7, 1.6, 121.7, 17.4], [-570.2, 1.6, 114.9, 17.4],
  [-555.5, 1.6, 108.4, 17.4], [-540.5, 1.6, 102.8, 17.4], [-525.1, 1.6, 98.3, 17.4], [-509.5, 1.6, 94.7, 17.4], [-493.7, 1.6, 92.1, 17.4], [-477.7, 1.6, 90.7, 17.4],
  [-461.7, 1.6, 90.4, 17.4], [-445.6, 1.6, 91, 17.4], [-429.6, 1.6, 92.2, 17.4], [-413.7, 1.6, 93.6, 17.4], [-397.7, 1.6, 95, 17.4], [-381.7, 1.6, 96.4, 17.4],
  [-365.7, 1.6, 97.8, 17.4], [-349.8, 1.6, 98.7, 17.4], [-333.8, 1.6, 98.3, 17.4], [-317.9, 1.6, 96.1, 17.4], [-302.4, 1.6, 92.2, 17.4], [-287.5, 1.6, 86.5, 17.4],
  [-273.6, 1.6, 78.5, 17.4], [-261.9, 1.6, 67.9, 17.4], [-252.9, 1.6, 54.8, 17.4], [-245.1, 1.6, 40.9, 17.4], [-235.6, 1.6, 28.3, 17.4], [-223.2, 1.6, 18.3, 17.4],
  [-208.7, 1.6, 11.7, 17.5], [-193.2, 1.6, 8.1, 17.4], [-177.4, 1.6, 6.1, 17.4], [-161.5, 1.6, 4.5, 17.4], [-145.6, 1.6, 2.6, 17.4], [-129.7, 1.6, -0.2, 17.4],
  [-114.1, 1.6, -3.9, 17.4], [-98.9, 1.6, -8.4, 17.4], [-83.8, 1.6, -13.9, 17.4], [-69, 1.6, -20.3, 17.4], [-54.7, 1.6, -27.5, 17.4], [-40.9, 1.6, -35.5, 17.4],
  [-27.5, 1.6, -44.4, 17.4], [-14.6, 1.6, -54, 17.4], [-2.4, 1.6, -64.3, 17.4], [9.3, 1.6, -75.3, 17.4], [20.9, 1.6, -86.4, 17.5], [33.2, 1.6, -96.8, 17.4],
  // Here the outbound road (top at y 1.6) runs beside the lower return leg (1.3); these points are snapped to the
  // outbound road only, so the line does not hop across to the other leg and back.
  [46.1, 1.6, -106.3, 17.5], [61.6, 1.6, -116.5, 19], [78.6, 1.6, -125.6, 19], [95.6, 1.6, -132.8, 17.5], [105.1, 1.6, -135.9, 19],
  [119.9, 1.6, -140.1, 19], [137.2, 1.6, -144.2, 17.5], [152.7, 1.6, -150, 17.4], [167.8, 1.6, -155.7, 17.4], [182.5, 1.6, -162.1, 17.4], [196.9, 1.6, -169.1, 17.4],
  [211, 1.6, -176.8, 17.4], [224.9, 1.6, -184.7, 17.4], [238.7, 1.6, -192.9, 17.4], [252.2, 1.6, -201.6, 17.4], [265.4, 1.6, -210.7, 17.4], [278.8, 1.6, -219.6, 17.4],
  [292.5, 1.6, -227.9, 17.4], [306.5, 1.6, -235.8, 17.4], [320.8, 1.6, -243.1, 17.4], [335.2, 1.6, -250, 17.4], [349.9, 1.6, -256.4, 17.4], [365.1, 1.6, -261.5, 17.4],
  [380.8, 1.6, -264.3, 17.4], [396.5, 1.6, -263.2, 17.4], [411.2, 1.6, -257.7, 17.4], [424.2, 1.6, -248.5, 17.4], [436.6, 1.6, -238.5, 17.4], [450.4, 1.6, -231.1, 17.4],
  [465.8, 1.6, -227.9, 17.4], [481.8, 1.6, -228.7, 17.4], [497.6, 1.6, -231.4, 17.4], [513.5, 1.6, -234, 17.4], [529.4, 1.6, -235.5, 17.4], [545.4, 1.6, -236.1, 17.4],
  [561.4, 1.6, -235.9, 17.4], [577.4, 1.6, -234.9, 17.4], [593.4, 1.6, -234.1, 17.4], [609.4, 1.6, -234.4, 17.4], [625.4, 1.6, -236, 17.4], [641.1, 1.6, -238.8, 17.4],
  [656.6, 1.6, -242.9, 17.4], [671.7, 1.6, -248.4, 17.4], [686.4, 1.6, -254.9, 17.4], [700.5, 1.6, -262.3, 17.4], [714.2, 1.6, -270.6, 17.4], [727.4, 1.6, -279.9, 17.4],
  [740, 1.6, -289.7, 17.4], [753, 1.6, -299.1, 17.4], [766.7, 1.6, -307.3, 17.5], [781.4, 1.6, -313.7, 17.4], [796.5, 1.6, -318.6, 17.6], [812.1, 1.8, -321, 17.4],
  [827.1, 1.8, -317.9, 17.4], [838.7, 1.8, -308, 17.4], [843.5, 1.8, -293.4, 17.4], [840, 1.8, -278.3, 17.4], [829.3, 1.8, -266.8, 17.4], [815.2, 1.8, -259.9, 17.4],
  [800.2, 1.3, -254.9, 17.3], [785, 1.3, -250.1, 17.3], [769.7, 1.3, -245.3, 17.3], [754.4, 1.3, -240.5, 17.3], [739.1, 1.3, -235.6, 17.3], [723.8, 1.3, -230.8, 17.3],
  [708.5, 1.3, -225.9, 17.3], [693.2, 1.3, -221.1, 17.3], [677.9, 1.3, -216.3, 17.3], [662.6, 1.3, -211.5, 17.3], [647.3, 1.3, -206.7, 17.3], [632, 1.3, -201.8, 17.3],
  [616.6, 1.3, -197.3, 17.3], [601.1, 1.3, -193.3, 17.3], [585.4, 1.3, -189.8, 17.3], [569.6, 1.3, -187, 17.3], [553.8, 1.3, -184.7, 17.3], [537.8, 1.3, -182.9, 17.3],
  [521.9, 1.3, -181.6, 17.3], [505.8, 1.3, -180.6, 17.3], [489.8, 1.3, -179.5, 17.3], [473.8, 1.3, -178, 17.3], [457.9, 1.3, -176.3, 17.3], [442.1, 1.3, -176, 17.3],
  [426.9, 1.3, -179.7, 17.3], [413.2, 1.3, -187.5, 17.3], [400, 1.3, -196.7, 17.3], [385.7, 1.3, -203.6, 17.3], [370.2, 1.3, -206.9, 17.3], [354.3, 1.3, -207.1, 17.3],
  [338.5, 1.3, -204.8, 17.3], [323, 1.3, -200.6, 17.3], [307.7, 1.3, -195.8, 17.3], [292.6, 1.3, -190.4, 17.3], [278.6, 1.3, -182.9, 17.3], [267.3, 1.3, -172.2, 17.3],
  [258.5, 1.3, -158.9, 17.5], [249.4, 1.3, -145.8, 17.3], [237.6, 1.3, -135.5, 17.3], [223.6, 1.3, -128, 17.3], [208.8, 1.3, -122, 17.3], [193.3, 1.3, -118.4, 17.3],
  [177.3, 1.3, -117.5, 17.3], [161.4, 1.3, -118.5, 17.3], [145.4, 1.3, -120.2, 17.3], [129.4, 1.3, -120.6, 17.3], [113.6, 1.3, -118.1, 17.3], [99, 1.3, -112.3, 17.3],
  [86, 1.3, -103.2, 17.3], [75.3, 1.3, -91.4, 17.3], [67.6, 1.3, -77.7, 17.3], [61.3, 1.3, -63.1, 17.4], [52.4, 1.3, -50.4, 17.3], [38.9, 1.3, -42.3, 17.3],
  [23.9, 1.3, -36.6, 17.3], [9, 1.3, -30.8, 17.3], [-5.8, 1.3, -24.5, 17.3], [-20.5, 1.3, -18.1, 17.3], [-35.2, 1.3, -11.7, 17.3], [-49.9, 1.3, -5.3, 17.3],
  [-64.6, 1.3, 1.1, 17.3], [-79.3, 1.3, 7.5, 17.3], [-94, 1.3, 13.9, 17.3], [-109, 1.3, 19.7, 17.3], [-124.4, 1.3, 23.8, 17.3], [-140.2, 1.3, 25.9, 17.3],
  [-156.2, 1.3, 26.8, 17.3], [-172.1, 1.3, 27.4, 17.3], [-187.9, 1.3, 28.6, 17.3], [-202.3, 1.3, 34.6, 17.3], [-209.4, 1.3, 47.6, 17.7], [-209.6, 1.3, 63, 17.4],
  [-213.4, 1.3, 76.9, 18.3], [-224.6, 1.3, 87.5, 17.3], [-238.1, 1.3, 96.1, 17.3], [-251.7, 1.3, 104.6, 17.3], [-265.3, 1.3, 113.1, 17.3], [-278.9, 1.3, 121.6, 17.3],
  [-292.5, 1.3, 130.1, 17.3], [-306.1, 1.3, 138.6, 17.3], [-319.7, 1.3, 147.1, 17.3], [-333.4, 1.3, 155.7, 17.3], [-346.9, 1.3, 164.1, 17.3], [-360.5, 1.3, 172.6, 17.3],
  [-374.1, 1.3, 181.1, 17.3], [-387.7, 1.3, 189.6, 17.3], [-401.3, 1.3, 198.1, 17.3], [-414.9, 1.3, 206.6, 17.3], [-428.5, 1.3, 215.1, 17.3], [-442.1, 1.3, 223.6, 17.3],
  [-455.7, 1.3, 232.1, 17.3], [-469.3, 1.3, 240.6, 17.3], [-482.9, 1.3, 249.1, 17.3], [-496.6, 1.3, 257.5, 17.3], [-510.5, 1.3, 265.7, 17.3], [-524.5, 1.3, 273.6, 17.3],
  [-538.5, 1.3, 281.2, 17.3], [-552.8, 1.3, 288.6, 17.3], [-567.1, 1.3, 295.7, 17.3], [-581.5, 1.3, 302.8, 17.3], [-595.9, 1.3, 309.8, 17.3], [-610.4, 1.3, 316.8, 17.3],
  [-624.8, 1.3, 323.9, 17.3], [-639.2, 1.3, 330.9, 17.3], [-653.6, 1.3, 337.9, 17.3], [-668.1, 1.3, 345, 17.3], [-682.5, 1.3, 352, 17.3], [-696.9, 1.3, 359, 17.3],
  [-711.3, 1.3, 366.1, 17.3], [-725.7, 1.3, 373.1, 17.3], [-740.1, 1.3, 380.1, 17.3], [-754.6, 1.3, 386.9, 17.3], [-769.6, 1.3, 390.9, 17.3], [-784.2, 1.3, 388.2, 17.4],
];

/** The closed centreline through the road, at road-surface height. */
export function loopCurve(): THREE.CatmullRomCurve3 {
  return new THREE.CatmullRomCurve3(CENTRE.map(([x, y, z]) => new THREE.Vector3(x, y, z)), true, "centripetal");
}

/** Lap fraction for a scroll progress p in [0, 1], with no stops. Kept for reference; the page uses `timeline`. */
export const lapF = (p: number) => 0.005 + Math.min(1, Math.max(0, p)) * 0.99;

// —— the scroll timeline: one full lap, slowing to a creep at each checkpoint while its card is shown ——
//
//   intro | drive | creep past checkpoint 1 | drive | ... | creep past checkpoint 4 | drive to the line | outro
//
// Every bit of scroll moves something: the car never freezes. Between checkpoints it accelerates, cruises and brakes
// (cosine ramps, so its speed is continuous); through a checkpoint it rolls on at a creep while the card is up.
// Drives get scroll in proportion to lap distance, so evenly spaced checkpoints are evenly spaced in scroll too.

export const LAP_START = 0.005;
export const LAP_END = 1.005; // the whole lap, back over the start line (the stage wraps the fraction)
const INTRO = 0.05; // scroll spent on the title before the car moves
const OUTRO = 0.08; // scroll spent after the lap, revealing "Where to next"
const HOLD = 0.06; // scroll around each checkpoint (half before, half after) while its card is fully up
const FADE = 0.035; // scroll over which a card fades in before the hold and out after it
const CREEP = 0.08; // the car's speed through a checkpoint, as a share of its cruising speed
const RAMP = 0.3; // share of each drive spent accelerating, and again braking

export type Phase = "intro" | "drive" | "hold" | "outro";

export interface Frame {
  /** The car's lap fraction (may exceed 1 at the end of the lap; the stage wraps it). */
  lap: number;
  phase: Phase;
  /** The checkpoint whose card is on screen (−1 for none), and how present its card is, 0..1. */
  card: number;
  presence: number;
  /** "in" while the card arrives, "hold" while it is fully up, "out" while it leaves. */
  cardPhase: "in" | "hold" | "out" | "none";
  /** Where the scroll is through the card's whole window, −1 (arriving) .. 0 (at the checkpoint) .. 1 (gone). */
  cardT: number;
  /** 1 at the top of the page, falling to 0 as the intro ends (the title's exit). */
  intro: number;
  /** 0 until the lap is done, rising to 1 across the outro. */
  outro: number;
  /** Stop-to-stop only (0 elsewhere). The drive between two stops the car is on (−1 while at or near a stop or at
   *  the end), and how far along it, 0..1; the page shows a radio caption per leg. */
  leg: number;
  legT: number;
  /** 0..1: the car pulling into parc fermé after the last checkpoint; the stage lifts the camera overhead by it. */
  park: number;
  /** 0..1: how present the parc fermé panels (two tracks, the team) are; 1 at that stop. */
  parkPanel: number;
}

const clamp01 = (x: number) => Math.min(1, Math.max(0, x));
const smooth = (x: number, a: number, b: number) => {
  const t = clamp01((x - a) / (b - a));
  return t * t * (3 - 2 * t);
};

/** Distance covered by s along a speed profile that ramps 0→1 over r (cosine), holds 1, and ramps 1→0 over r; total w − r. */
function plateau(s: number, w: number, r: number): number {
  if (s <= 0) return 0;
  if (s >= w) return w - r;
  if (s < r) return s / 2 - (r / (2 * Math.PI)) * Math.sin((Math.PI * s) / r);
  if (s <= w - r) return r / 2 + (s - r);
  const t = s - (w - r);
  return r / 2 + (w - 2 * r) + t / 2 + (r / (2 * Math.PI)) * Math.sin((Math.PI * t) / r);
}

/** Build the timeline for checkpoints at the given lap fractions (ascending, inside LAP_START..LAP_END). */
export function timeline(stops: number[]): (p: number) => Frame {
  const points = [LAP_START, ...stops, LAP_END];
  const dists = points.slice(1).map((b, k) => b - points[k]);
  const total = dists.reduce((a, b) => a + b, 0);
  const driveScroll = 1 - INTRO - OUTRO - HOLD * stops.length;
  const isStop = (j: number) => j > 0 && j < points.length - 1;

  // one segment per drive, each carrying half of the hold at a checkpoint end
  type Seg = { p0: number; p1: number; from: number; to: number; h0: number; h1: number };
  const segs: Seg[] = [];
  const anchors: number[] = []; // scroll position of each checkpoint
  let p = INTRO;
  dists.forEach((d, k) => {
    const a = isStop(k) ? HOLD / 2 : 0;
    const b = isStop(k + 1) ? HOLD / 2 : 0;
    const len = (driveScroll * d) / total + a + b;
    segs.push({ p0: p, p1: p + len, from: points[k], to: points[k + 1], h0: a / len, h1: b / len });
    p += len;
    if (isStop(k + 1)) anchors.push(p);
  });
  const lapEndP = p; // = 1 − OUTRO

  const along = (s: Seg, u: number) => {
    const w = 1 - s.h0 - s.h1;
    const r = RAMP * w;
    const ramp = plateau(Math.min(Math.max(u - s.h0, 0), w), w, r) / (w - r);
    return CREEP * u + (1 - CREEP) * ramp;
  };

  return (raw: number): Frame => {
    const q = clamp01(raw);
    const f: Frame = {
      lap: LAP_START,
      phase: "intro",
      card: -1,
      presence: 0,
      cardPhase: "none",
      cardT: 0,
      intro: 1 - smooth(q, INTRO * 0.15, INTRO),
      outro: smooth(q, lapEndP, 1),
      leg: -1,
      legT: 0,
      park: 0,
      parkPanel: 0,
    };
    if (q >= lapEndP) {
      f.lap = LAP_END;
      f.phase = "outro";
    } else if (q > INTRO) {
      const s = segs.find((g) => q <= g.p1) ?? segs[segs.length - 1];
      const u = clamp01((q - s.p0) / (s.p1 - s.p0));
      f.lap = s.from + (s.to - s.from) * along(s, u);
      f.phase = "drive";
    }
    // the card: whichever checkpoint the scroll is nearest, inside its window
    const half = HOLD / 2;
    anchors.forEach((a, k) => {
      const d = q - a;
      if (Math.abs(d) > half + FADE) return;
      f.card = k;
      f.presence = 1 - smooth(Math.abs(d), half, half + FADE);
      f.cardPhase = Math.abs(d) <= half ? "hold" : d < 0 ? "in" : "out";
      f.cardT = d / (half + FADE);
      if (f.cardPhase === "hold") f.phase = "hold";
    });
    return f;
  };
}

// —— stop-to-stop driving (the page's virtual scroll) ——
//
// The page does not scroll natively. A wheel flick, swipe or key moves a target one stop on, and a damped spring
// carries a continuous position `s` there. Stops: 0 = start, 1..n = the checkpoints, n + 1 = parc fermé (the car
// pulls in after the last checkpoint and the camera lifts overhead; the two tracks and the team are shown there),
// n + 2 = "Where to next". The car drives linearly in `s` between stops (the spring supplies the easing), a stop's
// panel is fully up within a short distance of it, and each drive between stops is a "leg" with its radio caption.

const CARD_FULL = 0.08; // |s − stop| within which a card or panel is fully present
const CARD_GONE = 0.42; // and beyond which it has gone

export function stopFrames(stops: number[], parkLap: number): { count: number; frameAt: (s: number) => Frame } {
  const n = stops.length;
  const anchors = [LAP_START, ...stops, parkLap, parkLap]; // the car stays parked for "Where to next"
  const count = n + 3;
  const last = n + 2;
  const presence = (d: number) => 1 - smooth(Math.abs(d), CARD_FULL, CARD_GONE);
  const frameAt = (raw: number): Frame => {
    const s = Math.min(Math.max(raw, 0), last);
    const k = Math.min(Math.floor(s), last - 1);
    const u = s - k;
    const f: Frame = {
      lap: anchors[k] + (anchors[k + 1] - anchors[k]) * u,
      phase: s < 0.02 ? "intro" : s > n + 1.55 ? "outro" : "drive",
      card: -1,
      presence: 0,
      cardPhase: "none",
      cardT: 0,
      intro: 1 - smooth(s, 0.02, 0.45),
      outro: smooth(s, n + 1.55, n + 2),
      leg: -1,
      legT: 0,
      park: smooth(s, n + 0.3, n + 1),
      parkPanel: presence(s - (n + 1)),
    };
    // legs: the drives from the start to the first checkpoint, between checkpoints, and into parc fermé
    if (k <= n && u > 0.05 && u < 0.95) {
      f.leg = k;
      f.legT = u;
    }
    for (let i = 0; i < n; i++) {
      const d = s - (i + 1);
      if (Math.abs(d) >= CARD_GONE) continue;
      f.card = i;
      f.presence = presence(d);
      f.cardT = Math.max(-1, Math.min(1, d / CARD_GONE));
      f.cardPhase = Math.abs(d) <= CARD_FULL ? "hold" : d < 0 ? "in" : "out";
      if (f.cardPhase === "hold") f.phase = "hold";
    }
    return f;
  };
  return { count, frameAt };
}
