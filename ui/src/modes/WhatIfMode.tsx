import { useMemo, useState } from "react";
import { evidenceSummary, rowCells, whatIfPanel } from "../charts";
import { CellTable } from "../components/CellTable";
import { EvidenceTag, Panel } from "../components/Evidence";
import { PlotlyChart } from "../components/PlotlyChart";
import { RunStatus } from "../components/RunStatus";
import { useRun } from "../components/useRun";
import type { WhatIfRequest, WhatIfResult } from "../types";
import { COMPOUNDS, DEFAULT_RUNS, MAX_RUNS, MAX_STOPS, MIN_RUNS, buildWhatIfCharts, whatIfBounds, whatIfRequest } from "../whatif";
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

