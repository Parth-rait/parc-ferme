import { describe, expect, test } from "vitest";
import { buildCharts, statusBands, statusChip, weatherLine, weatherText } from "./charts";
import { RACE_LAPS, lab, fig, stateAtLap20 } from "./fixtures";
import type { RaceState } from "./types";

function withStatus(cut: number, code: string | null, meaning: string[] = []): RaceState {
  const s = structuredClone(stateAtLap20);
  s.cut_lap = cut;
  s.track_status = code === null ? { note: "no code", meaning: [] } : { code: lab("Track status", code, "status code"), meaning };
  return s;
}

function withWeather(air: number | null, track: number | null): RaceState {
  const s = structuredClone(stateAtLap20);
  const w: Record<string, unknown> = { note: "weather" };
  if (air !== null) w.air_temp_c = lab("Air temperature", air, "degC");
  if (track !== null) w.track_temp_c = { label: "Track temperature", figure: fig(track, "degC", "INFERRED") };
  s.weather = w as RaceState["weather"];
  return s;
}

describe("status bands", () => {
  test("a safety car at the cut shades the cut lap only, never past the cut", () => {
    for (const cut of [1, 2, 20, RACE_LAPS]) {
      const bands = statusBands(withStatus(cut, "4", ["safety car"]));
      expect(bands).toHaveLength(1);
      expect(bands[0].kind).toBe("SC");
      expect(bands[0].x1).toBe(cut);
      expect(bands[0].x1).toBeLessThanOrEqual(cut);
    }
  });

  test("no band extends past the cut, even for a combined code", () => {
    const bands = statusBands(withStatus(20, "16"));
    for (const b of bands) expect(b.x1).toBeLessThanOrEqual(20);
    expect(bands[0].kind).toBe("VSC");
  });

  test("a history gives one merged band per run of SC or VSC laps, none past the cut", () => {
    const s = withStatus(15, "1");
    const codes: Record<number, string> = { 5: "4", 6: "4", 7: "4", 12: "6" };
    s.track_status.history = Array.from({ length: 15 }, (_, i) => ({ lap: i + 1, code: codes[i + 1] ?? "1", meaning: [] }));
    // a lap after the cut must be ignored even if present
    s.track_status.history.push({ lap: 16, code: "4", meaning: [] });
    const bands = statusBands(s);
    expect(bands.map((b) => [b.x0, b.x1, b.kind])).toEqual([
      [4, 7, "SC"],
      [11, 12, "VSC"],
    ]);
    for (const b of bands) expect(b.x1).toBeLessThanOrEqual(15);
  });

  test("green, yellow, missing status and the start give no band", () => {
    expect(statusBands(withStatus(20, "1"))).toEqual([]);
    expect(statusBands(withStatus(20, "2"))).toEqual([]);
    expect(statusBands(withStatus(20, null))).toEqual([]);
    expect(statusBands(withStatus(0, "4"))).toEqual([]);
  });
});

describe("the gap chart's bands", () => {
  test("no shaded band in the gap chart reaches past the cut", () => {
    const gap = buildCharts(withStatus(20, "4")).find((c) => c.id === "gap")!;
    const bands = (gap.layout.shapes ?? []).filter((s) => s.fillcolor && s.x0 !== 20);
    expect(bands.length).toBeGreaterThan(0);
    for (const b of bands) expect(Number(b.x1)).toBeLessThanOrEqual(20);
  });
});

describe("status chip", () => {
  test("shows the most severe status at the cut, with its meaning and evidence", () => {
    const chip = statusChip(withStatus(20, "16", ["virtual safety car deployed", "yellow"]));
    expect(chip?.text).toBe("VSC");
    expect(chip?.title).toBe("virtual safety car deployed; yellow");
    expect(chip?.evidence).toBe("MEASURED");
  });

  test("with no code the chip is a dash and carries no evidence tag", () => {
    const chip = statusChip(withStatus(0, null));
    expect(chip?.text).toBe("—");
    expect(chip?.evidence).toBeUndefined();
  });
});

describe("weather line", () => {
  test("shows the values as sent, with their evidence", () => {
    expect(weatherText(withWeather(24.1, 38))).toBe("Air 24.1 °C · Track 38 °C");
    const [air, track] = weatherLine(withWeather(24.1, 38));
    expect(air.evidence).toBe("MEASURED");
    expect(track.evidence).toBe("INFERRED");
  });

  test("a missing value is a dash, never an invented number", () => {
    expect(weatherText(withWeather(null, null))).toBe("Air — · Track —");
    const parts = weatherLine(withWeather(24.1, null));
    expect(parts[1].text).toBe("—");
    expect(parts[1].evidence).toBeUndefined();
  });

  test("every number in the strip carries an evidence label", () => {
    for (const p of weatherLine(withWeather(24.1, 38))) {
      if (p.text !== "—") expect(p.evidence).toBeDefined();
    }
  });
});
