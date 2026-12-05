// Neeti's review round (items 1 to 5): gap chart with the leader on top, compound colours, the pace
// chart in small multiples, the tyre of each compared lap, and auditor suggestions that exist at the cut.

import { describe, expect, test } from "vitest";
import { COMPOUND_COLOUR, COMPOUND_OUTLINE, PALETTE, buildCharts, maxLapPlotted } from "./charts";
import { comparePanel, buildSectorChart } from "./compare";
import { auditorSuggestions, decisionNoun, defaultDecisionLap, latestDecisionStop, pitCalls } from "./auditor";
import { RACE_LAPS, compareTwo, lab, stateAtLap, stateAtLap0, stateAtLap1, stateAtLap20, stateAtLap38 } from "./fixtures";
import { driverColours } from "./palette";
import type { RaceState } from "./types";

const chart = (state: RaceState, id: string, pinned: string | null = null) => buildCharts(state, pinned).find((c) => c.id === id)!;

function luminance(hex: string): number {
  const n = parseInt(hex.slice(1), 16);
  const ch = [(n >> 16) & 255, (n >> 8) & 255, n & 255].map((v) => {
    const s = v / 255;
    return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * ch[0] + 0.7152 * ch[1] + 0.0722 * ch[2];
}
const contrast = (a: string, b: string) => {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
};

describe("1. gap to the leader: the leader is on top", () => {
  test("the lap-by-lap chart has the axis flipped so the leader's 0 s is on top and trailing cars hang below", () => {
    const g = chart(stateAtLap38, "gap");
    expect(g.layout.yaxis!.autorange).toBe("reversed");
    expect(g.layout.yaxis!.title).toEqual({ text: "Gap to leader (s), leader at the top" });
    expect(g.layout.xaxis!.range).toEqual([1, RACE_LAPS]); // the whole race, the laps after the cut greyed
  });

  test("the gap chart uses only the API's gap figures, one line per car, and carries their evidence tag", () => {
    const lapByLap = chart(stateAtLap38, "gap");
    expect(lapByLap.data).toHaveLength(4);
    expect(lapByLap.evidence).toEqual(["MEASURED"]);
    const lead = lapByLap.data.find((t) => t.name === "AAA")!;
    expect((lead.y as number[]).every((v) => v === null || v < 1)).toBe(true); // the leader hangs at the top (about 0 s)
  });

  test("before the start and at lap 1 nothing is invented", () => {
    expect(chart(stateAtLap0, "gap").data.every((t) => ((t.x ?? []) as unknown[]).length === 0)).toBe(true);
    const one = chart(stateAtLap1, "gap");
    expect(one.data.map((t) => t.name)).toEqual(["AAA"]); // only the leader has a timed lap at lap 1
  });
});

describe("2. compound colours", () => {
  test("soft is red, medium yellow, hard white or light grey; intermediate green and wet blue are defined", () => {
    const hue = (hex: string) => {
      const n = parseInt(hex.slice(1), 16);
      return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
    };
    const [sr, sg, sb] = hue(COMPOUND_COLOUR.SOFT);
    expect(sr).toBeGreaterThan(180);
    expect(sg).toBeLessThan(90);
    expect(sb).toBeLessThan(90);
    const [mr, mg, mb] = hue(COMPOUND_COLOUR.MEDIUM);
    expect(mr).toBeGreaterThan(220);
    expect(mg).toBeGreaterThan(170);
    expect(mb).toBeLessThan(100);
    const [hr, hg, hb] = hue(COMPOUND_COLOUR.HARD);
    expect(Math.min(hr, hg, hb)).toBeGreaterThan(220); // white or light grey
    const [ir, ig, ib] = hue(COMPOUND_COLOUR.INTERMEDIATE);
    expect(ig).toBeGreaterThan(ir);
    expect(ig).toBeGreaterThan(ib);
    const [wr, wg, wb] = hue(COMPOUND_COLOUR.WET);
    expect(wb).toBeGreaterThan(wr);
    expect(wb).toBeGreaterThan(wg);
  });

  test("every fill has an outline it contrasts with, so white shows on a light or a dark page", () => {
    for (const fill of Object.values(COMPOUND_COLOUR)) expect(contrast(fill, COMPOUND_OUTLINE)).toBeGreaterThan(3);
    expect(luminance(COMPOUND_OUTLINE)).toBeLessThan(0.05);
  });

  test("the stint bars use them, over a dark outline layer drawn first", () => {
    const stints = chart(stateAtLap38, "stints");
    const byName = (n: string) => stints.data.find((t) => t.name === n)!;
    expect((byName("MEDIUM").line as { color: string }).color).toBe(COMPOUND_COLOUR.MEDIUM);
    expect((byName("HARD").line as { color: string }).color).toBe(COMPOUND_COLOUR.HARD);
    const first = stints.data[0];
    expect(first.showlegend).toBe(false);
    expect((first.line as { color: string }).color).toBe(COMPOUND_OUTLINE);
    expect((first.line as { width: number }).width).toBeGreaterThan((byName("HARD").line as { width: number }).width);
    expect(maxLapPlotted(stints)).toBe(38);
  });

  test("an unknown compound gets a neutral grey, not a team or brand colour", () => {
    const s = structuredClone(stateAtLap20);
    s.stints[0].stints[0].compound = lab("Compound", "UNKNOWN", "compound");
    const t = chart(s, "stints").data.find((d) => d.name === "UNKNOWN")!;
    expect((t.line as { color: string }).color).toBe(PALETTE.mid);
  });
});

describe("3. pace against tyre age, in small multiples", () => {
  test("one panel per compound present, each with its own x axis titled in plain words, sharing the y axis", () => {
    const pace = chart(stateAtLap38, "pace");
    const lay = pace.layout as Record<string, { title?: { text: string }; matches?: string; domain?: number[] }>;
    expect(lay.xaxis.title!.text).toBe("Tyre age (laps)");
    expect(lay.xaxis2.title!.text).toBe("Tyre age (laps)");
    expect(lay.yaxis.title!.text).toBe("Lap time (s)");
    expect(lay.yaxis2.matches).toBe("y");
    expect(lay.xaxis3).toBeUndefined(); // the fixture has two compounds
    // the two panels do not overlap
    expect(lay.xaxis.domain![1]).toBeLessThan(lay.xaxis2.domain![0]);
    const titles = (pace.layout.annotations ?? []).map((a) => a.text);
    expect(titles).toEqual(["Medium", "Hard"]);
  });

  test("points are filled with their compound's colour; the lines between them are neutral", () => {
    const pace = chart(stateAtLap38, "pace");
    const hard = pace.data.find((t) => t.xaxis === "x2" && t.name === "HARD")!;
    expect((hard.marker as { color: string }).color).toBe(COMPOUND_COLOUR.HARD);
    expect((hard.line as { color: string }).color).toBe(PALETTE.grey);
    const medium = pace.data.find((t) => t.xaxis === "x" && t.name === "MEDIUM")!;
    expect((medium.marker as { color: string }).color).toBe(COMPOUND_COLOUR.MEDIUM);
  });

  test("one line per stint: a gap in the arrays separates stints and cars", () => {
    const pace = chart(stateAtLap20, "pace");
    const medium = pace.data.find((t) => t.name === "MEDIUM")!;
    const xs = medium.x as (number | null)[];
    expect(xs.filter((x) => x === null)).toHaveLength(4); // four cars, one medium stint each
    expect(medium.connectgaps).toBe(false);
  });

  test("the selected driver is highlighted on top, in their colour, and labelled at the end of each stint", () => {
    const colours = driverColours(["AAA", "BBB", "CCC", "DDD"]);
    const pace = chart(stateAtLap38, "pace", "BBB");
    const pins = pace.data.filter((t) => t.name === "BBB");
    expect(pins).toHaveLength(2); // one per compound panel
    for (const p of pins) {
      expect((p.line as { color: string; width: number }).color).toBe(colours.BBB);
      expect((p.line as { width: number }).width).toBeGreaterThanOrEqual(3);
      expect((p.text as string[]).filter((s) => s !== "")).toEqual(["BBB"]);
    }
    // the others do not contain the pinned car, and the pinned traces are drawn last
    const others = pace.data.filter((t) => t.name !== "BBB");
    for (const o of others) expect((o.text as (string | null)[]).includes("BBB")).toBe(false);
    expect(pace.data.slice(-2).map((t) => t.name)).toEqual(["BBB", "BBB"]);
  });

  test("it is 2D: no 3D trace, and no lap after the cut at any cut", () => {
    for (const cut of [2, 20, 21, 38]) {
      const pace = chart(stateAtLap(cut), "pace");
      expect(pace.data.every((t) => t.type === "scatter")).toBe(true);
      expect(maxLapPlotted(pace)).toBeLessThanOrEqual(cut);
    }
    expect(maxLapPlotted(chart(stateAtLap38, "pace"))).toBe(38);
  });

  test("it says what the API says about the laps (clean laps) and never that they are fuel-corrected", () => {
    const pace = chart(stateAtLap38, "pace");
    expect(pace.caveats.join(" ")).toMatch(/clean laps/i);
    expect(JSON.stringify(pace)).not.toMatch(/fuel/i);
  });

  test("with no laps yet it draws one empty panel", () => {
    const pace = chart(stateAtLap1, "pace");
    expect(maxLapPlotted(pace)).toBe(0);
    expect(pace.layout.xaxis!.title).toEqual({ text: "Tyre age (laps)" });
  });
});

describe("4. compare laps shows the tyre of each lap next to the driver", () => {
  test("each column header carries compound and tyre age, from the API's figures", () => {
    const panel = comparePanel(compareTwo);
    expect(panel.columns.map((c) => c.label)).toEqual(["AAA lap 19", "BBB lap 20"]);
    const [a, b] = panel.columns;
    expect(a.tyre!.text).toBe("MEDIUM, 19 laps old");
    expect(b.tyre!.text).toBe("MEDIUM, 20 laps old");
    expect(a.tyre!.compound).toBe("MEDIUM");
    expect(a.tyre!.cells.map((c) => c.evidence)).toEqual(["MEASURED", "INFERRED"]); // the age is inferred
    expect(a.tyre!.compoundCell!.evidence).toBe("MEASURED");
    expect(a.tyre!.ageCell!.evidence).toBe("INFERRED");
  });

  test("a missing compound or age is said to be missing, not guessed", () => {
    const r = structuredClone(compareTwo);
    r.selections[0].compound = null;
    r.selections[1].tyre_age = null;
    const [a, b] = comparePanel(r).columns;
    expect(a.tyre!.text).toBe("tyre not given, 19 laps old");
    expect(a.tyre!.compound).toBeNull();
    expect(b.tyre!.text).toBe("MEDIUM, age not given");
  });

  test("the sector chart's legend names the tyre too", () => {
    const names = buildSectorChart(compareTwo).data.map((t) => t.name);
    expect(names).toEqual(["AAA lap 19 (MEDIUM, 19 laps old)", "BBB lap 20 (MEDIUM, 20 laps old)"]);
  });
});

describe("5. auditor suggestions exist at the cut for the selected driver", () => {
  const texts = (s: ReturnType<typeof auditorSuggestions>) => s.questions.map((q) => q.text);

  test("pit calls come from the stints: the in-lap is the lap before the next stint's first lap", () => {
    expect(pitCalls(stateAtLap20, "AAA")).toEqual([]); // not stopped yet at the cut after lap 20
    expect(pitCalls(stateAtLap38, "AAA")).toEqual([{ lap: 20, compound: "HARD" }]);
    expect(pitCalls(stateAtLap38, "ZZZ")).toEqual([]); // not a driver of this race
    expect(pitCalls(stateAtLap38, null)).toEqual([]);
  });

  test("a driver who has not pitted gets no question about a pit call, and says so", () => {
    const s = auditorSuggestions(stateAtLap20, "AAA");
    expect(s.note).toMatch(/AAA has not stopped yet/);
    for (const t of texts(s)) expect(t).not.toMatch(/pit call/);
    // what-if questions use laps after the cut and within the race only
    const laps = s.questions.filter((q) => q.kind === "whatif").map((q) => Number(/lap (\d+)/.exec(q.text)![1]));
    expect(laps.length).toBeGreaterThan(0);
    for (const l of laps) {
      expect(l).toBeGreaterThan(20);
      expect(l).toBeLessThanOrEqual(RACE_LAPS);
    }
  });

  test("a driver who has pitted is asked about that stop, never one that is not there", () => {
    const s = auditorSuggestions(stateAtLap38, "BBB");
    expect(s.note).toBeNull();
    const audit = s.questions.filter((q) => q.kind === "audit");
    expect(audit.map((q) => q.text)).toEqual(["Was BBB's pit call at lap 20 a good one?"]);
    expect(audit[0].decisionLap).toBe(20);
    for (const q of audit) expect(q.decisionLap!).toBeLessThan(38);
  });

  test("the same race at the same lap gives different suggestions to a driver with a different stop", () => {
    const s = structuredClone(stateAtLap38);
    // CCC stopped on lap 30 instead: its second stint begins on lap 31
    const ccc = s.stints.find((d) => d.driver === "CCC")!;
    ccc.stints[0].last_lap_at_cut = lab("Last lap of stint so far", 30, "lap");
    ccc.stints[1].first_lap = lab("First lap of stint", 31, "lap");
    expect(texts(auditorSuggestions(s, "CCC")).join("|")).toContain("lap 30 a good");
    expect(texts(auditorSuggestions(s, "AAA")).join("|")).toContain("lap 20 a good");
  });

  test("a lap-1 stop cannot be judged: no audit question, and the note says why", () => {
    const s = structuredClone(stateAtLap38);
    const ccc = s.stints.find((d) => d.driver === "CCC")!;
    ccc.stints[1].first_lap = lab("First lap of stint", 2, "lap");
    expect(pitCalls(s, "CCC")).toEqual([{ lap: 1, compound: expect.anything() }]);
    const r = auditorSuggestions(s, "CCC");
    expect(r.questions.some((q) => q.kind === "audit")).toBe(false);
    expect(r.note).toBe("CCC's lap-1 stop can't be judged: nothing about the race was known before it.");
  });

  test("stops on laps 1 and 20: only the lap-20 stop is offered", () => {
    const s = structuredClone(stateAtLap38);
    const ccc = s.stints.find((d) => d.driver === "CCC")!;
    ccc.stints[1].first_lap = lab("First lap of stint", 2, "lap");
    const third = structuredClone(ccc.stints[1]);
    third.first_lap = lab("First lap of stint", 21, "lap");
    ccc.stints.push(third);
    const r = auditorSuggestions(s, "CCC");
    expect(r.questions.filter((q) => q.kind === "audit").map((q) => q.decisionLap)).toEqual([20]);
    expect(r.note).toBeNull();
  });

  test("with no driver selected it asks for one and offers no driver-specific question", () => {
    const s = auditorSuggestions(stateAtLap38, null);
    expect(s.note).toMatch(/Pin a car/);
    expect(s.questions.every((q) => q.kind === "general")).toBe(true);
    expect(texts(s)).toEqual(["Who is leading?"]);
  });

  test("the general question names the pinned car's gap to the leader, and never asks why the gap changed", () => {
    expect(texts(auditorSuggestions(stateAtLap38, "AAA"))).toContain("How far is AAA behind the leader?");
    expect(texts(auditorSuggestions(stateAtLap0, "AAA"))).toContain("How far is AAA behind the leader?");
    for (const s of [auditorSuggestions(stateAtLap38, "AAA"), auditorSuggestions(stateAtLap38, null)]) {
      for (const t of texts(s)) expect(t).not.toMatch(/Why did the gap/);
    }
  });

  test("the decision-lap hint for Ask is the pinned car's latest judgeable stop, else null", () => {
    expect(latestDecisionStop(stateAtLap38, "AAA")).toBe(20);
    expect(latestDecisionStop(stateAtLap20, "AAA")).toBeNull(); // not stopped yet at the cut
    expect(latestDecisionStop(stateAtLap38, null)).toBeNull(); // no driver pinned
    expect(latestDecisionStop(stateAtLap38, "ZZZ")).toBeNull(); // not a driver of this race
  });

  test("no what-if question is offered at the last laps where no lap is left to change", () => {
    const last = stateAtLap(RACE_LAPS);
    const s = auditorSuggestions(last, "AAA");
    expect(s.questions.some((q) => q.kind === "whatif")).toBe(false);
    const nearEnd = auditorSuggestions(stateAtLap(RACE_LAPS - 1), "AAA");
    for (const q of nearEnd.questions.filter((x) => x.kind === "whatif")) {
      expect(Number(/lap (\d+)/.exec(q.text)![1])).toBeLessThanOrEqual(RACE_LAPS);
    }
  });

  test("before the start there is nothing to ask about a driver", () => {
    const s = auditorSuggestions(stateAtLap0, "AAA");
    expect(s.questions.every((q) => q.kind === "general")).toBe(true);
  });

  test("the decision lap offered is the latest stop, else two laps back as before", () => {
    expect(defaultDecisionLap(stateAtLap38, "AAA")).toBe(20);
    expect(defaultDecisionLap(stateAtLap20, "AAA")).toBe(18);
    expect(defaultDecisionLap(stateAtLap38, null)).toBe(36);
    expect(defaultDecisionLap(stateAtLap1, "AAA")).toBe(1);
  });

  test("the Judge button names what it judges: a stop only where there was one", () => {
    expect(decisionNoun(stateAtLap38, "AAA", 20)).toBe("pit call");
    expect(decisionNoun(stateAtLap38, "AAA", 18)).toBe("staying out");
    expect(decisionNoun(stateAtLap20, "AAA", 18)).toBe("staying out");
  });
});
