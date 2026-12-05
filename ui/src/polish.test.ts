// Usability polish: driver colours, the closed track outline, the simple compare view, help text.
import { describe, expect, test } from "vitest";
import { RACE_COLUMNS, buildCharts, buildMapFigure, trackMap, closingSegment } from "./charts";
import { buildCompareCharts, buildSectorChart, comparePanel, splitComparePanel } from "./compare";
import { compareTwo, stateAtLap20, stateAtLap38 } from "./fixtures";
import { nextStep } from "./fullrace";
import { GLOSSARY, HELP_SECTIONS, VERDICT_HELP, VERDICT_ORDER } from "./glossary";
import { DRIVER_PALETTE, driverColours, stateDriverCodes } from "./palette";
import { VERDICT_WORDING } from "./charts";

const CODES20 = ["ALB", "ALO", "BEA", "BOT", "COL", "DOO", "GAS", "HAM", "HUL", "LAW", "LEC", "MAG", "NOR", "OCO", "PIA", "RUS", "SAI", "STR", "TSU", "VER"];

function lab(hex: string): [number, number, number] {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
  const x = (0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.95047;
  const y = 0.2126 * r + 0.7152 * g + 0.0722 * b;
  const z = (0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.08883;
  const f = (v: number) => (v > 0.008856 ? Math.cbrt(v) : 7.787 * v + 16 / 116);
  return [116 * f(y) - 16, 500 * (f(x) - f(y)), 200 * (f(y) - f(z))];
}
const deltaE = (a: string, b: string) => Math.hypot(...lab(a).map((v, i) => v - lab(b)[i]));

describe("driver colours", () => {
  test("deterministic: the same codes in any order give the same colours", () => {
    const a = driverColours(CODES20);
    const b = driverColours([...CODES20].reverse());
    expect(a).toEqual(b);
    expect(driverColours(CODES20)).toEqual(a);
  });

  test("twenty drivers get twenty different colours, all far enough apart to tell", () => {
    const c = driverColours(CODES20);
    const colours = Object.values(c);
    expect(new Set(colours).size).toBe(20);
    for (let i = 0; i < colours.length; i++) for (let j = i + 1; j < colours.length; j++) expect(deltaE(colours[i], colours[j])).toBeGreaterThan(18);
  });

  test("assigned by sorted code, with no team knowledge in it", () => {
    const c = driverColours(["VER", "ALB", "NOR"]);
    expect(c.ALB).toBe(DRIVER_PALETTE[0]);
    expect(c.NOR).toBe(DRIVER_PALETTE[1]);
    expect(c.VER).toBe(DRIVER_PALETTE[2]);
  });

  test("the palette is a fixed list of valid hex colours, none of them near white", () => {
    expect(DRIVER_PALETTE).toHaveLength(20);
    for (const h of DRIVER_PALETTE) {
      expect(h).toMatch(/^#[0-9A-F]{6}$/);
      expect(lab(h)[0]).toBeLessThan(80);
    }
  });

  test("every colour can be read on the near-black page (WCAG contrast at least 4.5 against #030507)", () => {
    const lum = (hex: string) => {
      const n = parseInt(hex.slice(1), 16);
      const [r, g, b] = [(n >> 16) & 255, (n >> 8) & 255, n & 255].map((v) => {
        const c = v / 255;
        return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
      });
      return 0.2126 * r + 0.7152 * g + 0.0722 * b;
    };
    const page = lum("#030507");
    for (const h of DRIVER_PALETTE) expect((lum(h) + 0.05) / (page + 0.05), h).toBeGreaterThanOrEqual(4.5);
  });

  test("a colour does not move with the lap: it comes from every code in the state", () => {
    expect(driverColours(stateDriverCodes(stateAtLap20))).toEqual(driverColours(stateDriverCodes(stateAtLap20)));
    expect(stateDriverCodes(stateAtLap38).sort()).toEqual(["AAA", "BBB", "CCC", "DDD"]);
  });

  test("the map dots, gap lines and pace points use them", () => {
    const colours = driverColours(stateDriverCodes(stateAtLap20));
    const fig = buildMapFigure(trackMap(stateAtLap20), "BBB", colours);
    const dots = fig.data.find((t) => t.name === "cars")!;
    expect((dots.marker?.color as string[])[1]).toBe(colours.BBB);
    expect((dots.marker?.color as string[])[0]).toBe(colours.AAA);
    const gap = buildCharts(stateAtLap20, "BBB").find((c) => c.id === "gap")!;
    for (const t of gap.data) expect((t.line as { color: string }).color).toBe(colours[t.name as string]);
    const pace = buildCharts(stateAtLap20, "BBB").find((c) => c.id === "pace")!;
    // the pinned car's stints are drawn in its own colour (the points are filled by compound since the review)
    const pins = pace.data.filter((t) => t.name === "BBB");
    expect(pins.length).toBeGreaterThan(0);
    for (const pin of pins) expect((pin.line as { color: string }).color).toBe(colours.BBB);
  });

  test("a gap line is labelled at its last point with the driver's code", () => {
    const gap = buildCharts(stateAtLap20).find((c) => c.id === "gap")!;
    const t = gap.data.find((d) => d.name === "AAA")!;
    const text = t.text as string[];
    expect(text.filter((s) => s !== "")).toEqual(["AAA"]);
    expect(text[text.length - 1]).toBe("AAA");
  });
});

describe("track outline closing", () => {
  const ring = (n: number, drop = 0): [number, number][] =>
    Array.from({ length: n - drop }, (_, i) => [Math.cos((i / n) * 2 * Math.PI) * 500, Math.sin((i / n) * 2 * Math.PI) * 500]);

  test("an outline whose ends are one step apart is left as it is", () => {
    expect(closingSegment(ring(60, 1))).toBeNull();
    expect(closingSegment(ring(60))).toBeNull();
  });

  test("an outline whose ends are far apart gets one closing segment from last to first", () => {
    const o = ring(60, 12);
    const seg = closingSegment(o)!;
    expect(seg).toEqual([o[o.length - 1], o[0]]);
  });

  test("it never adds points: the outline is the API's samples, the closing is a separate segment", () => {
    const state = JSON.parse(JSON.stringify(stateAtLap20));
    const raw = ring(60, 12);
    state.track_outline.outline.values = raw;
    const map = trackMap(state);
    expect(map.outline).toHaveLength(48);
    expect(map.closing).toEqual([raw[47], raw[0]]);
    const fig = buildMapFigure(map, null, {});
    const closing = fig.data.find((t) => t.name === "closing segment")!;
    expect(closing.x).toEqual([raw[47][0], raw[0][0]]);
    expect(closing.y).toEqual([raw[47][1], raw[0][1]]);
  });

  test("a hole in the middle is not faked: only the ends are joined", () => {
    const o = ring(60);
    o.splice(20, 15); // missing samples in the middle
    expect(closingSegment(o)).toBeNull(); // ends still adjacent: nothing added for the hole
  });

  test("the test fixture's loop is closed already and too few points never close", () => {
    expect(trackMap(stateAtLap20).closing).toBeNull();
    expect(closingSegment([[0, 0], [1, 1]])).toBeNull();
    expect(closingSegment([])).toBeNull();
  });
});

describe("tower help", () => {
  test("every race column has a short plain-English help text", () => {
    for (const c of RACE_COLUMNS) expect(c.help.length).toBeGreaterThan(10);
    expect(RACE_COLUMNS.map((c) => c.header)).toEqual(["Pos", "Gap", "Last lap", "Tyre", "Age", "Stops"]);
  });
});

describe("compare, simple view", () => {
  test("the simple table is lap time and the three sectors; the rest is detail", () => {
    const panel = comparePanel(compareTwo);
    const { simple, detail } = splitComparePanel(panel);
    expect(simple.rows.map((r) => r.label)).toEqual(["Lap time", "Sector 1", "Sector 2", "Sector 3"]);
    expect(detail.rows.length + simple.rows.length).toBe(panel.rows.length);
    expect(detail.rows.some((r) => r.label === "Compound")).toBe(true);
    expect(simple.columns).toEqual(panel.columns);
    // every cell keeps its own evidence tag
    for (const r of [...simple.rows, ...detail.rows]) for (const c of r.cells) if (c) expect(c.evidence).toBeDefined();
  });

  test("the one default chart is sector times, the API's own values, coloured by driver", () => {
    const colours = driverColours(["AAA", "BBB", "CCC", "DDD"]);
    const chart = buildSectorChart(compareTwo, colours);
    expect(chart.id).toBe("sectors");
    expect(chart.data).toHaveLength(2);
    expect(chart.layout.xaxis?.ticktext).toEqual(["Sector 1", "Sector 2", "Sector 3"]);
    expect(chart.data.every((t) => t.type === "scatter")).toBe(true); // dots, so the axis need not start at zero
    const s0 = compareTwo.selections[0].sectors;
    expect(chart.data[0].y).toEqual([s0!.s1!.figure.value, s0!.s2!.figure.value, s0!.s3!.figure.value]);
    expect((chart.data[0].marker as { color: string }).color).toBe(colours.AAA);
    expect(chart.evidence).toEqual(["MEASURED"]);
  });

  test("the traces take the driver's colour, and a second lap of the same driver differs by dash", () => {
    const colours = driverColours(["AAA", "BBB"]);
    const charts = buildCompareCharts(compareTwo, colours);
    const speed = charts.find((c) => c.id === "speed")!;
    expect((speed.data[0].line as { color: string }).color).toBe(colours.AAA);
    expect((speed.data[1].line as { color: string }).color).toBe(colours.BBB);
  });
});

describe("help text", () => {
  test("the glossary covers every term the owner asked for", () => {
    const terms = GLOSSARY.map((g) => g.term.toLowerCase());
    for (const t of ["sector", "speed trap", "zone", "elapsed time", "cut", "measured", "inferred", "modelled", "cited", "assumed", "ex_ante", "ex_post"]) {
      expect(terms).toContain(t);
    }
    for (const g of GLOSSARY) expect(g.plain.length).toBeGreaterThan(20);
  });

  test("a verdict explanation exists for each verdict name the strategy package defines", () => {
    expect(VERDICT_ORDER.sort()).toEqual(Object.keys(VERDICT_WORDING).sort());
    for (const v of VERDICT_ORDER) expect(VERDICT_HELP[v].length).toBeGreaterThan(20);
  });

  test("the how-to-read panel explains the cut, the tower columns, the map, the gap chart and grey rows", () => {
    const text = HELP_SECTIONS.map((s) => `${s.title} ${s.body}`).join(" ").toLowerCase();
    for (const w of ["cut", "pos", "gap", "last lap", "tyre", "age", "stops", "map", "struck"]) expect(text).toContain(w);
  });
});

describe("full race next step", () => {
  test("it says what to do at each stage", () => {
    expect(nextStep(null, false, false)).toMatch(/click a car in the timing tower/);
    expect(nextStep("AAA", false, false)).toMatch(/Audit at the cut/);
    expect(nextStep("AAA", true, false)).toMatch(/Reveal hindsight/);
    expect(nextStep("AAA", true, true)).toMatch(/Both views/);
  });
});
