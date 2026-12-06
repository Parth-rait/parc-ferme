import type { Evidence, Mode } from "./types";

/**
 * Pure view model for the Ask panel. The UI computes no numbers: every value, latency and
 * cost is the API's own, turned into text with String() and nothing else.
 */

export interface AskFigureView {
  label: string;
  value: string;
  unit: string;
  evidence: Evidence | undefined;
  mode: Mode | undefined;
  source: string | null;
  caveat: string | null;
}

export interface AskToolCallView {
  tool: string;
  args: string;
  status: string;
  detail: string | null;
}

export interface AskView {
  status: string;
  /** Refusal / error code shown as a badge, or null. */
  badge: string | null;
  /** The main text: the answer, or reason for invalid/refused/clarification. */
  text: string | null;
  hint: string | null;
  figures: AskFigureView[];
  citations: string[];
  /** What stands behind the answer, written by the API's code: notes, evidence labels, modes, the caveat. */
  evidenceNotes: string[];
  /** The one line on the closed evidence disclosure, e.g. "Evidence: 7 figures". */
  evidenceSummary: string;
  how: {
    route: string | null;
    tools: AskToolCallView[];
    policyLog: string[];
    latency: string | null;
    cost: string | null;
  };
}

/** Shown once when the model did not answer and the API sent no text of its own. */
export const UNAVAILABLE_TEXT = "The answer could not be written right now. Try again in a moment.";

type Rec = Record<string, unknown>;
const isRec = (x: unknown): x is Rec => typeof x === "object" && x !== null && !Array.isArray(x);
const str = (x: unknown): string | null => (typeof x === "string" && x !== "" ? x : null);
const asText = (x: unknown): string | null => (typeof x === "string" || typeof x === "number" ? String(x) : null);

/** A figure's value for display: a number shows at most three decimals, as the API's own figures do
 * elsewhere (display only: the value sent and stored is never changed). A string is shown as it came. */
export function displayValue(v: unknown): string | null {
  if (typeof v !== "number") return asText(v);
  if (!Number.isFinite(v) || Number.isInteger(v)) return String(v);
  const rounded = Number(v.toFixed(3));
  return String(rounded === 0 ? Number(v.toPrecision(2)) : rounded);
}

function figure(f: unknown): AskFigureView | null {
  if (!isRec(f)) return null;
  const value = displayValue(f.value);
  return {
    label: str(f.label) ?? "",
    value: value ?? "",
    unit: str(f.unit) ?? "",
    evidence: str(f.evidence) as Evidence | undefined ?? undefined,
    mode: str(f.mode) as Mode | undefined ?? undefined,
    source: str(f.source),
    caveat: str(f.caveat),
  };
}

function citation(c: unknown): string | null {
  if (typeof c === "string") return c || null;
  if (!isRec(c)) return null;
  const parts = ["id", "doc", "document", "article", "section", "title", "ref", "source", "quote", "text"]
    .map((k) => asText(c[k]))
    .filter((x): x is string => x !== null);
  return parts.length ? parts.join(" - ") : JSON.stringify(c);
}

function toolCall(t: unknown): AskToolCallView | null {
  if (!isRec(t)) return null;
  const detail = str(t.error) ?? (t.payload_chars !== undefined && t.payload_chars !== null ? `${String(t.payload_chars)} characters returned` : null);
  return {
    tool: str(t.tool) ?? "",
    args: t.args === undefined ? "" : JSON.stringify(t.args),
    status: str(t.status) ?? "",
    detail,
  };
}

const list = <T,>(x: unknown, f: (i: unknown) => T | null): T[] =>
  Array.isArray(x) ? x.map(f).filter((i): i is T => i !== null) : [];

/** "Evidence: 7 figures", or what there is when there are no figures. */
function evidenceLine(figures: number, citations: number, notes: number): string {
  const part = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;
  const parts = [
    figures > 0 ? part(figures, "figure", "figures") : null,
    citations > 0 ? part(citations, "citation", "citations") : null,
    figures === 0 && citations === 0 && notes > 0 ? part(notes, "note", "notes") : null,
  ].filter((x): x is string => x !== null);
  return parts.length ? `Evidence: ${parts.join(", ")}` : "How this was answered";
}

export function askView(r: Record<string, unknown>): AskView {
  const status = typeof r.status === "string" ? r.status : "unknown";
  const answer = str(r.answer);
  const reason = str(r.reason);
  const refusal = str(r.refusal);
  const code = str(r.code) ?? (isRec(r.refusal) ? str(r.refusal.code) : refusal);
  // An outage (unavailable, no refusal code) is one plain sentence: the API's answer, else a fixed line. The raw
  // code stays in "Under the hood", and the reason is not repeated beside it.
  const outage = status === "unavailable" && refusal === null;
  // ok and unavailable show the answer; the others show the reason (answer as a fallback).
  const text = outage ? answer ?? UNAVAILABLE_TEXT : status === "ok" || status === "unavailable" ? answer ?? reason : reason ?? answer;
  const lat = asText(r.latency_ms);
  const cost = asText(r.cost_usd);
  const figures = list(r.figures, figure);
  const evidenceNotes = list(r.evidence_notes, str);
  const citations = list(r.citations, citation);
  return {
    status,
    badge: status === "ok" || outage ? null : code,
    text,
    hint: str(r.hint),
    figures,
    citations,
    evidenceNotes,
    evidenceSummary: evidenceLine(figures.length, citations.length, evidenceNotes.length),
    how: {
      route: str(r.route),
      tools: list(r.tool_trace, toolCall),
      policyLog: list(r.policy_log, (l) => (typeof l === "string" ? l : null)),
      latency: lat === null ? null : `${lat} ms`,
      cost: cost === null ? null : `${cost} USD`,
    },
  };
}
