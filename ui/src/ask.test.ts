import { describe, expect, it } from "vitest";
import { askView, UNAVAILABLE_TEXT } from "./ask";

const fig = { label: "Gap", value: 1.2340, unit: "s", evidence: "MODELLED", source: "sim", caveat: "Simulator output", mode: "ex_ante" };
const base = {
  race_id: "r",
  cut_lap: 10,
  route: "strategy",
  figures: [fig],
  citations: ["Art. 30.5", { article: "30.5", text: "tyres" }],
  tool_trace: [
    { tool: "get_state", args: { lap: 10 }, status: "ok", payload_chars: 120 },
    { tool: "x", args: {}, status: "error", error: "boom" },
  ],
  policy_log: ["guard passed"],
  latency_ms: 812.5,
  cost_usd: 0.0031,
};

describe("askView", () => {
  it("ok shows answer, figures with tags, citations and how", () => {
    const v = askView({ ...base, status: "ok", answer: "Pit now." });
    expect(v.text).toBe("Pit now.");
    expect(v.badge).toBeNull();
    expect(v.figures[0]).toMatchObject({ label: "Gap", evidence: "MODELLED", mode: "ex_ante", caveat: "Simulator output", unit: "s" });
    expect(v.citations).toEqual(["Art. 30.5", "30.5 - tyres"]);
    expect(v.how.route).toBe("strategy");
    expect(v.how.tools).toHaveLength(2);
    expect(v.how.tools[0]).toMatchObject({ tool: "get_state", args: '{"lap":10}', status: "ok" });
    expect(v.how.tools[1].detail).toBe("boom");
    expect(v.how.policyLog).toEqual(["guard passed"]);
    expect(v.how.latency).toBe("812.5 ms");
    expect(v.how.cost).toBe("0.0031 USD");
  });

  it("unavailable shows the answer once, with no code badge and no extra note", () => {
    const v = askView({ ...base, status: "unavailable", code: "UNAVAILABLE", reason: "down", answer: "The answer could not be written because the language model did not respond. Try again in a moment." });
    expect(v.text).toBe("The answer could not be written because the language model did not respond. Try again in a moment.");
    expect(v.figures).toHaveLength(1);
    expect(v.badge).toBeNull();
    expect(JSON.stringify(v)).not.toMatch(/no recommendation is given/);
  });

  it("unavailable with no answer falls back to one fixed line, not the reason", () => {
    const v = askView({ status: "unavailable", code: "UNAVAILABLE", reason: "The tool is unavailable." });
    expect(v.text).toBe(UNAVAILABLE_TEXT);
    expect(v.badge).toBeNull();
  });

  it.each(["refused", "invalid", "clarification"])("%s shows reason, hint and code badge", (status) => {
    const v = askView({ ...base, status, answer: "x", reason: "Because", hint: "Try this", code: "WET_RACE" });
    expect(v.text).toBe("Because");
    expect(v.hint).toBe("Try this");
    expect(v.badge).toBe("WET_RACE");
    expect(v.figures).toHaveLength(1);
  });

  it("a refusal at the cut keeps its code and text, never the outage line", () => {
    const text = "HAM has just pitted: the tyre fitted shows on the out-lap, after the lap you are viewing (13). Nothing is recommended.";
    const refused = askView({ ...base, figures: [], status: "refused", code: "FUTURE_LAP_BLOCKED", refusal: "FUTURE_LAP_BLOCKED", answer: text, reason: text, hint: "View lap 14 or later and ask again." });
    expect(refused.text).toBe(text);
    expect(refused.hint).toBe("View lap 14 or later and ask again.");
    expect(refused.badge).toBe("FUTURE_LAP_BLOCKED");
    // an older server that still sends it as unavailable, but with the refusal code
    const old = askView({ ...base, status: "unavailable", code: "UNAVAILABLE", refusal: "FUTURE_LAP_BLOCKED", answer: text });
    expect(old.text).toBe(text);
  });

  it("falls back to answer when no reason, and reads refusal as the code", () => {
    const v = askView({ status: "refused", answer: "No.", refusal: "RED_FLAG" });
    expect(v.text).toBe("No.");
    expect(v.badge).toBe("RED_FLAG");
  });

  it("creates or reformats no numbers", () => {
    const v = askView({ status: "ok", answer: "a", figures: [{ ...fig, value: 1.2340 }, { ...fig, value: "1.234500" }], latency_ms: 7, cost_usd: 0 });
    expect(v.figures[0].value).toBe(String(1.234));
    expect(v.figures[1].value).toBe("1.234500");
    expect(v.how.latency).toBe("7 ms");
    expect(v.how.cost).toBe("0 USD");
  });

  it("survives a bare response", () => {
    const v = askView({ status: "ok" });
    expect(v.figures).toEqual([]);
    expect(v.citations).toEqual([]);
    expect(v.how.tools).toEqual([]);
    expect(v.how.latency).toBeNull();
    expect(v.text).toBeNull();
  });
});
