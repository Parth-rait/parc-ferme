// Full Race mode: the decision audit read at the cut (`ex_ante`) beside the same decision read with
// hindsight (`ex_post`). Pure functions; the verdict and every figure are the API's, worded as the
// model's judgement. Hindsight reads laps after the dashboard cut, so it is a separate, labelled call.

import {
  HINDSIGHT_NEEDED,
  VERDICT_WORDING,
  actionText,
  auditPanel,
  type Panel,
  type PanelAction,
  type PanelRow,
} from "./charts";
import type { AnteJudgement, DecisionAuditRequest, DecisionAuditResult, Evidence, Mode, VerdictCode } from "./types";

export interface AuditRequestResult {
  body: DecisionAuditRequest | null;
  problems: string[];
}

/** One call to `POST /api/decision-audit`: `viewLap` is the lap the audit is read at (the dashboard cut for
 * the ex_ante side, a later lap for hindsight). A view lap under decision lap + 2 is still sent: the API
 * answers `unavailable` with its own reason, which is shown. */
export function auditRequest(
  raceId: string,
  driver: string | null,
  decisionLap: number,
  viewLap: number,
  total: number,
): AuditRequestResult {
  const problems: string[] = [];
  if (!driver) problems.push("Pin a driver in the timing tower first.");
  if (!Number.isInteger(decisionLap) || decisionLap < 1 || decisionLap > total) {
    problems.push(`The decision lap must be a whole number from 1 to ${total}.`);
  } else if (!Number.isInteger(viewLap) || viewLap < decisionLap) {
    problems.push(`The view lap (${viewLap}) is before the decision lap (${decisionLap}): the decision has not been made yet at that view.`);
  } else if (viewLap > total) {
    problems.push(`The view lap must be at most the last lap, ${total}.`);
  }
  if (problems.length > 0 || !driver) return { body: null, problems };
  return { body: { race_id: raceId, driver, decision_lap: decisionLap, view_lap: viewLap }, problems: [] };
}

export interface AuditSide {
  mode: Mode;
  status: "ok" | "unavailable";
  reason: string | null;
  /** The verdict in the API's wording, or null when this side does not carry one. */
  verdict: string | null;
  verdictCode: DecisionAuditResult["verdict"];
  verdictNote: string | null;
  rows: PanelRow[];
  actions: PanelAction[];
  caveats: string[];
  priorsDominant: string[];
  inventoryUnverified: boolean;
  backend: string;
  /** The lap this result was read at. */
  viewLap: number;
}

/** One half of an audit result. Only figures of `mode` are shown on a side. The verdict (D07) needs both
 * halves: before the flag it is `pending_hindsight`, and at the flag it belongs to the hindsight side. */
export function auditSide(r: DecisionAuditResult, mode: Mode): AuditSide {
  const p: Panel = auditPanel(r);
  const ok = r.status === "ok";
  const hasHindsight = r.ex_post_regret_pts !== null && r.ex_post_regret_pts !== undefined;
  let verdict: string | null = null;
  let note: string | null = null;
  if (ok && r.verdict) {
    if (mode === "ex_post" || !hasHindsight) {
      verdict = VERDICT_WORDING[r.verdict];
      if (r.verdict === "pending_hindsight") {
        note =
          mode === "ex_post"
            ? "Hindsight is computed only at the flag: this view lap is before it, so there is no hindsight half yet."
            : r.ex_ante_judgement
              ? `With what was known at the time, ${ANTE_SENTENCE[r.ex_ante_judgement]}. ${HINDSIGHT_NEEDED}`
              : "The verdict needs the hindsight half, which comes only at the flag. The ex_ante half is below.";
      }
    } else {
      note = "This read includes hindsight, so the verdict is shown on the hindsight side.";
    }
  }
  return {
    mode,
    status: r.status,
    reason: r.reason,
    verdict,
    verdictCode: verdict ? r.verdict : null,
    verdictNote: note,
    rows: ok ? p.rows.filter((row) => row.figure?.mode === mode) : [],
    actions: ok && (mode === "ex_ante" || hasHindsight) ? p.actions : [],
    caveats: r.caveats,
    priorsDominant: r.priors_dominant ?? [],
    inventoryUnverified: r.inventory_unverified === true,
    backend: r.backend_name,
    viewLap: r.cut_lap,
  };
}

/** Rule citations a response carries (a `citations` list of strings or objects), as text. Nothing is
 * invented: a response without any gives an empty list. The audit endpoint carries none until the agent
 * (A6) attaches them. */
export function ruleCitations(response: unknown): string[] {
  const out: string[] = [];
  const text = (c: unknown): string | null => {
    if (typeof c === "string") return c;
    if (c && typeof c === "object") {
      const o = c as Record<string, unknown>;
      const parts = ["source", "document", "clause", "article", "title", "text"]
        .map((k) => o[k])
        .filter((v): v is string => typeof v === "string" && v.length > 0);
      return parts.length > 0 ? parts.join(", ") : null;
    }
    return null;
  };
  const walk = (o: unknown): void => {
    if (Array.isArray(o)) o.forEach(walk);
    else if (o && typeof o === "object") {
      const rec = o as Record<string, unknown>;
      for (const key of ["citations", "rule_citations"]) {
        if (Array.isArray(rec[key])) for (const c of rec[key] as unknown[]) {
          const t = text(c);
          if (t) out.push(t);
        }
      }
      for (const v of Object.values(rec)) if (v && typeof v === "object") walk(v);
    }
  };
  walk(response);
  return out;
}

export interface RuleRow {
  key: string;
  label: string;
  value: string;
  evidence: "CITED" | "ASSUMED";
  basis: string;
  usedByAudit: boolean;
}

/** The race's rules (`race_rules`), one row each: value and unit with its evidence, then the FIA citation,
 * or "Assumed, not yet approved" with the source hint. `usedByAudit` is true only for the rule the verdict
 * applied. Nothing is invented. */
export function raceRules(response: unknown): RuleRow[] {
  const list = (response as { race_rules?: unknown } | null | undefined)?.race_rules;
  if (!Array.isArray(list)) return [];
  return list.map((r) => {
    const x = r as Record<string, any>;
    const c = x.citation as Record<string, any> | null | undefined;
    const cited = x.figure?.evidence === "CITED" && c;
    return {
      key: String(x.key),
      label: String(x.label),
      value: `${x.figure?.value} ${x.figure?.unit ?? ""}`.trim(),
      evidence: cited ? "CITED" : "ASSUMED",
      basis: cited
        ? `FIA ${c.doc}, Article ${c.article}, issue ${c.issue} (${c.effective_date})`
        : `Assumed, not yet approved. Source: ${x.source_hint ?? "none given"}`,
      usedByAudit: x.used_by_audit === true,
    };
  });
}

export interface AppliedRule {
  /** "Applied in this verdict: at least 2 dry compounds". */
  text: string;
  evidence: "CITED" | "ASSUMED";
  /** "(matches the race's rule file)", "(differs from the race's rule file)", or null when the file has no such item. */
  matchNote: string | null;
}

/** The one rule the verdict applied (`audit_rule`), read off the response; null when absent. */
export function appliedRule(response: unknown): AppliedRule | null {
  const a = (response as { audit_rule?: unknown } | null | undefined)?.audit_rule as Record<string, any> | null | undefined;
  if (!a || typeof a !== "object") return null;
  const f = (a.figure ?? {}) as Record<string, any>;
  const matches = a.matches_rule_file;
  return {
    text: `Applied in this verdict: at least ${f.value} dry compounds`,
    evidence: f.evidence === "CITED" ? "CITED" : "ASSUMED",
    matchNote:
      typeof matches === "boolean"
        ? matches
          ? "(matches the race's rule file)"
          : "(differs from the race's rule file)"
        : null,
  };
}

export { actionText };

/** What the person should do next, in one plain sentence, from how far they have got. */
export function nextStep(pinned: string | null, anteDone: boolean, postDone: boolean): string {
  if (!pinned) return "Next: click a car in the timing tower to pin it. The audit is of that car's pit call.";
  if (!anteDone) return "Next: choose the lap the car pitted on (the decision lap), then press “Audit at the cut”.";
  if (!postDone) return "Next: press “Reveal hindsight” to see how the same call looks with hindsight.";
  return "Both views are in. Change the car or the decision lap to judge another call.";
}

// ---- the five-second story: "at the time X, with hindsight Y, so the call was Z" ----

export type Soundness = "sound" | "poor" | "not_called" | "pending";

const ANTE_SOUNDNESS: Record<AnteJudgement, Soundness> = { sound: "sound", poor: "poor", between: "not_called" };
const ANTE_SENTENCE: Record<AnteJudgement, string> = {
  sound: "the model judges the call sound",
  poor: "the model judges it a poor call",
  between: "the model judges it too close to call",
};

/** How one view judged the call, read off the API's combined verdict by the table in
 * src/parc/strategy/protocol.py (D07). No number is computed. */
export function soundnessOf(verdict: DecisionAuditResult["verdict"] | undefined, mode: Mode, ante?: AnteJudgement | null): Soundness {
  // Before the flag there is no full verdict, but the ex_ante half alone is judged (the API says how).
  if ((!verdict || verdict === "pending_hindsight") && mode === "ex_ante" && ante) return ANTE_SOUNDNESS[ante];
  if (!verdict) return "not_called";
  if (verdict === "too_close_to_call") return "not_called";
  if (verdict === "pending_hindsight") return mode === "ex_post" ? "pending" : "not_called";
  const anteSound = verdict === "good_call" || verdict === "unlucky";
  const postSound = verdict === "good_call" || verdict === "lucky";
  return (mode === "ex_ante" ? anteSound : postSound) ? "sound" : "poor";
}

const ANTE_WORDS: Record<Soundness, string> = {
  sound: "it looked sound",
  poor: "it looked poor",
  not_called: "the model could not call it",
  pending: "not worked out yet",
};
const POST_WORDS: Record<Soundness, string> = {
  sound: "it turned out fine",
  poor: "it turned out poor",
  not_called: "the model could not call it",
  pending: "not worked out yet (hindsight comes only at the flag)",
};

export interface AuditStory {
  /** e.g. "Pit on lap 17 for HARD", from the response's own action taken; else "Pit call at lap N". */
  decision: string;
  /** One sentence built from the response's verdict only. */
  sentence: string;
  anteLine: string;
  postLine: string;
  /** The model's combined verdict wording, or null when no verdict is available. */
  verdictWord: string | null;
  verdictCode: DecisionAuditResult["verdict"];
}

/** The combined verdict lives on the hindsight read (at the flag); the cut read carries `pending_hindsight`. */
export function auditStory(
  driver: string | null,
  decisionLap: number,
  ante: DecisionAuditResult | undefined,
  post: DecisionAuditResult | undefined,
): AuditStory {
  const taken = post?.status === "ok" ? post.actual_action : ante?.status === "ok" ? ante.actual_action : null;
  const who = driver ?? "Driver";
  const decision =
    taken && taken.pit_laps.length > 0
      ? `${who}: pit on lap ${taken.pit_laps[0]} for ${taken.compounds[0] ?? "an unnamed compound"}`
      : `${who}: pit call at lap ${decisionLap}`;
  const full = post?.status === "ok" && post.verdict && post.verdict !== "pending_hindsight" ? post : null;
  const code = full ? full.verdict : post?.status === "ok" ? post.verdict : ante?.status === "ok" ? ante.verdict : null;
  const anteJudged = !full && ante?.status === "ok" ? ante.ex_ante_judgement ?? null : null;
  const a = soundnessOf(full?.verdict, "ex_ante", anteJudged);
  const p = full ? soundnessOf(full.verdict, "ex_post") : post ? "pending" : "pending";
  let sentence: string;
  if (full) {
    sentence = `Judged at lap ${decisionLap}: ${ANTE_WORDS[a]}. With hindsight: ${POST_WORDS[p]}. So the model judges this ${VERDICT_WORDING[full.verdict!].toLowerCase()}.`;
  } else if (anteJudged) {
    sentence = `With what was known at the time, ${ANTE_SENTENCE[anteJudged]}. Hindsight: view the race at the flag to see whether it was good, unlucky, lucky or a mistake.`;
  } else if (ante?.status === "ok") {
    sentence = `Judged at lap ${decisionLap}: figures below. Hindsight is not in yet, so there is no verdict.`;
  } else {
    sentence = "Run the audit to see how the model judges this call.";
  }
  return {
    decision,
    sentence,
    anteLine: ANTE_WORDS[a],
    postLine: POST_WORDS[p],
    verdictWord: full ? VERDICT_WORDING[full.verdict!] : null,
    verdictCode: code ?? null,
  };
}

export interface SideBadge {
  text: string;
  tone: Soundness;
}

/** The badge heading one column: the model's judgement of the call as seen from that view. */
export function sideBadge(verdict: DecisionAuditResult["verdict"] | undefined, mode: Mode, available: boolean, ante?: AnteJudgement | null): SideBadge {
  if (!available) return { text: "No judgement yet", tone: "pending" };
  const s = soundnessOf(verdict, mode, ante);
  const text =
    s === "sound"
      ? mode === "ex_ante"
        ? "The model judges: looked sound at the time"
        : "The model judges: turned out fine"
      : s === "poor"
        ? mode === "ex_ante"
          ? "The model judges: looked poor at the time"
          : "The model judges: turned out poor"
        : s === "pending"
          ? "Pending: hindsight comes only at the flag"
          : "The model judges: too close to call";
  return { text, tone: s };
}

/** Column titles; every strategic column keeps its mode in its label (invariant 4). */
export function columnTitle(mode: Mode, viewLap: number): string {
  return mode === "ex_ante"
    ? `What was known at lap ${viewLap} (ex ante)`
    : `With hindsight, to lap ${viewLap} (ex post)`;
}

/** Why an audit is unavailable, in one line: the API's own reason, plus the lap rule when the view is too early. */
export function unavailableExplanation(reason: string | null, decisionLap: number, viewLap: number): string {
  const base = reason ?? "The backend gave no reason.";
  if (viewLap < decisionLap + 2) {
    return `${base} The pit stop only shows in the data two laps later: scrub to at least lap ${decisionLap + 2}.`;
  }
  return base;
}

/** Alternatives compared: the recommended action against the action taken, each with the response's evidence label. */
export function alternatives(side: AuditSide): { label: string; text: string; evidence: PanelAction["evidence"] }[] {
  return side.actions.map((a) => ({ label: a.label, text: a.text, evidence: a.evidence }));
}

/** Caveat lines for the collapsed section. */
export function caveatLines(side: AuditSide | null): string[] {
  if (!side) return [];
  return [
    ...side.caveats,
    side.backend ? `Backend: ${side.backend}.` : "",
    side.priorsDominant.length > 0 ? `Priors dominate: ${side.priorsDominant.join(", ")}.` : "",
    side.inventoryUnverified ? "Tyre-set inventory is unverified." : "",
  ].filter(Boolean);
}

// ---- how firm is the verdict? the verdict recomputed at each "clearly better" threshold (D07) ----

export interface ThresholdChip {
  /** The threshold key exactly as the API sends it (points, as a string). */
  threshold: string;
  verdict: VerdictCode;
  /** "<threshold> pts: <verdict wording>". */
  text: string;
  /** The API sends no label for a threshold; a threshold is a chosen input, so it is ASSUMED (glossary). */
  evidence: Evidence;
}

export interface ThresholdRow {
  chips: ThresholdChip[];
}

/** One chip per threshold verdict the API sent on this result, from the smallest threshold up. Pending values carry no
 * verdict yet and are left out; no threshold gives null, so the caller shows nothing. */
export function thresholdRow(result: DecisionAuditResult | null | undefined): ThresholdChip[] | null {
  const tv = result?.threshold_verdicts;
  if (!tv) return null;
  // Object keys put "1" and "2" before "0.5", so sort numerically: the chips read 0.5, 1, 2.
  const chips: ThresholdChip[] = Object.entries(tv)
    .filter(([, v]) => v && v !== "pending_hindsight")
    .sort(([a], [b]) => Number(a) - Number(b))
    .map(([threshold, verdict]) => ({
      threshold,
      verdict,
      text: `${threshold} pts: ${VERDICT_WORDING[verdict] ?? verdict}`,
      evidence: "ASSUMED" as const,
    }));
  return chips.length > 0 ? chips : null;
}

/** One plain sentence on the chips: firm when every threshold gives the same verdict, else marginal. */
export function thresholdSummary(rows: ThresholdChip[] | null | undefined): string | null {
  if (!rows || rows.length === 0) return null;
  const same = rows.every((r) => r.verdict === rows[0].verdict);
  return same
    ? "The same verdict at every threshold: the model's judgement is firm."
    : "The verdict changes with the threshold: treat it as marginal.";
}
