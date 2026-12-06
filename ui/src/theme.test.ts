import { describe, expect, test } from "vitest";
import { buildCharts, buildMapFigure, plainLayout, chartBase, trackMap, PALETTE } from "./charts";
import { stateAtLap38 } from "./fixtures";

describe("one shared chart theme", () => {
  const base = chartBase();
  const layouts = [
    ...buildCharts(stateAtLap38, "SAI").map((c) => [c.id, c.layout] as const),
    ["map", buildMapFigure(trackMap(stateAtLap38), null).layout] as const,
    ["plain", plainLayout("x", "y")] as const,
  ];

  test("every builder uses the shared font, paper, plot background and hover label", () => {
    for (const [id, l] of layouts) {
      expect(l.font, id).toEqual(base.font);
      expect(l.paper_bgcolor, id).toBe(base.paper_bgcolor);
      expect(l.plot_bgcolor, id).toBe(base.plot_bgcolor);
      expect(l.hoverlabel, id).toEqual(base.hoverlabel);
    }
  });

  test("lap-axis charts share axis styling and legend position", () => {
    for (const [id, l] of layouts) {
      if (id === "map") continue;
      const x = l.xaxis as Record<string, unknown>;
      const y = l.yaxis as Record<string, unknown>;
      for (const k of ["gridcolor", "zeroline", "linecolor", "tickfont", "ticks"]) {
        expect(x[k], `${id} x ${k}`).toEqual((base.xaxis as Record<string, unknown>)[k]);
        expect(y[k], `${id} y ${k}`).toEqual((base.yaxis as Record<string, unknown>)[k]);
      }
      expect(l.legend, id).toEqual(base.legend);
    }
  });

  test("stint chart keeps compound colours and a thin outline", () => {
    const s = buildCharts(stateAtLap38).find((c) => c.id === "stints")!;
    const outline = s.data[0] as { line: { width: number } };
    const bar = s.data[1] as { line: { width: number } };
    expect(outline.line.width - bar.line.width).toBeLessThanOrEqual(2);
    expect(base.plot_bgcolor).toBe(PALETTE.paper);
  });
});

describe("theme accents", () => {
  test("black plot background and a raspberry cut line on lap-axis charts", () => {
    expect(PALETTE.paper).toBe("#05070c");
    const gap = buildCharts(stateAtLap38).find((c) => c.id === "gap")!;
    const line = (gap.layout.shapes ?? []).find((s) => s.type === "line");
    expect((line?.line as { color: string }).color).toBe(PALETTE.cut);
  });
});
