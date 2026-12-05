import { describe, expect, it } from "vitest";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { askView, displayValue } from "./ask";
import { AskEvidence } from "./components/AskEvidence";
import { auditPanel } from "./charts";
import { auditPending, auditAtFlag } from "./fixtures";
import { auditSide, auditStory, sideBadge } from "./fullrace";

const fig = { label: "Alternative minus baseline", value: -3.337704125023169, unit: "points", evidence: "MODELLED", mode: "ex_ante", source: "sim", caveat: "Long caveat of the figure." };
const answer = {
  status: "ok",
  race_id: "r",
  cut_lap: 38,
  answer: "In the model, the alternative scores fewer expected points than the baseline, by more than simulation noise.",
  evidence_notes: ["Evidence labels: MODELLED.", "Knowledge mode: ex_ante.", "Caveat: The simulator's own caveat."],
  figures: [fig, { ...fig, label: "Gap", value: 4 }],
  citations: [],
  route: "what_if",
  tool_trace: [{ tool: "run_what_if", args: {}, status: "ok", payload_chars: 10 }],
  policy_log: ["final number_guard: ok"],
};

describe("the Ask answer: verdict first, evidence folded", () => {
  it("the view model keeps the answer apart from the evidence notes", () => {
    const v = askView(answer);
    expect(v.text).toBe(answer.answer);
    expect(v.text).not.toMatch(/Evidence labels/);
    expect(v.evidenceNotes).toEqual(answer.evidence_notes);
    expect(v.evidenceSummary).toBe("Evidence: 2 figures");
  });

  it("the summary line counts what there is", () => {
    expect(askView({ ...answer, figures: [fig] }).evidenceSummary).toBe("Evidence: 1 figure");
    expect(askView({ status: "ok", answer: "a", figures: [], citations: ["Art. 30.5"] }).evidenceSummary).toBe("Evidence: 1 citation");
    expect(askView({ status: "ok", answer: "a", evidence_notes: ["n"] }).evidenceSummary).toBe("Evidence: 1 note");
  });

  it("the evidence is closed until it is opened, and holds the figures, notes and how", () => {
    const html = renderToStaticMarkup(createElement(AskEvidence, { v: askView(answer), prefix: "ask" }));
    expect(html).toMatch(/<details class="ask-evidence" data-testid="ask-evidence">/); // no `open` attribute
    expect(html).not.toMatch(/<details class="ask-evidence" open/);
    expect(html).toContain("Evidence: 2 figures");
    expect(html).toContain("Evidence labels: MODELLED.");
    expect(html).toContain("Long caveat of the figure.");
    expect(html).toContain("How this was answered");
    expect(renderToStaticMarkup(createElement(AskEvidence, { v: askView(answer), prefix: "ask", open: true }))).toMatch(/open=""/);
  });

  it("an answer with nothing behind it draws no disclosure", () => {
    const v = askView({ status: "refused", answer: "No.", reason: "No." });
    expect(renderToStaticMarkup(createElement(AskEvidence, { v, prefix: "ask" }))).toBe("");
  });

  it("figure values show at most three decimals, for display only", () => {
    const v = askView(answer);
    expect(v.figures[0].value).toBe("-3.338");
    expect(v.figures[1].value).toBe("4");
    expect(displayValue(0.0004)).toBe("0.0004");
    expect(displayValue("1.234500")).toBe("1.234500"); // a string is shown as it came
    expect(answer.figures[0].value).toBe(-3.337704125023169); // the value sent is untouched
  });
});

describe("the Judge view before the flag leads with the ex_ante judgement", () => {
  const pending = (j: "sound" | "poor" | "between") => ({ ...auditPending, ex_ante_judgement: j });

  it.each([
    ["sound", /Sound with what was known at the time/],
    ["poor", /Poor with what was known at the time/],
    ["between", /Too close to call with what was known at the time/],
  ] as const)("%s", (j, text) => {
    const panel = auditPanel(pending(j));
    expect(panel.verdict).toMatch(text);
    expect(panel.verdictNote).toMatch(/needs hindsight, which is only shown when you view the race at the flag/);
    expect(auditStory("NOR", 20, pending(j), undefined).sentence).toMatch(/hindsight: view the race at the flag/i);
  });

  it("without the API's judgement (an older server) it says there is no verdict yet, as before", () => {
    expect(auditPanel(auditPending).verdict).toBe("Pending hindsight");
    expect(auditStory("NOR", 20, auditPending, undefined).sentence).toMatch(/no verdict/);
  });

  it("the ex_ante column badge follows the judgement instead of 'too close to call'", () => {
    expect(sideBadge(undefined, "ex_ante", true, "sound").text).toBe("The model judges: looked sound at the time");
    expect(sideBadge(undefined, "ex_ante", true, "poor").text).toBe("The model judges: looked poor at the time");
    expect(sideBadge(undefined, "ex_ante", true, "between").text).toBe("The model judges: too close to call");
    expect(auditSide(pending("sound"), "ex_ante").verdictNote).toMatch(/model judges the call sound/);
  });

  it("a full verdict at the flag is unchanged and leads", () => {
    expect(auditPanel(auditAtFlag).verdictNote).toBeUndefined();
    expect(auditPanel({ ...auditAtFlag, ex_ante_judgement: "sound" }).verdict).toBe("Mistake");
    expect(auditStory("NOR", 20, undefined, auditAtFlag).sentence).toMatch(/the model judges this mistake/i);
  });
});
