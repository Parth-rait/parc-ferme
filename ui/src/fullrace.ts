// Full Race mode: the decision audit read at the cut (`ex_ante`) beside the same decision read with
// hindsight (`ex_post`). Pure functions; the verdict and every figure are the API's, worded as the
// model's judgement. Hindsight reads laps after the dashboard cut, so it is a separate, labelled call.

import {
  VERDICT_WORDING,
  actionText,
  auditPanel,
  type Panel,
  type PanelAction,
  type PanelRow,
} from "./charts";
import type { DecisionAuditRequest, DecisionAuditResult, Mode } from "./types";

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

export { actionText };

/** What the person should do next, in one plain sentence, from how far they have got. */
export function nextStep(pinned: string | null, anteDone: boolean, postDone: boolean): string {
  if (!pinned) return "Next: click a car in the timing tower to pin it. The audit is of that car's pit call.";
  if (!anteDone) return "Next: choose the lap the car pitted on (the decision lap), then press “Audit at the cut”.";
  if (!postDone) return "Next: press “Reveal hindsight” to see how the same call looks with hindsight.";
  return "Both views are in. Change the car or the decision lap to judge another call.";
}
