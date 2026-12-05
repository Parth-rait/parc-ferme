import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { COMPOUND_COLOUR, COMPOUND_OUTLINE, evidenceSummary, type Cell, type ChartSpec, type MatrixPanel } from "../charts";
import { buildCompareCharts, buildSectorChart, compareLapOptions, compareRequest, comparePanel, explainCut, explainQuestion, rowGroup, splitComparePanel, type Selection } from "../compare";
import { ApiError } from "../api";
import { askView } from "../ask";
import { driverColours, stateDriverCodes } from "../palette";
import { Collapsible, ColourChip, Glossary } from "../components/Help";
import { EvidenceTag, ModeTag, Panel } from "../components/Evidence";
import { ErrorBanner } from "../components/ErrorBanner";
import { PlotlyChart } from "../components/PlotlyChart";
import { RunStatus } from "../components/RunStatus";
import { useRun } from "../components/useRun";
import type { AskResult, CompareRequest, CompareResponse } from "../types";
import type { ModeProps } from "./types";
import "./modes.css";

type Pick = { driver: string; lap: number };

/** The agent's reply to "Explain this comparison": busy, an answer (or refusal), or an error. */
type Explain = { kind: "busy" } | { kind: "ask"; result: AskResult } | { kind: "error"; error: unknown };

export function CompareMode({ client, raceId, cutLap, state, pinned }: ModeProps) {
  const opts = useMemo(() => compareLapOptions(state), [state]);
  const colours = useMemo(() => driverColours(stateDriverCodes(state)), [state]);
  const [picks, setPicks] = useState<Pick[]>([]);
  const [explain, setExplain] = useState<Explain | null>(null);
  const explainSeq = useRef(0);
  const { run, error, busy, seconds, start, clearError } = useRun<CompareRequest, CompareResponse>(
    "compare",
    (body, signal) => client.compare(body, signal),
  );

  // defaults follow the options: the pinned driver (else the leader) and the next car, at the lap before the cut
  const defaults = useMemo<Pick[]>(() => {
    const order = [pinned, opts.leader, ...opts.drivers.map((d) => d.driver)].filter((d, i, a): d is string => !!d && a.indexOf(d) === i);
    return order
      .map((d) => opts.drivers.find((x) => x.driver === d))
      .filter((c): c is NonNullable<typeof c> => !!c)
      .slice(0, 2)
      .map((c) => ({ driver: c.driver, lap: c.laps.includes(cutLap - 1) ? cutLap - 1 : c.laps[c.laps.length - 1] }));
  }, [opts, pinned, cutLap]);

  // drop picks that the current cut no longer offers (the person moved the lap slider back)
  const effective: Pick[] = useMemo(() => {
    const kept = picks.filter((p) => opts.drivers.find((d) => d.driver === p.driver)?.laps.includes(p.lap));
    return kept.length >= 2 || picks.length > 0 ? kept : defaults;
  }, [picks, defaults, opts]);

  const set = (i: number, next: Partial<Pick>) => {
    const cur = effective.map((p) => ({ ...p }));
    const merged = { ...cur[i], ...next };
    const laps = opts.drivers.find((d) => d.driver === merged.driver)?.laps ?? [];
    if (!laps.includes(merged.lap)) merged.lap = laps[laps.length - 1] ?? merged.lap;
    cur[i] = merged;
    setPicks(cur);
  };
  const add = () => {
    const d = opts.drivers.find((x) => !effective.some((p) => p.driver === x.driver)) ?? opts.drivers[0];
    if (d) setPicks([...effective, { driver: d.driver, lap: d.laps.includes(cutLap - 1) ? cutLap - 1 : d.laps[d.laps.length - 1] }]);
  };
  const remove = (i: number) => setPicks(effective.filter((_, k) => k !== i));

  const req = compareRequest(raceId, opts, effective as Selection[]);
  const beyond = req.readsAt !== null && req.readsAt > cutLap;

  const go = () => {
    if (req.body) void start(req.body);
  };

  // an explanation belongs to the picks and the run it was asked about: a change clears it, and a late reply is dropped
  const selKey = JSON.stringify(effective);
  useEffect(() => {
    explainSeq.current += 1;
    setExplain(null);
  }, [selKey, run]);

  const explainRun = async () => {
    if (!run) return;
    const sels = run.body.selections;
    const question = explainQuestion(sels);
    const cut = explainCut(sels, opts.total);
    if (!question || cut === null) return;
    const seq = ++explainSeq.current;
    setExplain({ kind: "busy" });
    try {
      const r = await client.ask({ race_id: raceId, cut_lap: cut, question });
      if (seq === explainSeq.current) setExplain({ kind: "ask", result: r.data });
    } catch (e) {
      if (seq === explainSeq.current) setExplain({ kind: "error", error: e });
    }
  };

  return (
    <div className="mode mode-compare" data-testid="compare">
      <Panel title="Compare laps" testId="compare-form">
        {opts.reason ? (
          <div className="unavailable" data-testid="compare-reason">
            <strong>Not enough laps to compare.</strong> {opts.reason}
          </div>
        ) : (
          <>
            <p className="whatthisshows" data-testid="compare-what">
              <strong>What this shows.</strong> Put two to four laps side by side to see where one was quicker than another. You get each lap's time and its three
              sector times in a table and in one chart. Open &ldquo;More detail&rdquo; underneath for tyres, speeds and the traces along the lap.
            </p>
            <p className="small muted">
              Pick 2 to 4 laps (a driver and a lap each). Only laps up to the cut (lap {cutLap}) are offered.
              {opts.lastLapNote && <> {opts.lastLapNote}</>}
            </p>
            {effective.map((p, i) => {
              const laps = opts.drivers.find((d) => d.driver === p.driver)?.laps ?? [];
              return (
                <div className="pickrow" key={i}>
                  <ColourChip colour={colours[p.driver]} label={`${p.driver} colour`} />
                  <select value={p.driver} onChange={(e) => set(i, { driver: e.target.value })} aria-label={`Driver ${i + 1}`} data-testid={`pick-driver-${i}`}>
                    {opts.drivers.map((d) => (
                      <option key={d.driver} value={d.driver}>
                        {d.driver}
                      </option>
                    ))}
                  </select>
                  <select value={p.lap} onChange={(e) => set(i, { lap: Number(e.target.value) })} aria-label={`Lap ${i + 1}`} data-testid={`pick-lap-${i}`}>
                    {[...laps].reverse().map((n) => (
                      <option key={n} value={n}>
                        lap {n}
                      </option>
                    ))}
                  </select>
                  <button className="link" onClick={() => remove(i)} disabled={effective.length <= 2}>
                    remove
                  </button>
                </div>
              );
            })}
            <div className="row">
              <button onClick={add} disabled={effective.length >= 4} data-testid="pick-add">
                Add a lap
              </button>
              <button onClick={go} disabled={busy || !req.body} data-testid="compare-run" className="primary">
                Compare
              </button>
            </div>
            {req.problems.length > 0 && (
              <ul className="problems" data-testid="compare-problems">
                {req.problems.map((p) => (
                  <li key={p}>{p}</li>
                ))}
              </ul>
            )}
            {req.readsAt !== null && (
              <p className="small muted" data-testid="compare-reads-at">
                The API reads this compare at lap {req.readsAt} (the largest chosen lap plus one, D68)
                {beyond ? `, one lap past the dashboard cut: a rival's lap N has normally ended by the leader's end of lap N+1.` : "."}
              </p>
            )}
          </>
        )}
      </Panel>
      <RunStatus busy={busy} seconds={seconds} error={error} what="The comparison" onDismiss={clearError} />
      {!run && !busy && !opts.reason && (
        <p className="muted small" data-testid="compare-next">
          Next: choose the laps above and press Compare. The result appears here.
        </p>
      )}
      {run && (
        <CompareResult
          data={run.result.data}
          ms={run.result.ms}
          colours={colours}
          footer={<ExplainBlock explain={explain} onExplain={explainRun} />}
        />
      )}
      <Glossary />
    </div>
  );
}

function MatrixTable({ panel, colours, drivers, grouped = false }: { panel: MatrixPanel; colours: Record<string, string>; drivers: string[]; grouped?: boolean }) {
  let lastGroup = "";
  return (
    <table className={`plain matrix${grouped ? " matrix-grouped" : ""}`}>
      <thead>
        <tr>
          <th />
          {panel.columns.map((c, i) => (
            <th key={c.key}>
              <ColourChip colour={colours[drivers[i]]} /> {c.label}
              {c.tyre && (
                <div className="tyre-line" data-testid={`tyre-${c.key}`}>
                  <span
                    className="compound-chip"
                    style={{ background: COMPOUND_COLOUR[c.tyre.compound ?? ""] ?? "var(--grey)", borderColor: COMPOUND_OUTLINE }}
                    title={c.tyre.compound ?? "compound not given"}
                    aria-hidden="true"
                  />{" "}
                  {c.tyre.compoundText} {c.tyre.compoundCell && <EvidenceTag evidence={c.tyre.compoundCell.evidence} />}, {c.tyre.ageText}{" "}
                  {c.tyre.ageCell && <EvidenceTag evidence={c.tyre.ageCell.evidence} />}
                </div>
              )}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {panel.rows.map((r) => {
          const g = grouped ? rowGroup(r.label) : "";
          const head = grouped && g !== lastGroup;
          lastGroup = g;
          return [
            head ? (
              <tr key={`g-${g}`} className="grp">
                <th colSpan={panel.columns.length + 1}>{g}</th>
              </tr>
            ) : null,
          <tr key={r.label}>
            <td className="rowlabel">{r.label}</td>
            {r.cells.map((c: Cell | null, i) => (
              <td key={i} className="num" title={c?.caveat ?? undefined}>
                {c ? (
                  <>
                    {c.text} <EvidenceTag evidence={c.evidence} /> <ModeTag mode={c.mode} />
                  </>
                ) : (
                  <span className="muted">n/a</span>
                )}
              </td>
            ))}
          </tr>,
          ];
        })}
      </tbody>
    </table>
  );
}

function ChartBlock({ c, height = 280 }: { c: ChartSpec; height?: number }) {
  return (
    <Panel title={c.title} summary={{ evidence: c.evidence, modes: c.modes, caveats: c.caveats }} testId={`chart-${c.id}`}>
      {c.data.length === 0 ? <p className="muted small">No selection has a usable trace, so nothing is drawn.</p> : <PlotlyChart data={c.data} layout={c.layout} height={height} testId={`plot-${c.id}`} />}
    </Panel>
  );
}

const DETAIL_VIEWS = [
  { key: "table", label: "Tyres & speed traps" },
  { key: "speed", label: "Speed trace" },
  { key: "elapsed", label: "Elapsed time" },
  { key: "zones", label: "Time in zones" },
] as const;

/** One view of the detail at a time; switching only changes what is shown, nothing is re-requested. */
function CompareDetail(p: { detail: MatrixPanel; notes: string[]; charts: ChartSpec[]; colours: Record<string, string>; drivers: string[] }) {
  const [view, setView] = useState<(typeof DETAIL_VIEWS)[number]["key"]>("table");
  const chart = p.charts.find((c) => c.id === view);
  return (
    <div className="cmp-detail" data-testid="compare-detail">
      <div className="seg" role="tablist" aria-label="More detail view" data-testid="compare-detail-seg">
        {DETAIL_VIEWS.map((v) => (
          <button key={v.key} role="tab" aria-selected={view === v.key} className={view === v.key ? "on" : undefined} onClick={() => setView(v.key)} data-testid={`detail-${v.key}`}>
            {v.label}
          </button>
        ))}
      </div>
      {view === "table" ? (
        <Panel title="Tyres, speed traps and zones" summary={evidenceSummary(p.detail.rows)} note="Tyre age, distance and zone times are inferred, not measured." testId="compare-detail-table">
          <MatrixTable panel={p.detail} colours={p.colours} drivers={p.drivers} grouped />
          {p.notes.map((n) => (
            <p key={n} className="small muted">
              {n}
            </p>
          ))}
        </Panel>
      ) : (
        chart && <ChartBlock c={chart} />
      )}
    </div>
  );
}

/** The button under the table and the agent's reply. The agent explains; the numbers stay the API's. */
function ExplainBlock({ explain, onExplain }: { explain: Explain | null; onExplain: () => void }) {
  return (
    <div className="explain" data-testid="compare-explain-block">
      <button onClick={onExplain} disabled={explain?.kind === "busy"} data-testid="compare-explain">
        Explain this comparison
      </button>
      {explain?.kind === "busy" && <p className="small muted" data-testid="compare-explain-busy">Asking the agent&hellip;</p>}
      {explain?.kind === "ask" && <ExplainReply result={explain.result} />}
      {explain?.kind === "error" && <ExplainError error={explain.error} />}
    </div>
  );
}

function ExplainReply({ result }: { result: AskResult }) {
  const v = askView(result);
  const bad = v.status !== "ok";
  return (
    <Panel title="Agent reply" summary={evidenceSummary(result)} testId="compare-explain-result">
      {v.unavailableNote && <div className="unavailable" data-testid="compare-explain-unavailable">{v.unavailableNote}</div>}
      <div className={bad ? "unavailable" : undefined}>
        {v.badge && <span className="tag tag-missing" data-testid="compare-explain-badge">{v.badge}</span>}{" "}
        {v.text ? <span data-testid="compare-explain-text">{v.text}</span> : <span className="muted">No answer text.</span>}
        {v.hint && <div className="hint">{v.hint}</div>}
      </div>
      {v.figures.length > 0 && (
        <table className="plain" data-testid="compare-explain-figures">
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
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Panel>
  );
}

/** HTTP 503 UNAVAILABLE means the language model is not set up on the API: said plainly, not as a failure. */
function ExplainError({ error }: { error: unknown }) {
  if (error instanceof ApiError && error.status === 503 && error.code === "UNAVAILABLE") {
    return (
      <div className="unavailable" data-testid="compare-explain-notconfigured">
        The language model is not configured. The comparison above is unaffected.
      </div>
    );
  }
  return <ErrorBanner error={error} />;
}

function CompareResult({ data, ms, colours, footer }: { data: CompareResponse; ms: number; colours: Record<string, string>; footer?: ReactNode }) {
  const panel = useMemo(() => comparePanel(data), [data]);
  const { simple, detail } = useMemo(() => splitComparePanel(panel), [panel]);
  const sector = useMemo(() => buildSectorChart(data, colours), [data, colours]);
  const charts = useMemo(() => buildCompareCharts(data, colours), [data, colours]);
  const drivers = data.selections.map((s) => s.driver);
  return (
    <>
      <Panel
        title={`Lap time and sector times (compare read at lap ${data.cut_lap})`}
        summary={evidenceSummary(simple.rows)}
        note={`Backend ${data.backend_name}; ${Math.round(ms)} ms. Lap and sector times are measured. Nothing is computed in the browser.`}
        testId="compare-table"
      >
        <MatrixTable panel={simple} colours={colours} drivers={drivers} />
        {panel.fallbacks.length > 0 && (
          <div className="unavailable" data-testid="compare-fallbacks">
            {panel.fallbacks.map((f) => (
              <div key={f.label}>
                <strong>{f.label}</strong>: {f.reason}
              </div>
            ))}
          </div>
        )}
      </Panel>
      {footer}
      <ChartBlock c={sector} height={260} />
      <Collapsible title="More detail" hint="tyres, speed traps, zones, speed and elapsed-time traces" testId="compare-more">
        <CompareDetail detail={detail} notes={panel.notes} charts={charts} colours={colours} drivers={drivers} />
      </Collapsible>
    </>
  );
}
