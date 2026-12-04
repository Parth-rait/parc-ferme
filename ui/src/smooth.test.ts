// Smooth Play: one lap of read-ahead during Play only, no idle time between laps, the map and charts
// stay mounted, and the gap line grows with the lap clock. Pure functions; no browser and no network.
import { readFileSync } from "node:fs";
import { describe, expect, test } from "vitest";
import { buildCharts, buildMapFigure, mapRange, maxLapPlotted, trackMap } from "./charts";
import { stateAtLap, stateAtLap20 } from "./fixtures";
import { createLapBuffer, prefetchTarget } from "./playbuffer";
import { carryStartS, displayClock, lapFraction, playStepDelayMs, runLapClock, type RunnerEnv } from "./trail";
import type { PositionSamplesPayload } from "./types";

const RACE = "2024_monza";
const src = (p: string) => readFileSync(new URL(p, import.meta.url), "utf8");

const posPayload = (cut: number): PositionSamplesPayload => ({
  race_id: RACE,
  cut_lap: cut,
  lap: cut,
  from_lap: cut - 1,
  label: "l",
  window_start_s: null,
  window_end_s: null,
  drivers: [],
  message: null,
});

describe("read-ahead: only while playing, one lap, only the shown cut otherwise", () => {
  const base = { playing: true, raceId: RACE, shownCut: 10, requestedCut: 10, total: 53 };

  test("while playing it targets the next lap, and only that", () => {
    expect(prefetchTarget(base)).toBe(11);
    expect(prefetchTarget({ ...base, shownCut: 0, requestedCut: 0 })).toBe(1);
  });

  test("paused, scrubbing, no race, nothing shown or a cut that is not the requested one: no read-ahead", () => {
    expect(prefetchTarget({ ...base, playing: false })).toBeNull();
    expect(prefetchTarget({ ...base, raceId: null })).toBeNull();
    expect(prefetchTarget({ ...base, shownCut: null })).toBeNull();
    expect(prefetchTarget({ ...base, requestedCut: 12 })).toBeNull(); // the user's cut is not the shown one yet
  });

  test("never beyond the last lap", () => {
    expect(prefetchTarget({ ...base, shownCut: 52, requestedCut: 52 })).toBe(53);
    expect(prefetchTarget({ ...base, shownCut: 53, requestedCut: 53 })).toBeNull();
    expect(prefetchTarget({ ...base, total: 0 })).toBeNull();
  });

  test("the buffer holds at most one lap, the one after the shown cut", () => {
    const b = createLapBuffer();
    b.anchor(RACE, 10, 11);
    expect(b.ahead()).toBe(11);
    b.putState(RACE, 12, stateAtLap(12)); // two laps ahead: refused
    b.putPositions(RACE, 12, posPayload(12));
    expect(b.state(RACE, 12)).toBeNull();
    expect(b.positions(RACE, 12)).toBeNull();
    b.anchor(RACE, 10, 12); // a target that is not shown + 1 is not accepted either
    expect(b.ahead()).toBeNull();
  });

  test("a buffered answer for another race or another cut is refused on the way in and on the way out", () => {
    const b = createLapBuffer();
    b.anchor(RACE, 10, 11);
    b.putState("2024_miami", 11, stateAtLap(11));
    b.putState(RACE, 11, stateAtLap(12)); // a state that is not for the cut it was filed under
    b.putPositions(RACE, 11, posPayload(12));
    expect(b.ready(RACE, 11)).toBe(false);
    b.putState(RACE, 11, stateAtLap(11));
    b.putPositions(RACE, 11, posPayload(11));
    expect(b.ready(RACE, 11)).toBe(true);
    expect(b.state(RACE, 11)!.cut_lap).toBe(11);
    expect(b.state(RACE, 10)).toBeNull(); // not exposed for any other cut
    expect(b.state(RACE, 12)).toBeNull();
    expect(b.positions(RACE, 10)).toBeNull();
    expect(b.state("2024_miami", 11)).toBeNull();
  });

  test("a failed read settles the entry so Play can fall back to a normal step", () => {
    const b = createLapBuffer();
    b.anchor(RACE, 10, 11);
    b.putState(RACE, 11, stateAtLap(11));
    expect(b.ready(RACE, 11)).toBe(false);
    b.fail(RACE, 11, "positions");
    expect(b.ready(RACE, 11)).toBe(true);
    expect(b.positions(RACE, 11)).toBeNull();
    const c = createLapBuffer();
    c.anchor(RACE, 10, 11);
    c.fail(RACE, 11, "state");
    expect(c.ready(RACE, 11)).toBe(true);
    expect(c.state(RACE, 11)).toBeNull();
  });

  test("clear (pause, scrub, a new cut or race) discards everything, including what was committed", () => {
    const b = createLapBuffer();
    b.anchor(RACE, 10, 11);
    b.putState(RACE, 11, stateAtLap(11));
    b.putPositions(RACE, 11, posPayload(11));
    b.commit(RACE, 11);
    expect(b.positions(RACE, 11)).not.toBeNull(); // the shown lap keeps its samples for the map
    b.clear();
    expect(b.ahead()).toBeNull();
    expect(b.state(RACE, 11)).toBeNull();
    expect(b.positions(RACE, 11)).toBeNull();
    expect(b.ready(RACE, 11)).toBe(false);
  });

  test("moving the anchor on drops the old entry; the committed lap's samples stay for the map only", () => {
    const b = createLapBuffer();
    b.anchor(RACE, 10, 11);
    b.putState(RACE, 11, stateAtLap(11));
    b.putPositions(RACE, 11, posPayload(11));
    b.commit(RACE, 11);
    b.anchor(RACE, 11, 12);
    expect(b.ahead()).toBe(12);
    expect(b.ready(RACE, 12)).toBe(false);
    expect(b.state(RACE, 11)).toBeNull(); // the state was applied; it is not served again
    expect(b.positions(RACE, 11)!.cut_lap).toBe(11);
    expect(b.positions(RACE, 12)).toBeNull();
  });

  test("the shell only reads ahead through the buffer, and a non-Play view asks only for the shown cut", () => {
    const app = src("./App.tsx");
    expect(app).toContain("prefetchTarget(");
    expect(app).toMatch(/playing[\s\S]{0,40}prefetchTarget|prefetchTarget\(\{[\s\S]{0,80}playing/);
    const panels = src("./components/useReplayMotion.ts");
    expect(panels).toContain("positionsRequest(raceId, cut)"); // the map's own request is the shown cut
    expect(panels).not.toMatch(/cut\s*\+\s*1/);
  });
});

describe("no idle time between laps while playing", () => {
  const ok = { replay: true, reducedMotion: false, ready: true, first: false };

  test("the next lap starts the moment the animation is done, when its data is buffered", () => {
    expect(playStepDelayMs({ ...ok, status: "done" })).toBe(0);
  });

  test("while the lap runs, or when the next lap is not buffered yet, Play waits and shows the last frame", () => {
    expect(playStepDelayMs({ ...ok, status: "running" })).toBeNull();
    expect(playStepDelayMs({ ...ok, status: "done", ready: false })).toBeNull();
  });

  test("the first step after pressing Play does not wait; a lap that was not animated keeps the plain pause", () => {
    expect(playStepDelayMs({ ...ok, status: "idle", first: true })).toBe(0);
    expect(playStepDelayMs({ ...ok, status: "idle" })).toBeGreaterThan(0);
  });

  test("reduced motion and the other modes keep the plain pause", () => {
    expect(playStepDelayMs({ ...ok, status: "done", reducedMotion: true })).toBeGreaterThan(0);
    expect(playStepDelayMs({ ...ok, status: "none", replay: false })).toBeGreaterThan(0);
  });

  test("a clock that overshoots the lap end carries the overshoot into the next lap's start", () => {
    let id = 0;
    const q = new Map<number, (n: number) => void>();
    const env: RunnerEnv = { raf: (cb) => (q.set(++id, cb), id), caf: (i) => void q.delete(i) };
    const step = (now: number) => {
      const cbs = [...q.values()];
      q.clear();
      cbs.forEach((cb) => cb(now));
    };
    let over = -1;
    runLapClock(env, 10, () => 1, () => {}, (o) => (over = o));
    step(0);
    step(9900);
    step(10150); // 0.15 s past the end
    expect(over).toBeCloseTo(0.15, 6);
    expect(carryStartS(over)).toBeCloseTo(0.15, 6);
    expect(carryStartS(-3)).toBe(0);
    expect(carryStartS(500)).toBeLessThanOrEqual(1); // a hidden tab never skips into the next lap
    expect(carryStartS(Number.NaN)).toBe(0);
  });

  test("the displayed clock is the running clock, the held end of the last lap, or at rest", () => {
    const f = { playing: true, animatable: true, key: "m:5", startS: 0.1 };
    expect(displayClock({ ...f, clock: null })).toBe(0.1); // new lap: starts at once from the carried time
    expect(displayClock({ ...f, clock: { key: "m:5", t: 33 } })).toBe(33);
    expect(displayClock({ ...f, clock: { key: "m:4", t: 90 } })).toBe(0.1); // the old lap's clock is not reused
    expect(displayClock({ ...f, playing: false, clock: { key: "m:5", t: 33 } })).toBeNull(); // pause: back to rest
    expect(displayClock({ ...f, animatable: false, clock: null })).toBeNull();
  });

  test("lap fraction is clamped and null at rest", () => {
    expect(lapFraction(null, 90)).toBeNull();
    expect(lapFraction(45, 90)).toBe(0.5);
    expect(lapFraction(-1, 90)).toBe(0);
    expect(lapFraction(120, 90)).toBe(1);
    expect(lapFraction(5, 0)).toBe(1);
  });
});

describe("the map and charts stay mounted between laps", () => {
  test("no component of the replay carries a key that follows the cut, and the state is never blanked by a step", () => {
    const app = src("./App.tsx");
    const replay = src("./modes/ReplayMode.tsx");
    const panels = src("./components/TrackPanels.tsx");
    for (const text of [app, replay, panels]) expect(text).not.toMatch(/key=\{[^}]*(cut|lap|Lap)[^}]*\}\s*(client|state|pinned|\/|>)/);
    expect(app).not.toMatch(/<View[^>]*\skey=/);
    expect(replay).not.toMatch(/<(TrackMapPanel|GapPanel)[^>]*\skey=/);
    // the state is emptied only when a race is opened, never to load a lap
    expect(app.match(/setState\(null\)/g)).toHaveLength(1);
    expect(app).toMatch(/openRace[\s\S]{0,200}setState\(null\)/);
  });

  test("the position samples are not cleared when the cut changes", () => {
    const hook = src("./components/useReplayMotion.ts");
    expect(hook).not.toMatch(/setGot\(null\)/);
  });

  test("the map has a fixed range per race: the same outline gives the same figure range at every cut", () => {
    const a = trackMap(stateAtLap(5));
    const b = trackMap(stateAtLap(38));
    const r1 = mapRange(null, a.outline, a.cars)!;
    const r2 = mapRange(r1, b.outline, b.cars)!;
    expect(r2).toBe(r1); // contained: the very same object, so the axes do not move
    const fig = buildMapFigure(a, null, {}, [], r1);
    expect(fig.layout.xaxis!.range).toEqual(r1.x);
    expect(fig.layout.yaxis!.range).toEqual(r1.y);
    expect(fig.layout.xaxis!.autorange).toBe(false);
    expect(fig.layout.uirevision).toBeDefined();
    // it grows only to take in a point outside it, never shrinks
    const wide = mapRange(r1, [[r1.x[1] + 1000, 0]], [])!;
    expect(wide.x[1]).toBeGreaterThan(r1.x[1]);
    expect(wide.x[0]).toBe(r1.x[0]);
    expect(mapRange(null, [], [])).toBeNull();
  });

  test("layouts carry a stable uirevision and the chart wrapper reserves its height", () => {
    const chart = src("./components/PlotlyChart.tsx");
    expect(chart).toContain("uirevision");
    expect(chart).toMatch(/minHeight|height: props\.height/);
  });
});

describe("the gap chart follows the lap clock", () => {
  const gap = (frac: number | null, pinned: string | null = null) =>
    buildCharts(stateAtLap20, pinned, frac).find((c) => c.id === "gap")!;
  const series = (frac: number | null, d: string) => {
    const t = gap(frac).data.find((x) => x.name === d)!;
    return { x: t.x as number[], y: t.y as (number | null)[], t };
  };

  test("the leader-lap lollipop chart is gone; only the lap-by-lap gap line remains", () => {
    const ids = buildCharts(stateAtLap20).map((c) => c.id);
    expect(ids).not.toContain("gap-now");
    expect(ids).toEqual(["gap", "stints", "pace"]);
    expect(src("./glossary.ts")).not.toMatch(/first gap chart/i);
  });

  test("at rest and at the end of the lap the line is the API's, to the cut", () => {
    const rest = series(null, "BBB");
    const end = series(1, "BBB");
    expect(end.x).toEqual(rest.x);
    expect(end.y).toEqual(rest.y);
    expect(Math.max(...rest.x)).toBe(20);
  });

  test("mid-lap each line ends between its lap N-1 and lap N points, in step with the fraction", () => {
    const rest = series(null, "BBB");
    const y19 = rest.y[rest.x.indexOf(19)]!;
    const y20 = rest.y[rest.x.indexOf(20)]!;
    for (const f of [0, 0.25, 0.5, 0.9]) {
      const s = series(f, "BBB");
      expect(s.x[s.x.length - 1]).toBeCloseTo(19 + f, 9);
      expect(s.y[s.y.length - 1]!).toBeCloseTo(y19 + f * (y20 - y19), 9);
      expect(s.x.length).toBe(rest.x.length); // one tip in place of the lap N point
      expect(s.x.slice(0, -1)).toEqual(rest.x.slice(0, -1)); // every earlier point is the API's, untouched
      expect(s.y.slice(0, -1)).toEqual(rest.y.slice(0, -1));
    }
  });

  test("never past the lap N point and never a later lap, whatever the fraction", () => {
    const leaky = structuredClone(stateAtLap20);
    leaky.gap_trace.push({ lap: 21, gaps: leaky.gap_trace[0].gaps });
    for (const f of [0, 0.5, 0.999, 1, 2, -1]) {
      const c = buildCharts(leaky, null, f).find((x) => x.id === "gap")!;
      expect(maxLapPlotted(c)).toBeLessThanOrEqual(20);
    }
  });

  test("tooltips show only API values: the tip carries the lap N-1 reading, not an interpolated one", () => {
    const rest = series(null, "BBB");
    const s = series(0.5, "BBB");
    const t = s.t as { hovertext?: string[]; hovertemplate?: string };
    expect(t.hovertemplate).toContain("hovertext");
    expect(t.hovertemplate).not.toContain("%{y");
    const last = t.hovertext![t.hovertext!.length - 1];
    expect(last).toContain("lap 19");
    expect(last).toContain(rest.y[rest.x.indexOf(19)]!.toFixed(3));
    expect(last).not.toContain(((rest.y[rest.x.indexOf(19)]! + rest.y[rest.x.indexOf(20)]!) / 2).toFixed(3));
    // the other points still read their own lap and value
    expect(t.hovertext![0]).toBe(`BBB lap ${rest.x[0]}: ${rest.y[0]!.toFixed(3)} s`);
  });

  test("a car with no reading to grow from waits at its previous point: no number is invented", () => {
    const s = structuredClone(stateAtLap20);
    const lap19 = s.gap_trace.find((p) => p.lap === 19)!;
    lap19.gaps.find((g) => g.driver === "BBB")!.gap_to_leader = null as never;
    const b = buildCharts(s, null, 0.5).find((c) => c.id === "gap")!.data.find((t) => t.name === "BBB")!;
    expect(Math.max(...((b.x as number[]).filter((_, i) => (b.y as (number | null)[])[i] !== null)))).toBeLessThanOrEqual(18);
    expect(b.connectgaps).toBe(false);
  });

  test("the chart is about 1.6 times taller than before and the height is reserved", () => {
    const panels = src("./components/TrackPanels.tsx");
    expect(panels).toMatch(/GAP_CHART_HEIGHT = 480/);
    expect(panels).toMatch(/id="gap" height=\{GAP_CHART_HEIGHT\}/);
    expect(panels).not.toContain("GapNowPanel");
  });
});
