import { describe, expect, test } from "vitest";
import { auditStory, columnTitle, sideBadge, soundnessOf, unavailableExplanation, auditSide, caveatLines } from "./fullrace";
import { rowCells } from "./charts";
import { auditAtFlag, auditPending, auditUnavailable, auditResponse } from "./fixtures";
import type { DecisionAuditResult } from "./types";

const unlucky: DecisionAuditResult = {
  ...auditAtFlag,
  verdict: "unlucky",
  actual_action: { pit_laps: [17], compounds: ["HARD"] },
};

describe("full race layout view-model", () => {
  test("headline names the decision and the verdict from response fields only", () => {
    const s = auditStory("NOR", 17, unlucky, unlucky);
    expect(s.decision).toBe("NOR: pit on lap 17 for HARD");
    expect(s.sentence).toBe(
      "Judged at lap 17: it looked sound. With hindsight: it turned out poor. So the model judges this unlucky.",
    );
  });

  test("verdict table maps to each view", () => {
    expect(soundnessOf("good_call", "ex_ante")).toBe("sound");
    expect(soundnessOf("lucky", "ex_ante")).toBe("poor");
    expect(soundnessOf("lucky", "ex_post")).toBe("sound");
    expect(soundnessOf("mistake", "ex_post")).toBe("poor");
    expect(soundnessOf("too_close_to_call", "ex_post")).toBe("not_called");
    expect(soundnessOf("pending_hindsight", "ex_post")).toBe("pending");
  });

  test("before hindsight there is no verdict sentence", () => {
    expect(auditStory("NOR", 20, auditPending, undefined).sentence).toMatch(/no verdict/);
    expect(auditStory("NOR", 20, undefined, undefined).sentence).toMatch(/Run the audit/);
  });

  test("both columns are labelled with their mode and badges are worded as the model's judgement", () => {
    expect(columnTitle("ex_ante", 17)).toBe("What was known at lap 17 (ex ante)");
    expect(columnTitle("ex_post", 57)).toMatch(/\(ex post\)/);
    expect(sideBadge("unlucky", "ex_ante", true).text).toMatch(/^The model judges/);
    expect(sideBadge(undefined, "ex_post", false).tone).toBe("pending");
  });

  test("no figure on either side lacks an evidence label and mode", () => {
    for (const mode of ["ex_ante", "ex_post"] as const) {
      const side = auditSide(auditResponse, mode);
      const cells = rowCells(side.rows);
      expect(cells.length).toBeGreaterThan(0);
      for (const c of cells) {
        expect(c.evidence).toBeTruthy();
        expect(c.mode).toBe(mode);
      }
    }
  });

  test("unavailable state explains the lap rule", () => {
    const r = auditUnavailable.reason;
    expect(unavailableExplanation(r, 20, 19)).toMatch(/scrub to at least lap 22/);
    expect(unavailableExplanation("x", 20, 40)).toBe("x");
  });

  test("caveats gather backend and priors", () => {
    const lines = caveatLines(auditSide(auditAtFlag, "ex_post"));
    expect(lines.some((l) => l.startsWith("Backend:"))).toBe(true);
  });
});
