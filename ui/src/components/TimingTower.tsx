import { useMemo } from "react";
import { decisionNoun } from "../auditor";
import { QUALI_COLUMNS, RACE_COLUMNS, evidenceSummary, towerRows } from "../charts";
import type { RaceState } from "../types";
import { driverColours, stateDriverCodes } from "../palette";
import { ColourChip } from "./Help";
import { EvidenceTag, ModeTag, Panel } from "./Evidence";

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
}

export function TimingTower(p: TowerProps) {
  const rows = towerRows(p.state);
  const colours = useMemo(() => driverColours(stateDriverCodes(p.state)), [p.state]);
  const quali = p.state.timing_tower.kind === "qualifying_classification";
  const columns = quali ? QUALI_COLUMNS : RACE_COLUMNS;
  // the evidence tag of a column is the one its cells carry
  const colEvidence = (key: string) => rows.flatMap((r) => r.cells).find((c) => c.key === key);
  const cut = p.state.cut_lap;
  return (
    <Panel
      title="Timing tower"
      summary={evidenceSummary(p.state.timing_tower)}
      testId="tower"
      note={p.state.timing_tower.label}
    >
      <table className="tower">
        <thead>
          <tr>
            <th title="The car's three-letter code and its colour on the map and charts. Click a row to pin the car.">Car</th>
            {columns.map((c) => {
              const sample = colEvidence(c.key);
              return (
                <th key={c.key} title={c.help}>
                  {c.header}
                  <div className="th-tags">
                    <EvidenceTag evidence={sample?.evidence} />
                    <ModeTag mode={sample?.mode} />
                  </div>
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
              <td className="code">
                <ColourChip colour={colours[r.driver]} label={`${r.driver} colour`} /> {r.driver}
              </td>
              {r.kind === "not_yet_timed" ? (
                <td colSpan={columns.length} className="muted">
                  {r.text}
                </td>
              ) : (
                r.cells.map((c) => (
                  <td key={c.key} title={`${c.label}\n${c.evidence ?? "UNLABELLED"} · ${c.mode ?? ""}${c.caveat ? `\n${c.caveat}` : ""}`}>
                    {c.text}
                  </td>
                ))
              )}
            </tr>
          ))}
        </tbody>
      </table>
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
        <p className="muted small">Click a car to pin it. A pinned car is highlighted on every chart and is the one the pit call, what-if and compare use. Grey and struck through means the car has retired. Hover a column title to see what it means.</p>
      )}
    </Panel>
  );
}
