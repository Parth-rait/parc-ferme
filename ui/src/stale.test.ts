import { describe, expect, test } from "vitest";
import { isStale } from "./stale";

const read = { raceId: "2024_1", cut: 50, driver: "VER", decisionLap: 45 };

describe("isStale: a result read at another cut is never current", () => {
  test("audit at lap 50, cut scrubbed back to 20: stale", () => {
    expect(isStale(read, { ...read, cut: 20 })).toBe(true);
  });
  test("same race, cut, driver and decision lap: not stale", () => {
    expect(isStale(read, { ...read })).toBe(false);
  });
  test("another driver, race or decision lap: stale", () => {
    expect(isStale(read, { ...read, driver: "NOR" })).toBe(true);
    expect(isStale(read, { ...read, raceId: "2024_2" })).toBe(true);
    expect(isStale(read, { ...read, decisionLap: 30 })).toBe(true);
  });
  test("a null decision lap on the result (a question) ignores the decision lap", () => {
    expect(isStale({ ...read, decisionLap: null }, { ...read, decisionLap: 10 })).toBe(false);
    expect(isStale({ ...read, decisionLap: null }, { ...read, cut: 20 })).toBe(true);
  });
});
