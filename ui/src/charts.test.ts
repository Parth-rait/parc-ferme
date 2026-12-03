import { describe, expect, test } from "vitest";
import {
  buildCharts,
  buildMapFigure,
  evidenceSummary,
  formatFigure,
  maxLapPlotted,
  notYetTimedRows,
  racePicker,
  seasonsOf,
  tableCells,
  towerRows,
  trackMap,
  weekendCells,
  whatIfPanel,
  auditPanel,
  VERDICT_WORDING,
} from "./charts";
import {
  RACE_LAPS,
  auditResponse,
  auditUnavailable,
  fig,
  lab,
  racesWithAWetRace,
  stateAtLap,
  stateAtLap0,
  stateAtLap1,
  stateAtLap20,
  stateAtLap38,
  whatIfResponse,
} from "./fixtures";
import type { RaceState } from "./types";

/** A server that leaks: laps after the cut are present in every lap-bearing block. The UI must
 * still not plot them (defence in depth; the API's own leak tests are the first line). */
function leaky(cut: number): RaceState {
  const s = structuredClone(stateAtLap(cut));
  for (const extra of [cut + 1, cut + 2, cut + 3]) {
    s.gap_trace.push({
      lap: extra,
      gaps: [{ driver: "AAA", gap_to_leader: lab(`Gap at lap ${extra}`, 1.5, "s") }],
    });
    for (const d of s.pace_by_tyre_age) {
      const last = d.stints[d.stints.length - 1];
      last.points.push({
        lap: lab("Lap", extra, "lap"),
        tyre_age: lab("Tyre age", 30, "laps", "INFERRED", "x"),
        lap_time: lab("Lap time", 90, "s"),
      });
    }
  }
  for (const d of s.stints) {
    const last = d.stints[d.stints.length - 1];
    last.last_lap_at_cut = lab("Last lap of stint so far", cut + 3, "lap");
    last.laps_at_cut = lab("Laps in stint so far", cut + 3, "laps", "INFERRED", "x");
  }
  return s;
}

describe("the plan's four tests", () => {
  test("no chart plots a lap after the cut", () => {
    for (const fixture of [stateAtLap20, leaky(20)]) {
      const charts = buildCharts(fixture);
      expect(charts.length).toBeGreaterThan(0);
      for (const f of charts) expect(maxLapPlotted(f)).toBeLessThanOrEqual(20);
    }
  });

  test("every number shown carries its evidence label", () => {
    const cells = tableCells(whatIfPanel(whatIfResponse));
    expect(cells.length).toBeGreaterThan(5);
    for (const cell of cells) expect(cell.evidence).toBeDefined();
  });

  test("the map shows no outline and no cars before the start", () => {
    const map = trackMap(stateAtLap0);
    expect(map.outline).toHaveLength(0);
    expect(map.cars).toHaveLength(0);
    expect(map.message).toBe("race not started");
  });

  test("a refused race cannot be opened", () => {
    expect(racePicker(racesWithAWetRace).find((r) => r.raceId === "2024_wet_fixture")?.openable).toBe(false);
  });
});

describe("laps after the cut", () => {
  test("the pace chart plots no lap after the cut, at any cut", () => {
    for (const cut of [1, 2, 5, 20, 21, 22, 38, RACE_LAPS]) {
      for (const state of [stateAtLap(cut), leaky(cut)]) {
        const pace = buildCharts(state).find((c) => c.id === "pace");
        expect(pace).toBeDefined();
        expect(maxLapPlotted(pace!)).toBeLessThanOrEqual(cut);
      }
    }
    // not vacuous: a real cut does plot laps
    const pace = buildCharts(stateAtLap38).find((c) => c.id === "pace")!;
    expect(maxLapPlotted(pace)).toBe(38);
  });

  test("the gap chart has no points after the cut and an x axis spanning the whole race", () => {
    for (const state of [stateAtLap20, leaky(20)]) {
      const gap = buildCharts(state).find((c) => c.id === "gap")!;
      const points: number[] = [];
      for (const t of gap.data) {
        const xs = (t.x ?? []) as (number | null)[];
        const ys = (t.y ?? []) as (number | null)[];
        xs.forEach((x, i) => {
          if (x !== null && ys[i] !== null && ys[i] !== undefined) points.push(x);
        });
      }
      expect(points.length).toBeGreaterThan(0);
      expect(Math.max(...points)).toBe(20);
      expect(gap.layout.xaxis?.range).toEqual([1, RACE_LAPS]);
      // the laps after the cut are shaded and empty
      const shapes = gap.layout.shapes ?? [];
      expect(shapes.some((s) => s.x0 === 20 && s.x1 === RACE_LAPS)).toBe(true);
    }
  });

  test("the stint chart ends at the cut even if the API sent a later lap", () => {
    const stints = buildCharts(leaky(20)).find((c) => c.id === "stints")!;
    expect(maxLapPlotted(stints)).toBeLessThanOrEqual(20);
    expect(maxLapPlotted(buildCharts(stateAtLap38).find((c) => c.id === "stints")!)).toBe(38);
  });

  test("before the start nothing is plotted", () => {
    for (const c of buildCharts(stateAtLap0)) expect(maxLapPlotted(c)).toBe(0);
  });

  test("a missing gap is a gap in the line, never a made-up number", () => {
    const gap = buildCharts(stateAtLap20).find((c) => c.id === "gap")!;
    const ccc = gap.data.find((t) => t.name === "CCC")!;
    const ys = ccc.y as (number | null)[];
    expect(ys[(ccc.x as number[]).indexOf(7)]).toBeNull(); // lap 7
    expect(ccc.connectgaps).toBe(false);
  });
});

describe("track map", () => {
  test("from cut 1 it has the outline and the cars at the API's positions", () => {
    const map = trackMap(stateAtLap20);
    expect(map.outline.length).toBe(60);
    expect(map.cars.map((c) => c.driver)).toEqual(["AAA", "BBB", "CCC", "DDD"]);
    expect(map.message).toBeNull();
    const first = stateAtLap20.track_outline.cars[0];
    expect(map.cars[0].x).toBe(first.x_m!.figure.value);
    expect(map.cars[0].y).toBe(first.y_m!.figure.value);
  });

  test("equal axis scale, three-letter codes, no team colours", () => {
    const f = buildMapFigure(trackMap(stateAtLap20), "BBB");
    expect(f.layout.yaxis?.scaleanchor).toBe("x");
    expect(f.layout.yaxis?.scaleratio).toBe(1);
    const dots = f.data.find((t) => t.name === "cars")!;
    expect(dots.text).toEqual(["AAA", "BBB", "CCC", "DDD"]);
    expect(dots.mode).toContain("text");
  });

  test("an empty map still has a layout and no data points", () => {
    const f = buildMapFigure(trackMap(stateAtLap0), null);
    for (const t of f.data) expect((t.x ?? []).length).toBe(0);
  });
});

describe("timing tower", () => {
  test("at cut 1 only the leader is timed; the others are 'on lap 1'", () => {
    expect(stateAtLap1.timing_tower.rows).toHaveLength(1);
    const rows = notYetTimedRows(stateAtLap1);
    expect(rows.map((r) => r.driver)).toEqual(["BBB", "CCC", "DDD"]);
    for (const r of rows) expect(r.text).toBe("on lap 1");
    expect(towerRows(stateAtLap1).map((r) => r.kind)).toEqual(["timed", "not_yet_timed", "not_yet_timed", "not_yet_timed"]);
  });

  test("after lap 1 nobody is 'on lap 1'", () => {
    expect(notYetTimedRows(stateAtLap20)).toEqual([]);
  });

  test("the cells keep the API's figure and its evidence label", () => {
    const row = towerRows(stateAtLap20)[0];
    const gap = row.cells.find((c) => c.key === "gap_to_leader")!;
    expect(gap.evidence).toBe("MEASURED");
    expect(gap.mode).toBe("ex_ante");
    const age = row.cells.find((c) => c.key === "tyre_age")!;
    expect(age.evidence).toBe("INFERRED");
    expect(age.caveat).toBeTruthy();
  });

  test("at cut 0 the tower is the qualifying classification, labelled as such", () => {
    const rows = towerRows(stateAtLap0);
    expect(rows).toHaveLength(4);
    expect(rows.every((r) => r.kind === "quali")).toBe(true);
    expect(rows[0].cells.some((c) => c.key === "best_lap_time")).toBe(true);
  });
});

describe("race picker", () => {
  test("refused races show their code and are not openable; the others are", () => {
    const picks = racePicker(racesWithAWetRace);
    const wet = picks.find((r) => r.raceId === "2024_wet_fixture")!;
    expect(wet.code).toBe("UNSUPPORTED_RACE_CONDITION");
    expect(wet.openable).toBe(false);
    expect(picks.find((r) => r.raceId === "2022_imola")!.code).toBe("INSUFFICIENT_DATA");
    expect(picks.find((r) => r.raceId === "2024_monza")!.openable).toBe(true);
  });

  test("an entry that says ok but is not marked openable is not openable", () => {
    const odd = { ...racesWithAWetRace[0], openable: false };
    expect(racePicker([odd])[0].openable).toBe(false);
  });

  test("seasons come from the list, in order", () => {
    expect(seasonsOf(racePicker(racesWithAWetRace))).toEqual([2022, 2023, 2024]);
  });
});

describe("panels and labels", () => {
  test("a figure without an evidence label is not hidden: it shows up undefined", () => {
    const bad = { ...whatIfResponse, delta_pts: { value: 1, unit: "points" } as never };
    const cells = tableCells(whatIfPanel(bad));
    expect(cells.some((c) => c.evidence === undefined)).toBe(true);
  });

  test("the what-if panel carries the response's own caveats", () => {
    const panel = whatIfPanel(whatIfResponse);
    expect(panel.caveats).toEqual(whatIfResponse.caveats);
    expect(panel.status).toBe("ok");
  });

  test("an unavailable audit has no cells and says why", () => {
    const panel = auditPanel(auditUnavailable);
    expect(tableCells(panel)).toHaveLength(0);
    expect(panel.status).toBe("unavailable");
    expect(panel.reason).toMatch(/scrub/);
  });

  test("the audit panel words the verdict as the model's judgement and keeps the ex_post mode", () => {
    const panel = auditPanel(auditResponse);
    expect(panel.verdict).toBe("Mistake");
    expect(VERDICT_WORDING.too_close_to_call).toBe("Too close to call");
    const post = tableCells(panel).find((c) => c.label.includes("ex_post") || c.mode === "ex_post");
    expect(post?.mode).toBe("ex_post");
    for (const c of tableCells(panel)) expect(c.evidence).toBe("MODELLED");
  });

  test("evidence summary lists the evidence labels, the modes and the distinct caveats found", () => {
    const s = evidenceSummary(stateAtLap20);
    expect(s.evidence).toEqual(["MEASURED", "INFERRED"]);
    expect(s.modes).toEqual(["ex_ante"]);
    expect(s.caveats.length).toBeGreaterThan(0);
    expect(new Set(s.caveats).size).toBe(s.caveats.length);
    const w = evidenceSummary(whatIfResponse);
    expect(w.evidence).toEqual(["MODELLED"]);
  });

  test("weekend cells come from weekend_coverage when present and are empty otherwise", () => {
    expect(weekendCells(stateAtLap20)).toEqual([]);
    const s = structuredClone(stateAtLap20);
    s.weekend_coverage = {
      label: "Weekend coverage [ex_ante]",
      sessions: [
        {
          session: "FP2",
          role: "long_run",
          status: "ok",
          reason: null,
          timed_laps: lab("Timed laps", 30, "laps", "INFERRED", "Counted."),
          long_runs: { MEDIUM: lab("Long runs on MEDIUM", 1, "runs", "INFERRED", "x") },
        },
        { session: "FP3", role: null, status: "excluded", reason: "wet" },
      ],
    };
    const cells = weekendCells(s);
    expect(cells.length).toBe(3);
    expect(cells.find((c) => c.status === "excluded")?.reason).toBe("wet");
    for (const c of cells.filter((c) => c.status === "ok")) expect(c.evidence).toBe("INFERRED");
  });

  test("display rounding", () => {
    expect(formatFigure(fig(7.014999999999418, "s"))).toBe("7.015 s");
    expect(formatFigure(fig(12.97, "points"))).toBe("12.97 points");
    expect(formatFigure(fig(3, "place"))).toBe("3");
    expect(formatFigure(fig("HARD", "compound"))).toBe("HARD");
    expect(formatFigure(fig(0.025, "probability"))).toBe("0.025");
    expect(formatFigure(null)).toBe("n/a");
  });
});
