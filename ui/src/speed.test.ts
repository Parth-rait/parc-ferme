// Replay speed: real-time animation by sample timestamp, the speed buttons and Play's step wait.
import { describe, expect, test, vi } from "vitest";
import {
  DEFAULT_SPEED,
  REST_AFTER_MS,
  SPEEDS,
  STEP_MS,
  animationMs,
  clockText,
  formatClock,
  lapSeconds,
  loadSpeed,
  parsePositions,
  positionAt,
  runLapClock,
  saveSpeed,
  shouldAnimate,
  stepDelayMs,
  ANIMATE_IF_READY_MS,
  type RunnerEnv,
} from "./trail";
import type { PositionSamplesPayload } from "./types";

const RACE = "2024_monza";
const fig = (v: number) => ({
  label: "w",
  figure: { value: v, unit: "s", evidence: "MEASURED" as const, source: "x", caveat: null, mode: "ex_ante" as const },
});
function drv(code: string, rows: number[][]) {
  return {
    driver: code,
    gaps_before: [],
    samples: { label: code, unit: "s, m, m", evidence: "MEASURED" as const, source: "p", caveat: null, mode: "ex_ante" as const, columns: ["t_s", "x_m", "y_m"], values: rows },
  };
}
// window 1000 s to 1090 s = 90 s; FAST laps in 80 s of samples, SLOW takes the full 90 s
const PAYLOAD: PositionSamplesPayload = {
  race_id: RACE,
  cut_lap: 5,
  lap: 5,
  from_lap: 4,
  label: "l",
  window_start_s: fig(1000),
  window_end_s: fig(1090),
  drivers: [
    drv("FAST", [[0, 0, 0], [40, 400, 0], [80, 800, 0]]),
    drv("SLOW", [[0, 0, 10], [45, 450, 10], [90, 900, 10]]),
  ],
  message: null,
};
const lap = parsePositions(PAYLOAD, RACE, 5)!;

function fakeEnv() {
  let next = 1;
  const queue = new Map<number, (n: number) => void>();
  const env: RunnerEnv = {
    raf: (cb) => {
      const id = next++;
      queue.set(id, cb);
      return id;
    },
    caf: (id) => void queue.delete(id),
  };
  const step = (now: number) => {
    const cbs = [...queue.values()];
    queue.clear();
    cbs.forEach((cb) => cb(now));
  };
  return { env, step, pending: () => queue.size };
}

describe("duration is the API window length over the speed", () => {
  test("the lap length comes from the window figures, else the latest sample time", () => {
    expect(lap.windowS).toBe(90);
    expect(lapSeconds(lap)).toBe(90);
    const noWin = parsePositions({ ...PAYLOAD, window_start_s: null, window_end_s: null }, RACE, 5)!;
    expect(lapSeconds(noWin)).toBe(90); // max t_s
  });

  test.each(SPEEDS)("at %sx the animation lasts window / speed", (sp) => {
    expect(animationMs(90, sp)).toBeCloseTo(90000 / sp, 6);
    const { env, step } = fakeEnv();
    const done = vi.fn();
    const frames: number[] = [];
    runLapClock(env, lapSeconds(lap), () => sp, (t) => frames.push(t), done);
    const dt = 100;
    let now = 0;
    while (!done.mock.calls.length && now < 200000) {
      step(now);
      now += dt;
    }
    expect(Math.abs(now - dt - 90000 / sp)).toBeLessThanOrEqual(dt); // finished within one frame of the real duration
    expect(frames[0]).toBe(0);
  });

  test("1x is the default and a 90 s lap takes 90 s", () => {
    expect(DEFAULT_SPEED).toBe(1);
    expect(animationMs(90, DEFAULT_SPEED)).toBe(90000);
    expect([...SPEEDS]).toEqual([1, 1.5, 2, 3, 5, 10]);
  });
});

describe("positions follow the samples' own timestamps", () => {
  test("each car is where its own t_s puts it, not at the same index", () => {
    const [fast, slow] = lap.cars;
    expect(positionAt(fast, 40)).toMatchObject({ x: 400 });
    expect(positionAt(slow, 40)!.x).toBeCloseTo(400, 6); // 40 s of 45 s along 0..450
    expect(positionAt(slow, 45)).toMatchObject({ x: 450 });
    expect(positionAt(fast, 80)).toMatchObject({ x: 800 });
    expect(positionAt(fast, 90)).toMatchObject({ x: 800 }); // finished early, waits on its last sample
    expect(positionAt(slow, 90)).toMatchObject({ x: 900 });
  });

  test("at 1x after 30 s of frames the clock is at sample time 30, at 5x after 6 s too", () => {
    for (const [sp, ms] of [[1, 30000], [5, 6000]] as const) {
      const { env, step } = fakeEnv();
      let last = -1;
      runLapClock(env, 90, () => sp, (t) => (last = t), () => {});
      step(0);
      step(ms);
      expect(last).toBeCloseTo(30, 6);
    }
  });
});

describe("speed change mid-lap", () => {
  test("continues from the current elapsed time, with no jump", () => {
    const { env, step } = fakeEnv();
    let sp = 1;
    const seen: number[] = [];
    runLapClock(env, 90, () => sp, (t) => seen.push(t), () => {});
    step(0);
    step(10000); // 10 s at 1x
    expect(seen[seen.length - 1]).toBeCloseTo(10, 6);
    sp = 10;
    step(10016);
    const t = seen[seen.length - 1];
    expect(t).toBeCloseTo(10 + 0.16, 6); // moved on by one frame at 10x, did not restart or jump
    step(11016); // one more second at 10x
    expect(seen[seen.length - 1]).toBeCloseTo(t + 10, 6);
  });
});

describe("cancel and reduced motion", () => {
  test("a cancel stops the clock with no more frames and no done", () => {
    const { env, step, pending } = fakeEnv();
    const frames: number[] = [];
    const done = vi.fn();
    const cancel = runLapClock(env, 90, () => 1, (t) => frames.push(t), done);
    step(0);
    step(500);
    cancel();
    expect(pending()).toBe(0);
    step(1e6);
    expect(frames).toHaveLength(2);
    expect(done).not.toHaveBeenCalled();
  });

  test("reduced motion jumps to the lap end, whatever the speed", () => {
    const f = { playing: true, reducedMotion: true, fromCut: 4, toCut: 5, waitedMs: 10, hasSamples: true };
    expect(shouldAnimate(f)).toBe(false);
    expect(stepDelayMs({ replay: true, reducedMotion: true, status: "running" })).toBe(STEP_MS);
  });
});

describe("Play's step wait", () => {
  test("waits for the running animation, then rests briefly", () => {
    expect(stepDelayMs({ replay: true, reducedMotion: false, status: "running" })).toBeNull();
    expect(stepDelayMs({ replay: true, reducedMotion: false, status: "done" })).toBe(REST_AFTER_MS);
  });
  test("a lap that is not animated steps after the plain pause; no report yet allows for the late fetch", () => {
    expect(stepDelayMs({ replay: true, reducedMotion: false, status: "idle" })).toBe(STEP_MS);
    expect(stepDelayMs({ replay: true, reducedMotion: false, status: "none" })).toBe(ANIMATE_IF_READY_MS + STEP_MS);
    expect(stepDelayMs({ replay: false, reducedMotion: false, status: "running" })).toBe(STEP_MS);
  });
  test("the wait before the next lap is the lap's duration over the speed (plus the rest)", () => {
    for (const sp of SPEEDS) expect(animationMs(lapSeconds(lap), sp) + REST_AFTER_MS).toBeCloseTo(90000 / sp + REST_AFTER_MS, 6);
  });
});

describe("speed memory and the clock text", () => {
  test("remembered in storage, inside try/catch, and a bad value falls back to 1x", () => {
    const mem = new Map<string, string>();
    const st = { getItem: (k: string) => mem.get(k) ?? null, setItem: (k: string, v: string) => void mem.set(k, v) };
    expect(loadSpeed(st)).toBe(1);
    saveSpeed(3, st);
    expect(loadSpeed(st)).toBe(3);
    mem.set("parc.replaySpeed", "7");
    expect(loadSpeed(st)).toBe(1);
    const boom = { getItem: () => { throw new Error("blocked"); }, setItem: () => { throw new Error("blocked"); } };
    expect(loadSpeed(boom)).toBe(1);
    expect(() => saveSpeed(2, boom)).not.toThrow();
  });
  test("formats API times as m:ss.t", () => {
    expect(formatClock(81.4)).toBe("1:21.4");
    expect(formatClock(88.1)).toBe("1:28.1");
    expect(formatClock(5)).toBe("0:05.0");
    expect(clockText(81.4, 88.1)).toBe("lap time 1:21.4 of 1:28.1");
    expect(clockText(null, 88.1)).toBe("lap time 1:28.1");
  });
});
