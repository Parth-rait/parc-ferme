import { useMemo, useRef, useState } from "react";
import type { ApiClient } from "../api";
import { askView } from "../ask";
import { evidenceSummary, rowCells, whatIfPanel } from "../charts";
import { CellTable } from "../components/CellTable";
import { ErrorBanner } from "../components/ErrorBanner";
import { EvidenceTag, ModeTag, Panel } from "../components/Evidence";
import { PlotlyChart } from "../components/PlotlyChart";
import { RunStatus } from "../components/RunStatus";
import { useRun } from "../components/useRun";
import type { AskResult, WhatIfRequest, WhatIfResult } from "../types";
import {
  ASK_HISTORY_LIMIT,
  COMPOUNDS,
  DEFAULT_RUNS,
  MAX_RUNS,
  MAX_STOPS,
  MIN_RUNS,
  MODEL_NOT_CONFIGURED,
  askPlaceholder,
  askRefusal,
  askRequestBody,
  askWhatIfView,
  buildWhatIfCharts,
  isModelNotConfigured,
  whatIfBounds,
  whatIfRequest,
} from "../whatif";
import type { ModeProps } from "./types";
import "./modes.css";

export function WhatIfMode({ client, raceId, cutLap, state, pinned }: ModeProps) {
  const total = Number(state.race_laps.figure.value);
  const bounds = whatIfBounds(cutLap, total);
  const [pitAuto, setPitAuto] = useState(true);
  const [pit, setPit] = useState<number | null>(null);
  const [compound, setCompound] = useState<string>("");
  const [stops, setStops] = useState<string>("");
  const [runs, setRuns] = useState<number>(DEFAULT_RUNS);
  const { run, error, busy, seconds, start, clearError } = useRun<WhatIfRequest, WhatIfResult>(
    "what-if",
    (body, signal) => client.whatIf(body, signal),
  );

  const pitLap = pitAuto ? null : Math.min(Math.max(pit ?? bounds.minPit, bounds.minPit), bounds.maxPit || bounds.minPit);
  const req = whatIfRequest(raceId, pinned, cutLap, total, {
    altPitLap: pitLap,
    compound: compound || null,
    stops: stops === "" ? null : Number(stops),
    nRuns: runs,
  });

  return (
    <div className="mode mode-whatif" data-testid="whatif">
      <AskWhatIf client={client} raceId={raceId} cutLap={cutLap} pinned={pinned} />
      <Panel title={`What-if for ${pinned ?? "no driver pinned"} at the cut after lap ${cutLap}`} testId="whatif-form">
        {!bounds.ok && (
          <div className="unavailable" data-testid="whatif-bounds">
            <strong>Out of range.</strong> {bounds.reason}
          </div>
        )}
        {!pinned && (
          <p className="muted small" data-testid="whatif-nopin">
            Pin a driver in the timing tower; the what-if is run for that driver.
          </p>
        )}
        <div className="form wi-grid">
          <label>
            Alternative stop lap{" "}
            <input type="checkbox" checked={pitAuto} onChange={(e) => setPitAuto(e.target.checked)} data-testid="pit-auto" /> model chooses
            <div className="row">
              <input
                type="range"
                min={bounds.minPit}
                max={bounds.maxPit}
                value={pitLap ?? bounds.minPit}
                disabled={pitAuto || !bounds.ok}
                onChange={(e) => setPit(Number(e.target.value))}
                data-testid="pit-slider"
              />
              <span className="lapnum">{pitAuto ? "automatic" : `lap ${pitLap}`}</span>
            </div>
          </label>
          <label>
            Compound{" "}
            <select value={compound} onChange={(e) => setCompound(e.target.value)} data-testid="compound-select">
              <option value="">model chooses</option>
              {COMPOUNDS.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          </label>
          <label>
            Further stops{" "}
            <select value={stops} onChange={(e) => setStops(e.target.value)} data-testid="stops-select">
              <option value="">model chooses</option>
              {Array.from({ length: MAX_STOPS + 1 }, (_, n) => (
                <option key={n} value={n}>
                  {n}
                </option>
              ))}
            </select>
          </label>
          <label>
            Runs ({MIN_RUNS} to {MAX_RUNS}){" "}
            <input type="number" min={MIN_RUNS} max={MAX_RUNS} value={runs} onChange={(e) => setRuns(Number(e.target.value))} data-testid="runs" />
          </label>
        </div>
        <div className="row wi-actions">
          <button onClick={() => req.body && void start(req.body)} disabled={busy || !req.body} data-testid="whatif-run" className="primary">
            Run what-if
          </button>
        </div>
        {req.problems.length > 0 && (
          <ul className="problems" data-testid="whatif-problems">
            {req.problems.map((p) => (
              <li key={p}>{p}</li>
            ))}
          </ul>
        )}
      </Panel>
      <RunStatus busy={busy} seconds={seconds} error={error} what="The what-if" onDismiss={clearError} />
      {run && <WhatIfResultView data={run.result.data} body={run.body} ms={run.result.ms} cutLap={cutLap} pinned={pinned} raceId={raceId} />}
    </div>
  );
}

/** One question and its answer (or error). Kept in component state only; nothing is stored. */
type AskTurn =
  | { id: number; question: string; cutLap: number; driver: string | null; kind: "ok"; result: AskResult }
  | { id: number; question: string; cutLap: number; driver: string | null; kind: "error"; error: unknown };

function AskWhatIf({ client, raceId, cutLap, pinned }: { client: ApiClient; raceId: string; cutLap: number; pinned: string | null }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [history, setHistory] = useState<AskTurn[]>([]);
  const nextId = useRef(1);

  const submit = async () => {
    const body = askRequestBody(raceId, cutLap, text, pinned);
    if (!body || busy) return;
    const turn = { id: nextId.current++, question: body.question, cutLap, driver: pinned };
    setBusy(true);
    setText("");
    try {
      const r = await client.ask(body);
      setHistory((h) => [...h, { ...turn, kind: "ok", result: r.data } as AskTurn].slice(-ASK_HISTORY_LIMIT));
    } catch (e) {
      setHistory((h) => [...h, { ...turn, kind: "error", error: e } as AskTurn].slice(-ASK_HISTORY_LIMIT));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Panel
      title="Ask a what-if question"
      note="The agent reads the question, runs the simulator for any number, and explains the result. Every figure carries its evidence label."
      testId="whatif-ask"
    >
      <div className="row">
        <input
          type="text"
          value={text}
          placeholder={askPlaceholder(cutLap, pinned)}
          aria-label="Ask a what-if question"
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault();
              void submit();
            }
          }}
          disabled={busy}
          data-testid="whatif-ask-input"
          style={{ flex: 1 }}
        />
        <button onClick={() => void submit()} disabled={busy || text.trim() === ""} data-testid="whatif-ask-button" className="primary">
          {busy ? "Asking..." : "Ask"}
        </button>
      </div>
      {busy && (
        <p className="muted small" role="status" data-testid="whatif-ask-loading">
          Asking the agent; a what-if can take a few seconds.
        </p>
      )}
      {history.length === 0 && !busy && <p className="muted small">Ask in plain words, for example the stop lap or compound of a driver. The sliders below do the same without the agent.</p>}
      <ol className="plain ask-history" data-testid="whatif-ask-history">
        {history.map((t) => (
          <li key={t.id} data-testid="whatif-ask-turn">
            <div className="small muted">
              You, at the cut after lap {t.cutLap}
              {t.driver ? ` for ${t.driver}` : ""}:
            </div>
            <div data-testid="whatif-ask-question">{t.question}</div>
            {t.kind === "error" ? <AskError error={t.error} /> : <AskReply result={t.result} />}
          </li>
        ))}
      </ol>
    </Panel>
  );
}

function AskError({ error }: { error: unknown }) {
  if (isModelNotConfigured(error)) {
    return (
      <div className="unavailable" data-testid="whatif-ask-unconfigured">
        <strong>{MODEL_NOT_CONFIGURED}</strong> The agent cannot answer until a language model is set up. The sliders below still run the what-if.
      </div>
    );
  }
  return <ErrorBanner error={error} />;
}

function AskReply({ result }: { result: AskResult }) {
  const refusal = askRefusal(result);
  if (refusal) {
    return (
      <div className="unavailable" data-testid="whatif-ask-refusal">
        <span className="tag tag-missing">{refusal.code}</span> {refusal.message}
        {refusal.hint && <div className="hint">{refusal.hint}</div>}
      </div>
    );
  }
  const v = askView(result);
  const wi = askWhatIfView(result);
  return (
    <div className="ask-reply" data-testid="whatif-ask-reply">
      {v.unavailableNote && <div className="unavailable" data-testid="whatif-ask-unavailable">{v.unavailableNote}</div>}
      <p data-testid="whatif-ask-answer">{v.text ?? "No answer text."}</p>
      {v.hint && <div className="hint">{v.hint}</div>}
      {wi.unlabelled > 0 && <div className="unavailable">{wi.unlabelled} figure(s) arrived without an evidence label.</div>}
      {wi.figures.length > 0 && (
        <table className="plain" data-testid="whatif-ask-figures">
          <tbody>
            {wi.figures.map((f, i) => (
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
      <details data-testid="whatif-ask-how">
        <summary>How this was answered</summary>
        <ul className="plain small">
          {v.how.route && <li>Route: {v.how.route}</li>}
          {v.how.latency && <li>Latency: {v.how.latency}</li>}
          {v.how.tools.map((t, i) => (
            <li key={i}>
              Tool {t.tool} {t.args} &middot; {t.status}
              {t.detail ? ` (${t.detail})` : ""}
            </li>
          ))}
        </ul>
      </details>
    </div>
  );
}

function WhatIfResultView(p: { data: WhatIfResult; body: WhatIfRequest; ms: number; cutLap: number; pinned: string | null; raceId: string }) {
  const panel = useMemo(() => whatIfPanel(p.data), [p.data]);
  const charts = useMemo(() => buildWhatIfCharts(p.data), [p.data]);
  const cells = useMemo(() => rowCells(panel.rows), [panel]);
  const stale = p.body.race_id !== p.raceId || p.body.cut_lap !== p.cutLap || p.body.driver !== p.pinned;
  return (
    <div className={stale ? "stale" : undefined} data-testid="whatif-result">
      {stale && (
        <p className="unavailable" data-testid="whatif-stale">
          This result was run for {p.body.driver} at the cut after lap {p.body.cut_lap}; the dashboard is now at another driver or cut. Run it again.
        </p>
      )}
      {panel.status === "unavailable" ? (
        <Panel title="What-if unavailable" summary={evidenceSummary({ caveats: p.data.caveats })} caveatsOpen testId="whatif-unavailable">
          <div className="unavailable big">
            <strong>Unavailable.</strong> {p.data.refusal ? `(${p.data.refusal}) ` : ""}
            {p.data.reason ?? "The backend gave no reason."}
          </div>
          <p className="small muted">
            Backend {panel.backend}, cut after lap {panel.cutLap}. This is an answer, not an error: nothing was simulated, so no figure is shown.
          </p>
        </Panel>
      ) : (
        <>
          <Panel
            title={`Result: ${p.body.driver}, ${p.body.n_runs} runs`}
            summary={{ ...evidenceSummary(p.data), caveats: [] }}
            note={`Backend ${panel.backend}, cut after lap ${panel.cutLap}; ${Math.round(p.ms)} ms. Every figure is MODELLED by the simulator that made the alternative; they are not measurements.`}
            testId="whatif-panel"
          >
            <div className={`verdict ${panel.distinguishable ? "verdict-good_call" : "verdict-too_close_to_call"}`} data-testid="whatif-badge">
              <EvidenceTag evidence="MODELLED" /> {panel.badge ?? "The model gave no distinguishability flag."}
            </div>
            <ul className="plain actions wi-actions-list">
              {panel.actions.map((a) => (
                <li key={a.label}>
                  <span>{a.label}</span> {a.text} <EvidenceTag evidence={a.evidence} />
                </li>
              ))}
            </ul>
            <CellTable cells={cells} testId="whatif-cells" />
            <div className="small" data-testid="whatif-priors">
              <strong>Priors.</strong>{" "}
              {panel.priorsDominant.length > 0 ? `Dominated by priors rather than this race's data: ${panel.priorsDominant.join(", ")}. ` : "No parameter is dominated by its prior. "}
              {panel.priorSources.length > 0 && <>Prior sources: {panel.priorSources.map((s) => `${s.name} (${s.source})`).join(", ")}. </>}
              <strong>Tyre-set inventory.</strong> {panel.inventoryUnverified ? "Unverified: the inventory is not public." : "No further stop is in either plan, so no inventory is assumed."}
            </div>
          </Panel>
          {charts.map((c) => (
            <Panel key={c.id} title={c.title} summary={{ evidence: c.evidence, modes: c.modes, caveats: c.caveats }} testId={`chart-${c.id}`}>
              <PlotlyChart data={c.data} layout={c.layout} height={260} testId={`plot-${c.id}`} />
            </Panel>
          ))}
          <Panel title="Caveats" testId="whatif-caveats">
            <ul className="small">
              {panel.caveats.map((c) => (
                <li key={c}>{c}</li>
              ))}
            </ul>
          </Panel>
        </>
      )}
    </div>
  );
}

