import { useEffect, useState } from "react";
import type { ApiClient } from "../api";
import { ApiError } from "../api";
import { auditPanel, evidenceSummary, tableCells } from "../charts";
import type { AskResult, DecisionAuditResult, MetricsResponse } from "../types";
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
  entry: AuditorEntry | null;
  busy: boolean;
  pinned: string | null;
  decisionLap: number;
  /** The cut now shown in the curtain; an entry read at another cut is stale. */
  cutLap: number;
  raceId: string | null;
  question: string;
  onQuestion: (q: string) => void;
  onAsk: () => void;
  onJudge: () => void;
}

function quickPrompts(pinned: string | null, decisionLap: number): string[] {
  const who = pinned ?? "the leader";
  return [
    `Was ${who}'s pit call at lap ${decisionLap} a good one?`,
    `What would change if ${who} stopped later?`,
    `Why did the gap to the leader change?`,
  ];
}

export function AuditorPanel(p: AuditorProps) {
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
        <div className="chips">
          {quickPrompts(p.pinned, p.decisionLap).map((q) => (
            <button key={q} className="chip" onClick={() => p.onQuestion(q)}>
              {q}
            </button>
          ))}
        </div>
        <div className="row">
          <button onClick={p.onAsk} disabled={p.busy || p.question.trim() === ""} data-testid="ask">
            Ask
          </button>
          <button onClick={p.onJudge} disabled={p.busy || !p.pinned} data-testid="judge-auditor" title={p.pinned ? "" : "Pin a driver in the timing tower first"}>
            Judge pit call at lap {p.decisionLap}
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
  if (r.status === "unavailable") {
    return (
      <Panel title="Agent" testId="ask-result">
        <div className="unavailable">
          <strong>{r.code ?? "UNAVAILABLE"}</strong> {r.reason}
          {r.hint && <div className="hint">{r.hint}</div>}
        </div>
      </Panel>
    );
  }
  const text = typeof r.answer === "string" ? r.answer : null;
  return (
    <Panel title="Agent" summary={evidenceSummary(r)} testId="ask-result">
      {text ? <p>{text}</p> : <pre>{JSON.stringify(r, null, 2)}</pre>}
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
