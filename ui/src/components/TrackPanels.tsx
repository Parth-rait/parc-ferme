import { useMemo } from "react";
import { driverColours, stateDriverCodes } from "../palette";
import {
  buildCharts,
  buildMapFigure,
  evidenceSummary,
  trackMap,
  weekendCells,
  type ChartId,
} from "../charts";
import type { RaceState } from "../types";
import { EvidenceTag, ModeTag, Panel } from "./Evidence";
import { PlotlyChart } from "./PlotlyChart";

export function TrackMapPanel({ state, pinned }: { state: RaceState; pinned: string | null }) {
  const map = useMemo(() => trackMap(state), [state]);
  const colours = useMemo(() => driverColours(stateDriverCodes(state)), [state]);
  const fig = useMemo(() => buildMapFigure(map, pinned, colours), [map, pinned, colours]);
  const summary = evidenceSummary(state.track_outline);
  return (
    <Panel
      title="Track map at the cut"
      summary={summary}
      testId="map-panel"
      note={
        <>
          Where each car was at the cut, on an outline drawn from one lap of position data.
          {map.closing && (
            <span data-testid="outline-closed">
              {" "}
              <em>Outline closed for display:</em> the dotted piece is a straight line joining the ends of the samples, not measured data.
            </span>
          )}
        </>
      }
    >
      <PlotlyChart data={fig.data} layout={fig.layout} height={340} testId="map" />
    </Panel>
  );
}

const CHART_NOTE: Partial<Record<ChartId, string>> = {
  gap: "One line per car, labelled with its code at the cut. The higher the line, the further the car is behind the leader; the pinned car is thick.",
  stints: "One bar per stint, from the lap it began to the cut. Shade is the tyre compound: light is soft, mid grey is medium, dark is hard.",
  pace: "Each dot is a clean lap. Colour is the car; shape is the compound (circle soft, square medium, diamond hard). A lower dot is a faster lap.",
};

function ChartPanel(props: { state: RaceState; pinned: string | null; id: ChartId; height: number }) {
  const spec = useMemo(
    () => buildCharts(props.state, props.pinned).find((c) => c.id === props.id)!,
    [props.state, props.pinned, props.id],
  );
  return (
    <Panel
      title={spec.title}
      summary={{ evidence: spec.evidence, modes: spec.modes, caveats: spec.caveats }}
      note={CHART_NOTE[spec.id]}
      testId={`chart-${spec.id}`}
    >
      <PlotlyChart data={spec.data} layout={spec.layout} height={props.height} testId={`plot-${spec.id}`} />
    </Panel>
  );
}

export const GapPanel = (p: { state: RaceState; pinned: string | null }) => <ChartPanel {...p} id="gap" height={280} />;
export const StintPanel = (p: { state: RaceState; pinned: string | null }) => <ChartPanel {...p} id="stints" height={380} />;
export const PacePanel = (p: { state: RaceState; pinned: string | null }) => <ChartPanel {...p} id="pace" height={320} />;

export function WeekendPanel({ state }: { state: RaceState }) {
  const cells = weekendCells(state);
  if (!state.weekend_coverage) {
    return (
      <Panel title="Weekend so far" testId="weekend-panel">
        <p className="muted small">The weekend prior is off for this view, so no weekend coverage is shown.</p>
      </Panel>
    );
  }
  return (
    <Panel title="Weekend so far" summary={evidenceSummary(state.weekend_coverage)} testId="weekend-panel">
      <table className="plain">
        <tbody>
          {cells.map((c) => (
            <tr key={`${c.session}-${c.key}`}>
              <td>{c.session}</td>
              <td>{c.status === "ok" ? c.label : `excluded: ${c.reason ?? ""}`}</td>
              <td>{c.status === "ok" ? c.text : ""}</td>
              <td>
                {c.status === "ok" && (
                  <>
                    <EvidenceTag evidence={c.evidence} />
                    <ModeTag mode={c.mode} />
                  </>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </Panel>
  );
}
