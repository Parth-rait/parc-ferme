import { useEffect, useState } from "react";
import type { ApiClient } from "../api";
import { ApiError } from "../api";
import { askView } from "../ask";
import { auditorSuggestions, decisionNoun } from "../auditor";
import { auditPanel, evidenceSummary, tableCells } from "../charts";
import type { AskResult, DecisionAuditResult, MetricsResponse, RaceState } from "../types";
import { ErrorBanner } from "./ErrorBanner";
import { EvidenceTag, ModeTag, Panel } from "./Evidence";
import { isStale, type ReadKey } from "../stale";

/** The last auditor response, kept by the App so the tower buttons can fill it. */
export type AuditorEntry =
  | { kind: "audit"; result: DecisionAuditResult; raw: unknown; ms: number; endpoint: string; read: ReadKey }
  | { kind: "ask"; result: AskResult; raw: unknown; ms: number; endpoint: string; read: ReadKey }
  | { kind: "error"; error: unknown; endpoint: string; ms: number | null; read: ReadKey };

export interface AuditorProps {
  client: ApiClient;
  /** The race state at the cut: the suggested questions are read from it. */
  state: RaceState | null;
  entry: AuditorEntry | null;
  busy: boolean;
  pinned: string | null;
  decisionLap: number;
  /** The cut now shown in the curtain; an entry read at another cut is stale. */
  cutLap: number;
  raceId: string | null;
  question: string;
  onQuestion: (q: string) => void;
  onDecisionLap: (n: number) => void;
  onAsk: () => void;
  onJudge: () => void;
}

export function AuditorPanel(p: AuditorProps) {
  const suggestions = p.state ? auditorSuggestions(p.state, p.pinned) : { questions: [], note: null };
  return (
    <aside className="auditor" data-testid="auditor">
      <Panel title="Auditor">
        <textarea
          value={p.question}
          onChange={(e) => p.onQuestion(e.target.value)}
          placeholder="Ask a question about this race at the cut"
          rows={3}
          data-testid="question"
        />
        <div className="chips" data-testid="suggestions">
          {suggestions.questions.map((q) => (
            <button
              key={q.text}
              className="chip"
              onClick={() => {
                if (q.decisionLap !== undefined) p.onDecisionLap(q.decisionLap);
                p.onQuestion(q.text);
              }}
            >
              {q.text}
            </button>
          ))}
        </div>
        {suggestions.note && (
          <p className="muted small" data-testid="suggestions-note">
            {suggestions.note}
          </p>
        )}
        <div className="row">
          <button onClick={p.onAsk} disabled={p.busy || p.question.trim() === ""} data-testid="ask">
            Ask
          </button>
          <button onClick={p.onJudge} disabled={p.busy || !p.pinned} data-testid="judge-auditor" title={p.pinned ? "" : "Pin a driver in the timing tower first"}>
            Judge {p.state ? decisionNoun(p.state, p.pinned, p.decisionLap) : "pit call"} at lap {p.decisionLap}
          </button>
        </div>
      </Panel>
      {p.entry ? <Result {...p} entry={p.entry} /> : <p className="muted small">Nothing asked yet. To judge a pit call: pick a car in the tower, choose the pit lap, press Judge. A verdict is the model's judgement, not a fact.</p>}
      {p.entry && <UnderTheHood client={p.client} entry={p.entry} />}
    </aside>
  );
}

function Result(p: AuditorProps & { entry: AuditorEntry }) {
  const e = p.entry;
  const stale = isStale(e.read, { raceId: p.raceId ?? "", cut: p.cutLap, driver: p.pinned, decisionLap: p.decisionLap });
  return (
    <div className={stale ? "stale" : undefined} data-testid="auditor-entry">
      {stale && (
        <p className="unavailable" data-testid="auditor-stale">
          This result was read at the cut after lap {e.read.cut}; the dashboard is now at another cut, driver or decision lap. Run it again.
        </p>
      )}
      {e.kind === "error" ? <ErrorBanner error={e.error} /> : e.kind === "ask" ? <AskResultView r={e.result} /> : <AuditResultView r={e.result} />}
    </div>
  );
}

function AskResultView({ r }: { r: AskResult }) {
  const v = askView(r);
  const bad = v.status !== "ok";
  return (
    <Panel title="Agent" summary={evidenceSummary(r)} testId="ask-result">
      {v.unavailableNote && <div className="unavailable" data-testid="ask-unavailable">{v.unavailableNote}</div>}
      <div className={bad ? "unavailable" : undefined}>
        {v.badge && <span className="tag tag-missing" data-testid="ask-badge">{v.badge}</span>}{" "}
        {v.text ? <span data-testid="ask-text">{v.text}</span> : <span className="muted">No answer text.</span>}
        {v.hint && <div className="hint">{v.hint}</div>}
      </div>
      {v.figures.length > 0 && (
        <table className="plain" data-testid="ask-figures">
          <tbody>
            {v.figures.map((f, i) => (
              <tr key={i} title={f.caveat ?? undefined}>
                <td>{f.label}</td>
                <td>
                  {f.value} {f.unit}
                </td>
                <td>
                  <EvidenceTag evidence={f.evidence} />
                  <ModeTag mode={f.mode} />
                  {f.caveat && <div className="muted small">{f.caveat}</div>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {v.citations.length > 0 && (
        <ul className="plain small" data-testid="ask-citations">
          {v.citations.map((c, i) => (
            <li key={i}>{c}</li>
          ))}
        </ul>
      )}
      <details data-testid="ask-how">
        <summary>How this was answered</summary>
        <ul className="plain small">
          {v.how.route && <li>Route: {v.how.route}</li>}
          {v.how.latency && <li>Latency: {v.how.latency}</li>}
          {v.how.cost && <li>Cost: {v.how.cost}</li>}
          {v.how.tools.map((t, i) => (
            <li key={i}>
              Tool {t.tool} {t.args} &middot; {t.status}
              {t.detail ? ` (${t.detail})` : ""}
            </li>
          ))}
          {v.how.policyLog.map((l, i) => (
            <li key={`p${i}`}>Policy: {l}</li>
          ))}
        </ul>
      </details>
    </Panel>
  );
}

function AuditResultView({ r }: { r: DecisionAuditResult }) {
  const panel = auditPanel(r);
  const cells = tableCells(panel);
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
            Model's judgement: <strong>{panel.verdict}</strong>
          </div>
          <ul className="plain actions">
            {panel.actions.map((a) => (
              <li key={a.label}>
                <span>{a.label}</span> {a.text} <EvidenceTag evidence={a.evidence} />
              </li>
            ))}
          </ul>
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
