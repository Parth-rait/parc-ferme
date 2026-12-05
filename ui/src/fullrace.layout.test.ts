import { describe, expect, test } from "vitest";
import { auditStory, columnTitle, sideBadge, soundnessOf, unavailableExplanation, auditSide, caveatLines, raceRules, appliedRule, thresholdRow, thresholdSummary } from "./fullrace";
import { rowCells, VERDICT_WORDING } from "./charts";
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

  test("race rules: cited and assumed rows, used-in-verdict flag, empty when absent", () => {
    const rows = raceRules({
      race_rules: [
        { key: "a", label: "Pit lane speed", figure: { value: 80, unit: "km/h", evidence: "CITED", source: "x" }, status: "CITED", citation: { doc: "Sporting Regulations 2024", article: "34.7", issue: "5", effective_date: "2024-02-28" }, source_hint: null, used_by_audit: false },
        { key: "min_distinct_dry_compounds", label: "Min compounds", figure: { value: 2, unit: "compounds", evidence: "ASSUMED", source: "x" }, status: "ASSUMED", citation: null, source_hint: "Article 30.5", used_by_audit: true },
      ],
    });
    expect(rows[0].basis).toBe("FIA Sporting Regulations 2024, Article 34.7, issue 5 (2024-02-28)");
    expect(rows[0].evidence).toBe("CITED");
    expect(rows[0].usedByAudit).toBe(false);
    expect(rows[1].basis).toBe("Assumed, not yet approved. Source: Article 30.5");
    expect(rows[1].usedByAudit).toBe(true);
    expect(raceRules(auditAtFlag)).toEqual([]);
  });

  test("applied line: the one rule the verdict used, with its match note; null when absent", () => {
    const base = { audit_rule: { key: "min_distinct_dry_compounds", figure: { value: 2, unit: "compounds", evidence: "ASSUMED", source: "season default" }, matches_rule_file: true } };
    const a = appliedRule(base);
    expect(a?.text).toBe("Applied in this verdict: at least 2 dry compounds");
    expect(a?.evidence).toBe("ASSUMED");
    expect(a?.matchNote).toBe("(matches the race's rule file)");
    expect(appliedRule({ audit_rule: { ...base.audit_rule, matches_rule_file: false } })?.matchNote).toBe("(differs from the race's rule file)");
    expect(appliedRule({ audit_rule: { ...base.audit_rule, matches_rule_file: null } })?.matchNote).toBeNull();
    expect(appliedRule(auditAtFlag)).toBeNull();
  });

  test("threshold row: one chip per threshold as sent, each labelled; null when absent or pending", () => {
    const firm: DecisionAuditResult = { ...auditAtFlag, verdict: "mistake", threshold_verdicts: { "0.5": "mistake", "1": "mistake", "2": "mistake" } };
    const rows = thresholdRow(firm);
    expect(rows?.map((r) => r.threshold)).toEqual(["0.5", "1", "2"]);
    expect(rows?.[0].text).toBe(`0.5 pts: ${VERDICT_WORDING.mistake}`);
    for (const c of rows ?? []) expect(c.evidence).toBe("ASSUMED");
    expect(thresholdRow({ ...auditAtFlag, threshold_verdicts: null })).toBeNull();
    expect(thresholdRow({ ...auditAtFlag, threshold_verdicts: {} })).toBeNull();
    expect(thresholdRow(undefined)).toBeNull();
    expect(thresholdRow({ ...auditAtFlag, threshold_verdicts: { "0.5": "pending_hindsight", "1": "pending_hindsight", "2": "pending_hindsight" } })).toBeNull();
  });

  test("threshold summary: firm when all agree, marginal when they differ, null when empty", () => {
    const firm: DecisionAuditResult = { ...auditAtFlag, verdict: "mistake", threshold_verdicts: { "0.5": "mistake", "1": "mistake", "2": "mistake" } };
    expect(thresholdSummary(thresholdRow(firm))).toBe("The same verdict at every threshold: the model's judgement is firm.");
    const mixed: DecisionAuditResult = { ...auditAtFlag, verdict: "mistake", threshold_verdicts: { "0.5": "good_call", "1": "mistake", "2": "mistake" } };
    expect(thresholdSummary(thresholdRow(mixed))).toBe("The verdict changes with the threshold: treat it as marginal.");
    expect(thresholdSummary(null)).toBeNull();
    expect(thresholdSummary([])).toBeNull();
  });
});
