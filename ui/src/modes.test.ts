// Tests for the three modes added after Replay: Compare Laps, What-If and Full Race. Pure functions
// only (no browser, no network). Fixtures carry the real response shapes with synthetic numbers.
import { describe, expect, test } from "vitest";
import { auditPanel, tableCells, whatIfPanel, maxLapPlotted, VERDICT_WORDING } from "./charts";
import {
  buildCompareCharts,
  comparePanel,
  compareCutLap,
  compareLapOptions,
  compareRequest,
  compareSelectionProblems,
} from "./compare";
import { auditRequest, auditSide, ruleCitations } from "./fullrace";
import { buildWhatIfCharts, whatIfBounds, whatIfRequest, DEFAULT_RUNS } from "./whatif";
import {
  RACE_LAPS,
  auditAtFlag,
  auditPending,
  auditResponse,
  auditUnavailable,
  compareResponse,
  compareTwo,
  compareWithFallback,
  fig,
  stateAtLap,
  stateAtLap0,
  stateAtLap1,
  stateAtLap20,
  whatIfResponse,
  whatIfUnavailable,
} from "./fixtures";
import type { RaceState } from "./types";

/** Every object in a payload that looks like a figure (a value and a unit). */
function figuresIn(o: unknown, out: Record<string, unknown>[] = []): Record<string, unknown>[] {
  if (Array.isArray(o)) o.forEach((x) => figuresIn(x, out));
  else if (o && typeof o === "object") {
    const r = o as Record<string, unknown>;
    if ("value" in r && "unit" in r && !("values" in r)) out.push(r);
    else Object.values(r).forEach((x) => figuresIn(x, out));
  }
  return out;
}

describe("every number shown carries its evidence label (real response shapes)", () => {
  test("what-if: every figure of the response is a cell with an evidence label and a mode", () => {
    const { projected_lap_trace: _trace, ...rest } = whatIfResponse;
    const all = figuresIn(rest);
    const cells = tableCells(whatIfPanel(whatIfResponse));
    expect(all.length).toBeGreaterThan(8);
    expect(cells).toHaveLength(all.length); // none dropped
    for (const c of cells) {
      expect(c.evidence).toBe("MODELLED");
      expect(c.mode).toBeDefined();
      expect(c.caveat).toBeTruthy(); // the response's own caveat travels with the figure
    }
  });

  test("what-if: the projected trace points are all labelled too, and all of them are plotted", () => {
    const trace = whatIfResponse.projected_lap_trace!;
    for (const f of figuresIn(trace)) {
      expect(f.evidence).toBe("MODELLED");
      expect(f.mode).toBeDefined();
    }
    const charts = buildWhatIfCharts(whatIfResponse);
    const plotted = charts.flatMap((c) => c.data).reduce((n, t) => n + ((t.y as unknown[]) ?? []).length, 0);
    expect(plotted).toBe(figuresIn(trace).length); // no point beyond the data returned, none invented
    for (const c of charts) expect(c.evidence).toEqual(["MODELLED"]);
  });

  test("what-if: an unlabelled figure in the real response shows up undefined, not hidden", () => {
    const bad = structuredClone(whatIfResponse);
    delete (bad.delta_pts as unknown as Record<string, unknown>).evidence;
    expect(tableCells(whatIfPanel(bad)).some((c) => c.evidence === undefined)).toBe(true);
  });

  test("compare: every figure of the response is a cell with an evidence label and a mode", () => {
    const all = figuresIn(compareTwo.selections.map((s) => [s.compound, s.tyre_age, s.sectors, s.speed_traps, s.zones, s.coasting_pct]));
    const cells = tableCells(comparePanel(compareTwo));
    expect(all.length).toBeGreaterThan(30);
    expect(cells).toHaveLength(all.length);
    for (const c of cells) {
      expect(c.evidence).toBeDefined();
      expect(c.mode).toBe("ex_ante");
    }
    const sector = cells.find((c) => c.label.includes("Sector 1"))!;
    expect(sector.evidence).toBe("MEASURED");
    expect(cells.find((c) => c.label.includes("Time in T1"))!.evidence).toBe("INFERRED");
  });

  test("compare: a missing zone value is a gap (n/a) with no number, never a made-up one", () => {
    const r = structuredClone(compareTwo);
    r.selections[0].zones![1].time_s = null;
    const panel = comparePanel(r);
    const row = panel.rows.find((x) => x.label.startsWith("T2 time"))!;
    expect(row.cells[0]).toBeNull();
    expect(row.cells[1]).not.toBeNull();
  });
});

describe("compare laps: the lap picker", () => {
  test("no lap beyond the cut is ever offered, at any cut, and the cut lap itself is", () => {
    for (const cut of [1, 2, 5, 20, 38, RACE_LAPS - 1, RACE_LAPS]) {
      const opts = compareLapOptions(stateAtLap(cut));
      expect(opts.drivers.length).toBeGreaterThan(0);
      const all = opts.drivers.flatMap((d) => d.laps);
      expect(Math.max(...all)).toBeLessThanOrEqual(cut);
      expect(Math.max(...all)).toBe(cut); // not vacuous: the cut lap is offered
      for (const d of opts.drivers) expect(d.laps.includes(cut + 1)).toBe(false);
    }
  });

  test("a payload that says a car has completed more laps than the cut is still capped at the cut", () => {
    const s: RaceState = structuredClone(stateAtLap20);
    for (const r of s.timing_tower.rows) r.lap = { label: "Laps completed [ex_ante]", figure: fig(24, "lap") };
    const opts = compareLapOptions(s);
    for (const d of opts.drivers) expect(Math.max(...d.laps)).toBe(20);
  });

  test("a car with fewer laps completed than the cut is offered only those", () => {
    const s: RaceState = structuredClone(stateAtLap20);
    s.timing_tower.rows[3].lap = { label: "Laps completed [ex_ante]", figure: fig(19, "lap") };
    const ddd = compareLapOptions(s).drivers.find((d) => d.driver === "DDD")!;
    expect(Math.max(...ddd.laps)).toBe(19);
  });

  test("at the last lap of the race only the leader's last lap is offered", () => {
    const opts = compareLapOptions(stateAtLap(RACE_LAPS));
    const withLast = opts.drivers.filter((d) => d.laps.includes(RACE_LAPS)).map((d) => d.driver);
    expect(withLast).toEqual(["AAA"]);
    expect(opts.lastLapNote).toMatch(/only the leader/i);
    expect(compareLapOptions(stateAtLap(RACE_LAPS - 1)).lastLapNote).toBeNull();
  });

  test("when the cut leaves fewer than two comparable laps, it says why", () => {
    const at0 = compareLapOptions(stateAtLap0);
    expect(at0.comparable).toBe(0);
    expect(at0.reason).toMatch(/not started/i);
    const at1 = compareLapOptions(stateAtLap1); // only the leader has a timed lap
    expect(at1.comparable).toBe(1);
    expect(at1.reason).toMatch(/fewer than two|at least two/i);
    const at2 = compareLapOptions(stateAtLap(2));
    expect(at2.comparable).toBeGreaterThanOrEqual(2);
    expect(at2.reason).toBeNull();
  });

  test("compare cut is the largest selected lap plus one, capped at the race length (D68)", () => {
    expect(compareCutLap([19, 20], RACE_LAPS)).toBe(21);
    expect(compareCutLap([RACE_LAPS, 3], RACE_LAPS)).toBe(RACE_LAPS);
    expect(compareTwo.cut_lap).toBe(21);
  });

  test("selections: 2 to 4, no duplicates, only offered laps; a lap past the cut is refused before any call", () => {
    const opts = compareLapOptions(stateAtLap20);
    const ok = [{ driver: "AAA", lap: 19 }, { driver: "BBB", lap: 20 }];
    expect(compareSelectionProblems(opts, ok)).toEqual([]);
    expect(compareSelectionProblems(opts, [ok[0]]).join(" ")).toMatch(/2 to 4/);
    expect(compareSelectionProblems(opts, [...ok, { driver: "CCC", lap: 20 }, { driver: "DDD", lap: 20 }, { driver: "AAA", lap: 18 }]).join(" ")).toMatch(/2 to 4/);
    expect(compareSelectionProblems(opts, [ok[0], ok[0]]).join(" ")).toMatch(/twice|duplicate/i);
    const beyond = compareSelectionProblems(opts, [ok[0], { driver: "BBB", lap: 21 }]);
    expect(beyond.join(" ")).toMatch(/after the cut|beyond the cut/i);
    expect(compareRequest("2024_monza", opts, [ok[0], { driver: "BBB", lap: 21 }]).body).toBeNull();
    expect(compareRequest("2024_monza", opts, ok).body).toEqual({ race_id: "2024_monza", selections: ok });
  });
});

describe("compare laps: table and traces", () => {
  test("the table has a column per selection and the sector, speed trap, tyre and zone rows", () => {
    const panel = comparePanel(compareTwo);
    expect(panel.columns.map((c) => c.label)).toEqual(["AAA lap 19", "BBB lap 20"]);
    const labels = panel.rows.map((r) => r.label);
    for (const want of ["Sector 1", "Sector 2", "Sector 3", "Lap time", "Speed trap", "Compound", "T1 time"]) {
      expect(labels.some((l) => l.includes(want))).toBe(true);
    }
    expect(panel.cutLap).toBe(21);
    expect(panel.backend).toBe("baseline_v1");
  });

  test("traces plot exactly the returned samples, with the API's distance on x", () => {
    const charts = buildCompareCharts(compareTwo);
    const speed = charts.find((c) => c.id === "speed")!;
    expect(speed.data).toHaveLength(2);
    expect(speed.data[0].x).toEqual(compareTwo.selections[0].trace!.distance_m.values);
    expect(speed.data[0].y).toEqual(compareTwo.selections[0].trace!.speed_kmh.values);
    const elapsed = charts.find((c) => c.id === "elapsed")!;
    expect(elapsed.data[1].y).toEqual(compareTwo.selections[1].trace!.t_lap_s.values);
    const zones = charts.find((c) => c.id === "zones")!;
    expect(zones.data).toHaveLength(2);
    expect((zones.data[0].x as string[]).length).toBe(3);
  });

  test("the UI computes no delta: every plotted value is one of the API's own values", () => {
    for (const c of buildCompareCharts(compareTwo)) {
      const source = new Set(
        compareTwo.selections.flatMap((s) => [
          ...Object.values(s.trace!).flatMap((t) => t.values as unknown[]),
          ...s.zones!.map((z) => z.time_s!.figure.value),
        ]),
      );
      for (const t of c.data) for (const v of [...((t.y as unknown[]) ?? [])]) expect(source.has(v)).toBe(true);
    }
  });

  test("a selection without a usable trace is listed with its reason and not drawn", () => {
    const charts = buildCompareCharts(compareWithFallback);
    expect(charts.find((c) => c.id === "speed")!.data).toHaveLength(2);
    const panel = comparePanel(compareWithFallback);
    expect(panel.fallbacks).toEqual([{ label: "CCC lap 20", reason: expect.stringMatching(/sectors only/) }]);
    const none = buildCompareCharts(compareResponse([["AAA", 5], ["BBB", 5]], RACE_LAPS, ["AAA:5", "BBB:5"]));
    expect(none.every((c) => c.data.length === 0)).toBe(true);
  });

  test("chart tags carry the series' evidence (distance is INFERRED) and modes", () => {
    const speed = buildCompareCharts(compareTwo).find((c) => c.id === "speed")!;
    expect(speed.evidence).toEqual(expect.arrayContaining(["MEASURED", "INFERRED"]));
    expect(speed.modes).toEqual(["ex_ante"]);
    expect(speed.caveats.length).toBeGreaterThan(0);
  });
});

describe("what-if workbench: request and bounds", () => {
  const form = { altPitLap: 28, compound: "HARD", stops: null, nRuns: DEFAULT_RUNS };

  test("defaults to 500 runs", () => {
    expect(DEFAULT_RUNS).toBe(500);
  });

  test("the cut is the dashboard cut, 1 to race_laps - 1; outside it says why", () => {
    expect(whatIfBounds(20, RACE_LAPS)).toMatchObject({ ok: true, minPit: 21, maxPit: RACE_LAPS, reason: null });
    expect(whatIfBounds(1, RACE_LAPS).ok).toBe(true);
    expect(whatIfBounds(RACE_LAPS - 1, RACE_LAPS).ok).toBe(true);
    expect(whatIfBounds(0, RACE_LAPS)).toMatchObject({ ok: false });
    expect(whatIfBounds(0, RACE_LAPS).reason).toMatch(/not started/i);
    expect(whatIfBounds(RACE_LAPS, RACE_LAPS)).toMatchObject({ ok: false });
    expect(whatIfBounds(RACE_LAPS, RACE_LAPS).reason).toMatch(/no lap is left.*1 to lap 52/i);
  });

  test("a valid form becomes the API body with the pinned driver and the cut", () => {
    const r = whatIfRequest("2024_monza", "NOR", 20, RACE_LAPS, form);
    expect(r.problems).toEqual([]);
    expect(r.body).toEqual({ race_id: "2024_monza", driver: "NOR", cut_lap: 20, alt_pit_lap: 28, alt_compound: "HARD", n_runs: 500 });
  });

  test("optional fields are left out so the model chooses", () => {
    const r = whatIfRequest("2024_monza", "NOR", 20, RACE_LAPS, { altPitLap: null, compound: null, stops: null, nRuns: 100 });
    expect(r.body).toEqual({ race_id: "2024_monza", driver: "NOR", cut_lap: 20, n_runs: 100 });
  });

  test("problems: no driver pinned, cut out of range, runs out of 1 to 2000, pit lap not after the cut, stops with a pit lap", () => {
    expect(whatIfRequest("r", null, 20, RACE_LAPS, form).body).toBeNull();
    expect(whatIfRequest("r", null, 20, RACE_LAPS, form).problems.join(" ")).toMatch(/pin a driver/i);
    expect(whatIfRequest("r", "NOR", RACE_LAPS, RACE_LAPS, form).body).toBeNull();
    for (const n of [0, 2001, 1.5, -3]) {
      const r = whatIfRequest("r", "NOR", 20, RACE_LAPS, { ...form, nRuns: n });
      expect(r.body).toBeNull();
      expect(r.problems.join(" ")).toMatch(/1 to 2000/);
    }
    expect(whatIfRequest("r", "NOR", 20, RACE_LAPS, { ...form, nRuns: 2000 }).body).not.toBeNull();
    expect(whatIfRequest("r", "NOR", 20, RACE_LAPS, { ...form, nRuns: 1 }).body).not.toBeNull();
    expect(whatIfRequest("r", "NOR", 20, RACE_LAPS, { ...form, altPitLap: 20 }).problems.join(" ")).toMatch(/21 to 53/);
    expect(whatIfRequest("r", "NOR", 20, RACE_LAPS, { ...form, altPitLap: 54 }).body).toBeNull();
    expect(whatIfRequest("r", "NOR", 20, RACE_LAPS, { ...form, stops: 0 }).body).toBeNull();
    expect(whatIfRequest("r", "NOR", 20, RACE_LAPS, { ...form, compound: "WET" }).body).toBeNull();
  });
});

describe("what-if workbench: the result panel", () => {
  test("keeps the flag, the priors and the backend, and words nothing as fact", () => {
    const p = whatIfPanel(whatIfResponse);
    expect(p.distinguishable).toBe(true);
    expect(p.badge).toMatch(/model's judgement/i);
    expect(p.priorsDominant).toEqual(["k_SOFT"]);
    expect(p.priorSources).toEqual([
      { name: "k_SOFT", source: "default" },
      { name: "pit_loss", source: "circuit_history" },
    ]);
    expect(p.inventoryUnverified).toBe(true);
    expect(p.backend).toBe("baseline_v1");
    expect(whatIfPanel({ ...whatIfResponse, distinguishable: false }).badge).toMatch(/not distinguishable/i);
  });

  test("an unavailable result (HTTP 200) has no cells and carries its reason", () => {
    const p = whatIfPanel(whatIfUnavailable);
    expect(p.status).toBe("unavailable");
    expect(p.reason).toMatch(/no legal alternative/);
    expect(tableCells(p)).toHaveLength(0);
    expect(p.badge).toBeNull();
    expect(buildWhatIfCharts(whatIfUnavailable)).toEqual([]);
    expect(p.caveats.length).toBeGreaterThan(0); // the caveats still travel
  });
});

describe("full race: ex_ante and ex_post side by side", () => {
  test("requests: the ex_ante read is at the dashboard cut, hindsight at a later view lap", () => {
    const ante = auditRequest("2024_monza", "NOR", 20, 22, RACE_LAPS);
    expect(ante.body).toEqual({ race_id: "2024_monza", driver: "NOR", decision_lap: 20, view_lap: 22 });
    const post = auditRequest("2024_monza", "NOR", 20, RACE_LAPS, RACE_LAPS);
    expect(post.body).toEqual({ race_id: "2024_monza", driver: "NOR", decision_lap: 20, view_lap: RACE_LAPS });
  });

  test("problems: no driver, decision lap outside the race, view lap before the decision lap or after the flag", () => {
    expect(auditRequest("r", null, 20, 22, RACE_LAPS).problems.join(" ")).toMatch(/pin a driver/i);
    expect(auditRequest("r", "NOR", 0, 22, RACE_LAPS).body).toBeNull();
    expect(auditRequest("r", "NOR", RACE_LAPS + 1, RACE_LAPS, RACE_LAPS).body).toBeNull();
    expect(auditRequest("r", "NOR", 20, 19, RACE_LAPS).body).toBeNull();
    expect(auditRequest("r", "NOR", 20, RACE_LAPS + 1, RACE_LAPS).body).toBeNull();
    // decision + 1 is sent: the API answers unavailable with its own reason, which is shown
    expect(auditRequest("r", "NOR", 20, 21, RACE_LAPS).body).not.toBeNull();
  });

  test("the ex_ante side shows only ex_ante figures; the verdict stays pending before the flag", () => {
    const side = auditSide(auditPending, "ex_ante");
    expect(side.mode).toBe("ex_ante");
    expect(side.status).toBe("ok");
    expect(side.verdict).toBe(VERDICT_WORDING.pending_hindsight);
    expect(side.rows.length).toBeGreaterThan(0);
    for (const r of side.rows) expect(r.figure!.mode).toBe("ex_ante");
    expect(side.actions.length).toBe(2);
  });

  test("the ex_post side shows only ex_post figures and the verdict, in the model's wording", () => {
    const side = auditSide(auditAtFlag, "ex_post");
    expect(side.mode).toBe("ex_post");
    expect(side.verdict).toBe("Mistake");
    expect(side.rows.length).toBe(2);
    for (const r of side.rows) expect(r.figure!.mode).toBe("ex_post");
    for (const c of tableCells(auditPanel(auditAtFlag))) expect(c.evidence).toBe("MODELLED");
  });

  test("read at the flag, the ex_ante side does not carry the hindsight verdict", () => {
    const side = auditSide(auditAtFlag, "ex_ante");
    expect(side.verdict).toBeNull();
    expect(side.verdictNote).toMatch(/hindsight side/i);
    for (const r of side.rows) expect(r.figure!.mode).toBe("ex_ante");
  });

  test("an unavailable audit shows its reason and no numbers on either side", () => {
    for (const mode of ["ex_ante", "ex_post"] as const) {
      const side = auditSide(auditUnavailable, mode);
      expect(side.status).toBe("unavailable");
      expect(side.reason).toMatch(/decision lap \+ 2/);
      expect(side.rows).toHaveLength(0);
      expect(side.verdict).toBeNull();
    }
  });

  test("a result before the flag, asked for hindsight, says hindsight is pending", () => {
    const side = auditSide(auditPending, "ex_post");
    expect(side.rows).toHaveLength(0);
    expect(side.verdict).toBe("Pending hindsight");
    expect(side.verdictNote).toMatch(/flag/i);
  });

  test("rule citations: none are invented; those a response carries are listed", () => {
    expect(ruleCitations(auditAtFlag)).toEqual([]);
    expect(ruleCitations(whatIfResponse)).toEqual([]);
    const withCites = { ...auditAtFlag, citations: [{ source: "FIA Sporting Regulations 2024", clause: "Article 30.5", text: "Fixture clause text." }, "FIA Technical Regulations 2024, Article 5.1"] };
    const c = ruleCitations(withCites);
    expect(c).toHaveLength(2);
    expect(c[0]).toMatch(/Article 30\.5/);
    expect(c[1]).toMatch(/Technical/);
    expect(ruleCitations({ ...auditAtFlag, citations: [] })).toEqual([]);
  });

  test("auditResponse stays labelled (no regression in the existing panel)", () => {
    for (const c of tableCells(auditPanel(auditResponse))) expect(c.evidence).toBeDefined();
  });
});

describe("what-if charts", () => {
  test("they plot only the projected laps the API returned, all after the cut", () => {
    const charts = buildWhatIfCharts(whatIfResponse);
    expect(charts.map((c) => c.id)).toEqual(["whatif-gap", "whatif-position"]);
    for (const c of charts) {
      expect(maxLapPlotted(c)).toBe(24);
      for (const t of c.data) for (const x of t.x as number[]) expect(x).toBeGreaterThan(whatIfResponse.cut_lap);
    }
  });
});
