import { describe, expect, it } from "vitest";
import { compareCutLap, explainCut, explainQuestion } from "./compare";

describe("explainQuestion", () => {
  it("names each driver with its lap, in order, for two selections", () => {
    expect(explainQuestion([{ driver: "LEC", lap: 20 }, { driver: "NOR", lap: 20 }])).toBe("Compare LEC lap 20 with NOR lap 20");
  });

  it("lists three selections with commas and 'and'", () => {
    expect(
      explainQuestion([
        { driver: "LEC", lap: 20 },
        { driver: "NOR", lap: 22 },
        { driver: "PIA", lap: 21 },
      ]),
    ).toBe("Compare LEC lap 20, NOR lap 22 and PIA lap 21");
  });

  it("returns null for fewer than two selections", () => {
    expect(explainQuestion([])).toBeNull();
    expect(explainQuestion([{ driver: "LEC", lap: 20 }])).toBeNull();
  });
});

describe("explainCut", () => {
  it("uses the largest selected lap plus one, as the compare request does (D68)", () => {
    const sels = [
      { driver: "LEC", lap: 20 },
      { driver: "NOR", lap: 22 },
      { driver: "PIA", lap: 21 },
    ];
    expect(explainCut(sels, 57)).toBe(23);
    expect(explainCut(sels, 57)).toBe(compareCutLap([20, 22, 21], 57));
  });

  it("is capped at the race length", () => {
    expect(explainCut([{ driver: "LEC", lap: 57 }], 57)).toBe(57);
  });

  it("returns null with no selections", () => {
    expect(explainCut([], 57)).toBeNull();
  });
});
