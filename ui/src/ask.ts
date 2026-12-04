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
  /** Plain line when the model was unavailable. */
  unavailableNote: string | null;
  figures: AskFigureView[];
  citations: string[];
  how: {
    route: string | null;
    tools: AskToolCallView[];
    policyLog: string[];
    latency: string | null;
    cost: string | null;
  };
}

export const UNAVAILABLE_NOTE = "The model was unavailable; no recommendation is given.";

type Rec = Record<string, unknown>;
const isRec = (x: unknown): x is Rec => typeof x === "object" && x !== null && !Array.isArray(x);
const str = (x: unknown): string | null => (typeof x === "string" && x !== "" ? x : null);
const asText = (x: unknown): string | null => (typeof x === "string" || typeof x === "number" ? String(x) : null);

function figure(f: unknown): AskFigureView | null {
  if (!isRec(f)) return null;
  const value = asText(f.value);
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

export function askView(r: Record<string, unknown>): AskView {
  const status = typeof r.status === "string" ? r.status : "unknown";
  const answer = str(r.answer);
  const reason = str(r.reason);
  const refusal = str(r.refusal);
  const code = str(r.code) ?? (isRec(r.refusal) ? str(r.refusal.code) : refusal);
  // ok and unavailable show the answer; the others show the reason (answer as a fallback).
  const text = status === "ok" || status === "unavailable" ? answer ?? reason : reason ?? answer;
  const lat = asText(r.latency_ms);
  const cost = asText(r.cost_usd);
  return {
    status,
    badge: status === "ok" ? null : code,
    text,
    hint: str(r.hint),
    unavailableNote: status === "unavailable" ? UNAVAILABLE_NOTE : null,
    figures: list(r.figures, figure),
    citations: list(r.citations, citation),
    how: {
      route: str(r.route),
      tools: list(r.tool_trace, toolCall),
      policyLog: list(r.policy_log, (l) => (typeof l === "string" ? l : null)),
      latency: lat === null ? null : `${lat} ms`,
      cost: cost === null ? null : `${cost} USD`,
    },
  };
}
