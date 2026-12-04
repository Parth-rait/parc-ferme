// The read-ahead buffer checks each payload's own race and cut against the key it is filed under. A payload
// that names another race or another cut is dropped on the way in, so it can never be shown for the key.
import { describe, expect, test } from "vitest";
import { stateAtLap } from "./fixtures";
import { createLapBuffer } from "./playbuffer";
import type { PositionSamplesPayload } from "./types";

const RACE = "2024_monza";

const posPayload = (cut: number, raceId = RACE): PositionSamplesPayload => ({
  race_id: raceId,
  cut_lap: cut,
  lap: cut,
  from_lap: cut - 1,
  label: "l",
  window_start_s: null,
  window_end_s: null,
  drivers: [],
  message: null,
});

const anchored = () => {
  const b = createLapBuffer();
  b.anchor(RACE, 10, 11);
  return b;
};

describe("payload checks on the way in", () => {
  test("a state whose cut_lap differs from the key is rejected", () => {
    const b = anchored();
    b.putState(RACE, 11, stateAtLap(12));
    expect(b.state(RACE, 11)).toBeNull();
    b.putState(RACE, 11, stateAtLap(10));
    expect(b.state(RACE, 11)).toBeNull();
    b.fail(RACE, 11, "positions");
    expect(b.ready(RACE, 11)).toBe(false); // nothing was accepted, so the state is still missing
  });

  test("a state that names another race is rejected", () => {
    const b = anchored();
    b.putState(RACE, 11, { ...stateAtLap(11), race_id: "2024_miami" });
    expect(b.state(RACE, 11)).toBeNull();
  });

  test("a positions payload whose cut_lap differs from the key is rejected", () => {
    const b = anchored();
    b.putPositions(RACE, 11, posPayload(12));
    expect(b.positions(RACE, 11)).toBeNull();
    b.putPositions(RACE, 11, posPayload(10));
    expect(b.positions(RACE, 11)).toBeNull();
    b.putState(RACE, 11, stateAtLap(11));
    expect(b.ready(RACE, 11)).toBe(false); // positions neither answered nor failed
  });

  test("a positions payload that names another race is rejected", () => {
    const b = anchored();
    b.putPositions(RACE, 11, posPayload(11, "2024_miami"));
    expect(b.positions(RACE, 11)).toBeNull();
  });

  test("a payload that matches its key is accepted (the checks are not over-tight)", () => {
    const b = anchored();
    b.putState(RACE, 11, stateAtLap(11));
    b.putPositions(RACE, 11, posPayload(11));
    expect(b.state(RACE, 11)!.cut_lap).toBe(11);
    expect(b.positions(RACE, 11)!.cut_lap).toBe(11);
    expect(b.ready(RACE, 11)).toBe(true);
  });
});
