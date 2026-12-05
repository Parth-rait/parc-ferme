import { useEffect, useRef, useState } from "react";
import type { ApiClient } from "../api";
import { ApiError } from "../api";
import { askView } from "../ask";
import { auditorSuggestions, decisionNoun } from "../auditor";
import { auditPanel, evidenceSummary, tableCells } from "../charts";
import type { AskResult, DecisionAuditResult, MetricsResponse, RaceState } from "../types";
import { ErrorBanner } from "./ErrorBanner";
import { RunStatus } from "./RunStatus";
import { EvidenceTag, ModeTag, Panel } from "./Evidence";
import { AskEvidence } from "./AskEvidence";
import type { ReadKey } from "../stale";
import { lapTag, sendsOnKey } from "../thread";

/** One thread item: the question (or judged decision) and the response, kept by the App. */
export type AuditorEntry = { id: number; label: string } & (
  | { kind: "audit"; result: DecisionAuditResult; raw: unknown; ms: number; endpoint: string; read: ReadKey }
  | { kind: "ask"; result: AskResult; raw: unknown; ms: number; endpoint: string; read: ReadKey }
  | { kind: "error"; error: unknown; endpoint: string; ms: number | null; read: ReadKey }
);

export interface AuditorProps {
  client: ApiClient;
  /** The race state at the cut: the suggested questions are read from it. */
  state: RaceState | null;
  /** The conversation, oldest first. */
  entries: AuditorEntry[];
  /** The label of the request in flight, shown as a placeholder at the bottom. */
  pendingLabel: string | null;
  busy: boolean;
  /** The request in flight, if any: drives the status row and the button labels. */
  running: "ask" | "judge" | null;
  pinned: string | null;
  decisionLap: number;
  raceId: string | null;
  question: string;
  onQuestion: (q: string) => void;
  onDecisionLap: (n: number) => void;
  onAsk: () => void;
  onJudge: () => void;
}

export function AuditorPanel(p: AuditorProps) {
  const suggestions = p.state ? auditorSuggestions(p.state, p.pinned) : { questions: [] };
  const [showSuggestions, setShowSuggestions] = useState(false);
  const answered = p.entries.length > 0;
  const seconds = useRunSeconds(p.running !== null);
  const endRef = useRef<HTMLDivElement | null>(null);
  useEffect(() => {
    endRef.current?.scrollIntoView?.({ block: "end" });
  }, [p.entries.length, p.pendingLabel]);
  const canAsk = !p.busy && p.question.trim() !== "";
  return (
    <aside className="auditor" data-testid="auditor">
      <div className="thread-area">
        {p.entries.length === 0 && !p.pendingLabel && (
          <p className="muted small" data-testid="empty-state">Ask me about the FIA regulations or this race. I answer from the rules and from what was known at this lap.</p>
        )}
        <ol className="thread plain" data-testid="thread">
          {p.entries.map((e) => (
            <li key={e.id} className="thread-entry" data-testid="thread-entry">
              <p className="thread-q">{e.label}</p>
              <p className="thread-tag muted small" data-testid="thread-tag">{lapTag(e.read)}</p>
              <Result entry={e} />
              <UnderTheHood client={p.client} entry={e} />
            </li>
          ))}
          {p.pendingLabel && (
            <li className="thread-entry pending-entry" data-testid="thread-pending" aria-busy="true">
              <p className="thread-q">{p.pendingLabel}</p>
            </li>
          )}
        </ol>
        <div ref={endRef} />
      </div>
      <div className="composer">
        {suggestions.questions.length > 0 && (answered ? (
          <button className="link-button small" onClick={() => setShowSuggestions((o) => !o)} aria-expanded={showSuggestions} data-testid="suggestions-toggle">
            {showSuggestions ? "Hide suggestions" : "Suggestions"}
          </button>
        ) : null)}
        {suggestions.questions.length > 0 && (!answered || showSuggestions) && (
          <div className="chips" data-testid="suggestions">
            {suggestions.questions.map((q) => (
              <button key={q.text} className="chip" onClick={() => p.onQuestion(q.text)}>
                {q.text}
              </button>
            ))}
          </div>
        )}
        <textarea
          value={p.question}
          onChange={(e) => p.onQuestion(e.target.value)}
          onKeyDown={(e) => {
            if (sendsOnKey({ key: e.key, shiftKey: e.shiftKey, isComposing: e.nativeEvent.isComposing })) {
              e.preventDefault();
              if (canAsk) p.onAsk();
            }
          }}
          placeholder="Ask about the rules or this race…"
          rows={3}
          data-testid="question"
        />
        <div className="row">
          <button onClick={p.onAsk} disabled={!canAsk} data-testid="ask">
            {p.running === "ask" ? "Asking…" : "Ask"}
          </button>
          <button className="secondary" onClick={p.onJudge} disabled={p.busy || !p.pinned} data-testid="judge-auditor" title={p.pinned ? "" : "Pin a driver in the timing tower first"}>
            Judge {p.state ? decisionNoun(p.state, p.pinned, p.decisionLap) : "pit call"} at lap {p.decisionLap}
          </button>
        </div>
        {p.running && (
          <div className="auditor-run">
            <span className="spinner" aria-hidden="true" />
            <RunStatus busy seconds={seconds} error={null} what={p.running === "ask" ? "The agent" : "The audit"} onDismiss={() => {}} />
          </div>
        )}
      </div>
    </aside>
  );
}

/** Whole seconds since a request started; resets each time a new one starts. */
function useRunSeconds(active: boolean): number {
  const [seconds, setSeconds] = useState(0);
  useEffect(() => {
    if (!active) {
      setSeconds(0);
      return;
    }
    const t0 = Date.now();
    setSeconds(0);
    const id = setInterval(() => setSeconds(Math.floor((Date.now() - t0) / 1000)), 1000);
    return () => clearInterval(id);
  }, [active]);
  return seconds;
}

function Result({ entry: e }: { entry: AuditorEntry }) {
  return (
    <div data-testid="auditor-entry">
      {e.kind === "error" ? <ErrorBanner error={e.error} /> : e.kind === "ask" ? <AskResultView r={e.result} /> : <AuditResultView r={e.result} />}
    </div>
  );
}

function AskResultView({ r }: { r: AskResult }) {
  const v = askView(r);
  const bad = v.status !== "ok";
  return (
    <Panel title="Agent" testId="ask-result">
      <div className={bad ? "unavailable" : undefined} data-testid={v.status === "unavailable" ? "ask-unavailable" : undefined}>
        {v.badge && <span className="tag tag-missing" data-testid="ask-badge">{v.badge}</span>}{" "}
        {v.text ? <span className="ask-verdict" data-testid="ask-text">{v.text}</span> : <span className="muted">No answer text.</span>}
        {v.text && v.figures.some((f) => f.evidence === "MODELLED") && <ModelledTag />}
        {v.hint && <div className="hint">{v.hint}</div>}
      </div>
      <AskEvidence v={v} prefix="ask" />
    </Panel>
  );
}

/** A visible "Modelled" tag (the MODELLED evidence colour), shown outside any disclosure. */
function ModelledTag() {
  return (
    <span className="tag tag-MODELLED" data-testid="modelled-tag" title="At least one figure in this answer is modelled by the simulator">
      Modelled
    </span>
  );
}

function AuditResultView({ r }: { r: DecisionAuditResult }) {
  const panel = auditPanel(r);
  const cells = tableCells(panel);
  const modelled = panel.status !== "unavailable" && (panel.actions.some((a) => a.evidence === "MODELLED") || cells.some((c) => c.evidence === "MODELLED"));
  return (
    <Panel
      title={`Decision audit: ${r.driver}, lap ${r.decision_lap}`}
      summary={evidenceSummary(r)}
      caveatsOpen
      note={`Read at the cut after lap ${r.cut_lap}, backend ${r.backend_name}. The verdict is the model's judgement, scored by the simulator that made the recommendation.`}
      testId="audit-result"
    >
      {panel.status === "unavailable" ? (
        <div className="unavailable" data-testid="audit-unavailable">
          <strong>Unavailable</strong> {r.refusal ? `(${r.refusal}) ` : ""}
          {r.reason}
        </div>
      ) : (
        <>
          <div className={`verdict verdict-${panel.verdictCode}`} data-testid="verdict">
            Model's judgement: <strong>{panel.verdict}</strong> {modelled && <ModelledTag />}
            {panel.verdictNote && <p className="small muted" data-testid="verdict-note">{panel.verdictNote}</p>}
          </div>
          <ul className="plain actions">
            {panel.actions.map((a) => (
              <li key={a.label}>
                <span>{a.label}</span> {a.text} <EvidenceTag evidence={a.evidence} />
              </li>
            ))}
          </ul>
          {cells.length > 0 && (
            <details className="ask-evidence" data-testid="audit-evidence">
              <summary>Evidence: {cells.length} {cells.length === 1 ? "figure" : "figures"}</summary>
              <table className="plain">
                <tbody>
                  {cells.map((c) => (
                    <tr key={c.key} title={c.caveat ?? undefined}>
                      <td>{c.label}</td>
                      <td>{c.text}</td>
                      <td>
                        <EvidenceTag evidence={c.evidence} />
                        <ModeTag mode={c.mode} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </details>
          )}
        </>
      )}
    </Panel>
  );
}

function UnderTheHood({ client, entry }: { client: ApiClient; entry: AuditorEntry }) {
  const [open, setOpen] = useState(false);
  const [metrics, setMetrics] = useState<MetricsResponse | null>(null);
  const [metricsError, setMetricsError] = useState<string | null>(null);
  useEffect(() => {
    if (!open) return;
    client
      .getMetrics()
      .then((m) => {
        setMetrics(m.data);
        setMetricsError(null);
      })
      .catch((e) => setMetricsError(e instanceof ApiError ? `${e.code}: ${e.message}` : String(e)));
  }, [open, client, entry]);
  const raw = entry.kind === "error" ? entry.error instanceof ApiError ? { code: entry.error.code, message: entry.error.message, hint: entry.error.hint, status: entry.error.status } : String(entry.error) : entry.raw;
  const ep = metrics?.endpoints[entry.endpoint];
  return (
    <details className="hood" open={open} onToggle={(e) => setOpen((e.target as HTMLDetailsElement).open)} data-testid="hood">
      <summary>Under the hood</summary>
      <p className="small">
        {entry.endpoint} &middot; latency {entry.ms === null ? "n/a" : `${entry.ms.toFixed(0)} ms`}
        {ep && <> &middot; server p95 {ep.p95_ms} ms over {ep.count} calls</>}
        {metrics && <> &middot; cost {metrics.cost_usd} USD</>}
        {metricsError && <> &middot; metrics: {metricsError}</>}
      </p>
      <pre data-testid="raw-json">{JSON.stringify(raw, null, 2)}</pre>
    </details>
  );
}
