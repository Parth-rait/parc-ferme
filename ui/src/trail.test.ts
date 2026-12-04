// Real position samples on the map (D69): the trail, the animation and the cut rule. Pure functions
// only (no browser, no network). The payloads are synthetic with the real response shape.
import { describe, expect, test, vi } from "vitest";
import { createClient } from "./api";
import { buildMapFigure, trackMap } from "./charts";
import { stateAtLap20, stateAtLap0 } from "./fixtures";
import {
  ANIMATE_IF_READY_MS,
  carsAt,
  currentLap,
  mapSummary,
  parsePositions,
  positionAt,
  positionsRequest,
  progressAt,
  runsOf,
  shouldAnimate,
  trailAt,
  trailTraces,
  type StepFacts,
} from "./trail";
import type { PositionSamplesPayload } from "./types";

const RACE = "2024_monza";
const LAP_MS = 1500; // an arbitrary runner duration for the generic tests

function driver(code: string, rows: number[][], gaps: number[] = []) {
  return {
    driver: code,
    gaps_before: gaps,
    samples: {
      label: `${code}: position samples in the window [ex_ante]`,
      unit: "s, m, m",
      evidence: "MEASURED" as const,
      source: "positions",
      caveat: "Raw position samples, never interpolated.",
      mode: "ex_ante" as const,
      columns: ["t_s", "x_m", "y_m"],
      values: rows,
    },
  };
}

function payload(cut: number, drivers: ReturnType<typeof driver>[], race = RACE): PositionSamplesPayload {
  return {
    race_id: race,
    cut_lap: cut,
    lap: cut,
    from_lap: cut - 1,
    label: `Car positions from the end of the leader's lap ${cut - 1} to the end of lap ${cut} [ex_ante]`,
    window_start_s: null,
    window_end_s: null,
    drivers,
    message: null,
  };
}

// AAA: five samples, a gap before index 3 (between t=3 and t=20); BBB: a straight line, no gap.
const AAA = driver(
  "AAA",
  [
    [0.5, 0, 0],
    [1.5, 10, 0],
    [3, 20, 0],
    [20, 100, 50],
    [21, 110, 50],
  ],
  [3],
);
const BBB = driver("BBB", [[1, 0, 100], [11, 100, 100], [21, 200, 100]]);
const LAP38 = payload(38, [AAA, BBB]);

describe("parsePositions", () => {
  test("keeps exactly the API's samples and gaps, per driver", () => {
    const lap = parsePositions(LAP38, RACE, 38)!;
    expect(lap.cars.map((c) => c.driver)).toEqual(["AAA", "BBB"]);
    const a = lap.cars[0];
    expect(a.t).toEqual([0.5, 1.5, 3, 20, 21]);
    expect(a.x).toEqual([0, 10, 20, 100, 110]);
    expect(a.y).toEqual([0, 0, 0, 50, 50]);
    expect([...a.gaps]).toEqual([3]);
    expect(lap.cars[1].gaps.size).toBe(0);
    expect(lap.duration).toBe(21);
  });

  test("an answer for another race or cut is not accepted", () => {
    expect(parsePositions(LAP38, RACE, 39)).toBeNull();
    expect(parsePositions(LAP38, "2024_miami", 38)).toBeNull();
    expect(parsePositions(null, RACE, 38)).toBeNull();
  });

  test("cut 0 gives nothing, whatever arrives", () => {
    expect(parsePositions(payload(0, []), RACE, 0)).toBeNull();
    expect(parsePositions(payload(0, [AAA]), RACE, 0)).toBeNull();
  });

  test("a malformed row is dropped and the gap still marks the same pair of samples", () => {
    const d = driver("AAA", [[0, 0, 0], [1, 1, 1], [2, NaN, 2], [30, 9, 9], [31, 10, 10]], [3]);
    const car = parsePositions(payload(5, [d]), RACE, 5)!.cars[0];
    expect(car.t).toEqual([0, 1, 30, 31]);
    expect([...car.gaps]).toEqual([2]); // between t=1 and t=30
  });

  test("a gap that falls on a dropped row moves to the next kept sample", () => {
    const d = driver("AAA", [[0, 0, 0], [1, 1, 1], [0.5, 5, 5], [30, 9, 9]], [2]);
    const car = parsePositions(payload(5, [d]), RACE, 5)!.cars[0];
    expect(car.t).toEqual([0, 1, 30]);
    expect([...car.gaps]).toEqual([2]);
  });
});

describe("the trail is the samples, never a line across a gap", () => {
  const lap = parsePositions(LAP38, RACE, 38)!;
  const [a, b] = lap.cars;

  test("runs split at a gap and hold only response samples", () => {
    expect(runsOf(a)).toEqual([
      [[0, 0], [10, 0], [20, 0]],
      [[100, 50], [110, 50]],
    ]);
    expect(runsOf(b)).toEqual([[[0, 100], [100, 100], [200, 100]]]);
  });

  test("the plot line has a null (a break) at the gap and no point that is not a sample", () => {
    const t = trailTraces(lap, null, null, {})[0];
    expect(t.x).toEqual([0, 10, 20, null, 100, 110]);
    expect(t.y).toEqual([0, 0, 0, null, 50, 50]);
    expect((t as { connectgaps?: boolean }).connectgaps).toBe(false);
    const pts = (t.x as (number | null)[]).map((x, i) => [x, (t.y as (number | null)[])[i]]);
    const samples = a.t.map((_, i) => [a.x[i], a.y[i]]);
    for (const p of pts) if (p[0] !== null) expect(samples).toContainEqual(p);
  });

  test("no segment joins the sample before a gap to the one after it, at any time", () => {
    for (let tm = 0; tm <= 22; tm += 0.25) {
      for (const run of trailAt(a, tm)) {
        const pairs = run.slice(1).map((p, i) => [run[i], p]);
        for (const [p, q] of pairs) {
          const crosses = p[0] <= 20 && q[0] >= 100; // sample 2 (20, 0) to sample 3 (100, 50)
          expect(crosses).toBe(false);
        }
      }
    }
  });

  test("a mid-lap trail ends at the display point between two adjacent samples", () => {
    const runs = trailAt(a, 1.0); // between samples 0 (t 0.5) and 1 (t 1.5)
    expect(runs).toHaveLength(1);
    expect(runs[0].slice(0, 1)).toEqual([[0, 0]]);
    expect(runs[0][runs[0].length - 1]).toEqual([5, 0]);
  });
});

describe("animation positions lie between two adjacent samples", () => {
  const lap = parsePositions(LAP38, RACE, 38)!;
  const [a, b] = lap.cars;

  test("on a sample it is that sample; between, on the line of the two neighbours", () => {
    expect(positionAt(a, 1.5)).toMatchObject({ x: 10, y: 0, i0: 1, i1: 2 });
    const p = positionAt(b, 6)!; // halfway between t=1 and t=11
    expect(p).toMatchObject({ x: 50, y: 100, i0: 0, i1: 1, held: false });
  });

  test("for every time, the point is within the box of an adjacent pair, never skipping a sample", () => {
    for (const car of lap.cars) {
      for (let tm = -1; tm <= 25; tm += 0.1) {
        const p = positionAt(car, tm)!;
        expect(p.i1 - p.i0).toBeLessThanOrEqual(1);
        const lo = (v: number[]) => Math.min(v[p.i0], v[p.i1]) - 1e-9;
        const hi = (v: number[]) => Math.max(v[p.i0], v[p.i1]) + 1e-9;
        expect(p.x).toBeGreaterThanOrEqual(lo(car.x));
        expect(p.x).toBeLessThanOrEqual(hi(car.x));
        expect(p.y).toBeGreaterThanOrEqual(lo(car.y));
        expect(p.y).toBeLessThanOrEqual(hi(car.y));
      }
    }
  });

  test("inside a gap the car waits on the sample before it, then is on the one after it", () => {
    for (const tm of [3.01, 10, 19.99]) {
      const p = positionAt(a, tm)!;
      expect(p).toMatchObject({ x: 20, y: 0, i0: 2, i1: 2, held: true });
    }
    expect(positionAt(a, 20)).toMatchObject({ x: 100, y: 50, held: false });
    // never a point on the straight line from (20,0) to (100,50)
    for (let tm = 3; tm < 20; tm += 0.5) expect(positionAt(a, tm)!.x).toBe(20);
  });

  test("before the first and after the last sample it stays on them", () => {
    expect(positionAt(a, -5)).toMatchObject({ x: 0, y: 0 });
    expect(positionAt(a, 999)).toMatchObject({ x: 110, y: 50 });
  });

  test("at rest the markers are on each car's last sample only", () => {
    const state = trackMap(stateAtLap20);
    const cars = carsAt(lap, null, [
      { driver: "AAA", x: -1, y: -1 },
      { driver: "BBB", x: -2, y: -2 },
      { driver: "ZZZ", x: 7, y: 8 },
    ]);
    expect(cars).toEqual([
      { driver: "AAA", x: 110, y: 50 },
      { driver: "BBB", x: 200, y: 100 },
      { driver: "ZZZ", x: 7, y: 8 }, // no samples: the state's own lap-end point
    ]);
    expect(carsAt(null, null, state.cars)).toBe(state.cars); // not loaded yet: the state's points
  });

  test("the last animation frame is the resting picture", () => {
    expect(carsAt(lap, lap.duration, [{ driver: "AAA", x: 0, y: 0 }])).toEqual(carsAt(lap, null, [{ driver: "AAA", x: 0, y: 0 }]));
  });
});

describe("the animation runner", () => {
  test("progressAt is clamped", () => {
    expect(progressAt(-5, LAP_MS)).toBe(0);
    expect(progressAt(LAP_MS / 2, LAP_MS)).toBe(0.5);
    expect(progressAt(1e9, LAP_MS)).toBe(1);
  });
});

describe("when Play animates", () => {
  const base: StepFacts = { playing: true, reducedMotion: false, fromCut: 37, toCut: 38, waitedMs: 120, hasSamples: true };

  test("a one-lap step forward while playing, with samples in time", () => {
    expect(shouldAnimate(base)).toBe(true);
  });

  test("reduced motion: it jumps to the lap end", () => {
    expect(shouldAnimate({ ...base, reducedMotion: true })).toBe(false);
  });

  test("not when paused, scrubbed, stepping back or by more than one lap", () => {
    expect(shouldAnimate({ ...base, playing: false })).toBe(false);
    expect(shouldAnimate({ ...base, fromCut: 38 })).toBe(false);
    expect(shouldAnimate({ ...base, fromCut: 39 })).toBe(false);
    expect(shouldAnimate({ ...base, fromCut: 30 })).toBe(false);
    expect(shouldAnimate({ ...base, fromCut: null })).toBe(false);
  });

  test("the late-fetch rule is about 1 s: a later answer is not animated, an earlier one starts from t = 0", () => {
    expect(ANIMATE_IF_READY_MS).toBe(1000);
    expect(shouldAnimate({ ...base, waitedMs: ANIMATE_IF_READY_MS })).toBe(true);
    expect(shouldAnimate({ ...base, waitedMs: ANIMATE_IF_READY_MS + 1 })).toBe(false);
  });

  test("not when the samples came too late, or are missing, or at cut 0", () => {
    expect(shouldAnimate({ ...base, waitedMs: ANIMATE_IF_READY_MS + 1 })).toBe(false);
    expect(shouldAnimate({ ...base, hasSamples: false })).toBe(false);
    expect(shouldAnimate({ ...base, fromCut: -1, toCut: 0 })).toBe(false);
  });
});

describe("the cut rule", () => {
  test("the only request is for the cut now shown; none at cut 0", () => {
    expect(positionsRequest(RACE, 38)).toEqual({ raceId: RACE, cut: 38 });
    expect(positionsRequest(RACE, 0)).toBeNull();
    expect(positionsRequest(null, 5)).toBeNull();
    for (let cut = 1; cut <= 53; cut++) expect(positionsRequest(RACE, cut)!.cut).toBe(cut);
  });

  test("the client asks for exactly /api/race/positions at the given cut", async () => {
    const calls: string[] = [];
    const fetchImpl = vi.fn(async (url: string | URL | Request) => {
      calls.push(String(url));
      return new Response(JSON.stringify(LAP38), { status: 200, headers: { "Content-Type": "application/json" } });
    }) as unknown as typeof fetch;
    const client = createClient("http://api", fetchImpl);
    const r = await client.getPositions(RACE, 38);
    expect(calls).toEqual(["http://api/api/race/positions?race_id=2024_monza&cut_lap=38"]);
    expect(r.data.cut_lap).toBe(38);
  });

  test("a late answer for an earlier cut is ignored", () => {
    const old = parsePositions(payload(37, [AAA]), RACE, 37)!;
    const now = parsePositions(LAP38, RACE, 38)!;
    expect(currentLap(old, RACE, 38)).toBeNull();
    expect(currentLap(now, RACE, 38)).toBe(now);
    expect(currentLap(now, "2024_miami", 38)).toBeNull();
    expect(currentLap(now, RACE, 37)).toBeNull();
  });

  test("an answer labelled for a different cut than was asked is refused at parse time", () => {
    expect(parsePositions(payload(37, [AAA]), RACE, 38)).toBeNull();
  });
});

describe("cut 0 and the figure", () => {
  test("cut 0 draws no trail and no car; the map says the race has not started", () => {
    expect(trailTraces(null, null, null, {})).toEqual([]);
    const map = trackMap(stateAtLap0);
    const fig = buildMapFigure(map, null, {}, trailTraces(null, null, null, {}));
    expect(map.message).toBe("race not started");
    expect(fig.data.filter((t) => String(t.name).startsWith("trail "))).toHaveLength(0);
    for (const t of fig.data) expect((t.x ?? []).length).toBe(0);
  });

  test("the trail traces sit in the figure under the car dots, one per car, in the car's colour", () => {
    const lap = parsePositions(LAP38, RACE, 38)!;
    const colours = { AAA: "#111111", BBB: "#222222" };
    const fig = buildMapFigure(trackMap(stateAtLap20), "AAA", colours, trailTraces(lap, null, "AAA", colours));
    const names = fig.data.map((t) => String(t.name));
    expect(names.filter((n) => n.startsWith("trail "))).toEqual(["trail AAA", "trail BBB"]);
    expect(names.indexOf("cars")).toBe(names.length - 1);
    const t = fig.data.find((d) => d.name === "trail AAA")!;
    expect((t.line as { color: string }).color).toBe("#111111");
  });

  test("the evidence summary shows MEASURED, ex_ante and the API's own caveat", () => {
    const s = mapSummary(stateAtLap20.track_outline, LAP38);
    expect(s.evidence).toContain("MEASURED");
    expect(s.modes).toContain("ex_ante");
    expect(s.caveats).toContain("Raw position samples, never interpolated.");
  });
});
