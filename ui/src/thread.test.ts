import { describe, expect, it } from "vitest";
import { appendEntry, entryLabel, lapTag, sendsOnKey, THREAD_CAP } from "./thread";

describe("thread", () => {
  it("appends in order, oldest first", () => {
    let t: string[] = [];
    t = appendEntry(t, "first");
    t = appendEntry(t, "second");
    expect(t).toEqual(["first", "second"]);
  });

  it("drops the oldest past the cap", () => {
    let t: number[] = [];
    for (let i = 0; i < THREAD_CAP + 5; i++) t = appendEntry(t, i);
    expect(t).toHaveLength(THREAD_CAP);
    expect(t[0]).toBe(5);
    expect(t[t.length - 1]).toBe(THREAD_CAP + 4);
  });

  it("labels asks with the question and judges with the decision", () => {
    expect(entryLabel({ question: "Why pit?" })).toBe("Why pit?");
    expect(entryLabel({ judge: { noun: "pit call", lap: 22 } })).toBe("Judge pit call at lap 22");
  });

  it("tags the lap and driver", () => {
    expect(lapTag({ cut: 30, driver: null })).toBe("asked at lap 30");
    expect(lapTag({ cut: 30, driver: "VER" })).toBe("asked at lap 30, VER");
  });

  it("Enter sends, Shift+Enter does not", () => {
    expect(sendsOnKey({ key: "Enter", shiftKey: false })).toBe(true);
    expect(sendsOnKey({ key: "Enter", shiftKey: true })).toBe(false);
    expect(sendsOnKey({ key: "a", shiftKey: false })).toBe(false);
  });
});
