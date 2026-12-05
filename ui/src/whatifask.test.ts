import { describe, expect, it } from "vitest";
import { ApiError } from "./api";
import {
  askPlaceholder,
  askRefusal,
  askRequestBody,
  askWhatIfView,
  isModelNotConfigured,
  MODEL_NOT_CONFIGURED,
} from "./whatif";
import type { AskResult } from "./types";

const fig = { label: "Expected points, alternative", value: 41.5, unit: "pts", evidence: "MODELLED", source: "sim", caveat: "Simulator output", mode: "ex_ante" };

function ask(extra: Record<string, unknown>): AskResult {
  return {
    status: "ok",
    race_id: "2024_monza",
    cut_lap: 17,
    backend_name: "baseline",
    evidence_labels: ["MODELLED"],
    code: null,
    reason: null,
    hint: null,
    ...extra,
  } as AskResult;
}

describe("askRequestBody", () => {
  it("builds the body with the driver when one is pinned", () => {
    expect(askRequestBody("2024_monza", 17, "  What if HAM pitted on lap 17?  ", "HAM")).toEqual({
      race_id: "2024_monza",
      cut_lap: 17,
      question: "What if HAM pitted on lap 17?",
      driver: "HAM",
    });
  });

  it("omits the driver when none is pinned", () => {
    const body = askRequestBody("2024_monza", 17, "What if I stayed out?", null);
    expect(body).not.toBeNull();
    expect(body && "driver" in body && body.driver).toBeFalsy();
    expect(JSON.parse(JSON.stringify(body))).toEqual({ race_id: "2024_monza", cut_lap: 17, question: "What if I stayed out?" });
  });

  it("returns null for an empty question", () => {
    expect(askRequestBody("2024_monza", 17, "   ", "HAM")).toBeNull();
  });

  it("builds the placeholder from the pinned driver and the cut", () => {
    expect(askPlaceholder(17, "VER")).toBe("What if VER pitted on lap 17 instead of staying out?");
    expect(askPlaceholder(17, null)).toBe("What if HAM pitted on lap 17 instead of staying out?");
  });
});

describe("askRefusal", () => {
  it("maps a refusal to its code and message", () => {
    const r = ask({ status: "refused", code: "OUT_OF_SCOPE", reason: "Wet races are not supported.", hint: "Try a dry race." });
    expect(askRefusal(r)).toEqual({ code: "OUT_OF_SCOPE", message: "Wet races are not supported.", hint: "Try a dry race." });
  });

  it("maps an invalid question the same way", () => {
    const r = ask({ status: "invalid", code: "INVALID_ARGUMENT", reason: "The cut is out of range." });
    expect(askRefusal(r)?.code).toBe("INVALID_ARGUMENT");
  });

  it("is null for an answered question", () => {
    expect(askRefusal(ask({ answer: "Pit on lap 18." }))).toBeNull();
  });
});

describe("isModelNotConfigured", () => {
  it("is true for the UNAVAILABLE error (HTTP 503)", () => {
    const e = new ApiError({ code: "UNAVAILABLE", message: "No model.", hint: "Set one up.", status: 503, endpoint: "/api/ask" });
    expect(isModelNotConfigured(e)).toBe(true);
    expect(MODEL_NOT_CONFIGURED).toBe("The language model is not configured.");
  });

  it("is false for other errors", () => {
    const e = new ApiError({ code: "INTERNAL_ERROR", message: "boom", hint: "", status: 500, endpoint: "/api/ask" });
    expect(isModelNotConfigured(e)).toBe(false);
    expect(isModelNotConfigured(new Error("network"))).toBe(false);
  });
});

describe("askWhatIfView", () => {
  it("keeps every figure with its evidence label and mode", () => {
    const v = askWhatIfView(ask({ answer: "Pit on lap 18 scores more.", figures: [fig], tool_trace: [{ tool: "run_what_if", args: {}, status: "ok" }] }));
    expect(v.isWhatIf).toBe(true);
    expect(v.figures).toHaveLength(1);
    expect(v.figures[0]).toMatchObject({ value: "41.5", unit: "pts", evidence: "MODELLED", mode: "ex_ante" });
    expect(v.unlabelled).toBe(0);
  });

  it("reports a figure without an evidence label rather than hiding it", () => {
    const bare = { label: "Gap", value: 1.2, unit: "s", source: "sim", caveat: null, mode: "ex_ante" };
    const v = askWhatIfView(ask({ answer: "x", figures: [fig, bare] }));
    expect(v.figures).toHaveLength(2);
    expect(v.figures.every((f) => f.label !== "" && f.value !== "")).toBe(true);
    expect(v.unlabelled).toBe(1);
    expect(v.figures.filter((f) => f.evidence === undefined)).toHaveLength(1);
  });

  it("is not a what-if when the route is another playbook", () => {
    const v = askWhatIfView(ask({ answer: "Race state.", route: "race_state", figures: [] }));
    expect(v.isWhatIf).toBe(false);
    expect(v.figures).toEqual([]);
  });
});
