import { useMemo } from "react";
import { decisionNoun } from "../auditor";
import { QUALI_COLUMNS, RACE_COLUMNS, evidenceSummary, towerRows } from "../charts";
import type { RaceState } from "../types";
import { driverColours, stateDriverCodes } from "../palette";
import { ColourChip } from "./Help";
import { EvidenceTag, ModeTag } from "./Evidence";

export interface TowerProps {
  state: RaceState;
  pinned: string | null;
  onPin: (driver: string | null) => void;
  /** The decision lap the pit-call judgement would be asked about. */
  decisionLap: number;
  onDecisionLap: (n: number) => void;
  onJudge: () => void;
  onWhatIf: () => void;
  onAsk: () => void;
  busy: boolean;
  /** Collapsed by default: Pos, car and Gap only. Expanded: every column with its evidence and mode tags. */
  open: boolean;
  onToggle: () => void;
}

/** The timing tower, pinned left on black glass. */
export function TimingTower(p: TowerProps) {
  const rows = towerRows(p.state);
  const colours = useMemo(() => driverColours(stateDriverCodes(p.state)), [p.state]);
  const quali = p.state.timing_tower.kind === "qualifying_classification";
  const all = quali ? QUALI_COLUMNS : RACE_COLUMNS;
  const columns = p.open ? all : all.slice(0, 2);
  // the evidence tag of a column is the one its cells carry
  const colEvidence = (key: string) => rows.flatMap((r) => r.cells).find((c) => c.key === key);
  const cut = p.state.cut_lap;
  const summary = evidenceSummary(p.state.timing_tower);
  return (
    <aside className="tower-dock glass" data-testid="tower" data-open={p.open} aria-label="Timing tower">
      <div className="tw-head">
        <span className="tw-title">Timing tower</span>
        <button className="cap small" onClick={p.onToggle} aria-expanded={p.open} data-testid="tower-toggle" title={p.open ? "Collapse to Pos, car and Gap" : "Expand to all fields"}>
          {p.open ? "Collapse" : "Expand"}
        </button>
      </div>
      {p.open && (
        <div className="tw-sub">
          {summary.evidence.map((e) => (
            <EvidenceTag key={e} evidence={e} />
          ))}
          {summary.modes.map((m) => (
            <ModeTag key={m} mode={m} />
          ))}
        </div>
      )}
      <div className="tw-scroll">
        <table className="tower">
          <thead>
            <tr>
              <th className="l" title="The car's three-letter code and its colour on the map and charts. Click a row to pin the car.">
                Car
              </th>
              {columns.map((c) => {
                const sample = colEvidence(c.key);
                return (
                  <th key={c.key} title={c.help}>
                    {c.header}
                    {p.open && (
                      <div className="th-tags">
                        <EvidenceTag evidence={sample?.evidence} />
                        <ModeTag mode={sample?.mode} />
                      </div>
                    )}
                  </th>
                );
              })}
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr
                key={r.driver}
                className={`${r.driver === p.pinned ? "pinned" : ""} ${r.status === "retired" ? "retired" : ""}`}
                onClick={() => p.onPin(r.driver === p.pinned ? null : r.driver)}
                data-testid={`tower-${r.driver}`}
              >
                <td className="code l">
                  <ColourChip colour={colours[r.driver]} label={`${r.driver} colour`} /> {r.driver}
                </td>
                {r.kind === "not_yet_timed" ? (
                  <td colSpan={columns.length} className="muted">
                    {r.text}
                  </td>
                ) : (
                  r.cells.slice(0, columns.length).map((c) => (
                    <td key={c.key} title={`${c.label}\n${c.evidence ?? "UNLABELLED"} · ${c.mode ?? ""}${c.caveat ? `\n${c.caveat}` : ""}`}>
                      {c.text}
                    </td>
                  ))
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {p.open && (
        <div className="tw-note">
          {p.state.timing_tower.label}
          {summary.caveats.length > 0 && (
            <details>
              <summary>Caveats ({summary.caveats.length})</summary>
              <ul>
                {summary.caveats.map((c) => (
                  <li key={c}>{c}</li>
                ))}
              </ul>
            </details>
          )}
        </div>
      )}
      {p.pinned ? (
        <div className="pinbox" data-testid="pinbox">
          <strong>{p.pinned}</strong> pinned
          <div className="pin-actions">
            <label className="decision">
              decision at lap{" "}
              <input
                type="number"
                min={1}
                max={Math.max(1, cut)}
                value={p.decisionLap}
                onChange={(e) => p.onDecisionLap(Number(e.target.value))}
                data-testid="decision-lap"
              />
            </label>
            <button
              onClick={p.onJudge}
              disabled={p.busy || cut < 1}
              data-testid="judge"
              title={
                cut < 1
                  ? "The race has not started."
                  : "Audits this driver's pit call at the lap shown; the audit needs the decision lap plus two laps visible."
              }
            >
              Judge {decisionNoun(p.state, p.pinned, p.decisionLap)} at lap {p.decisionLap}
            </button>
            <button onClick={p.onWhatIf} title="Opens the What-If mode for the pinned driver at the current cut" data-testid="run-whatif">
              Run what-if
            </button>
            <button onClick={p.onAsk} disabled={p.busy} data-testid="ask-pinned" title="Asks the agent about this driver; the agent arrives with A6">
              Ask
            </button>
          </div>
        </div>
      ) : (
        <p className="tower-hint">Click a car to pin it. A pinned car is highlighted on every chart and is the one the pit call, what-if and compare use. Grey and struck through means the car has retired. Hover a column title to see what it means.</p>
      )}
    </aside>
  );
}
