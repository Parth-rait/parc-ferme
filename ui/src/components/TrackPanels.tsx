import { useMemo, useRef } from "react";
import { driverColours, stateDriverCodes } from "../palette";
import {
  buildCharts,
  buildMapFigure,
  evidenceSummary,
  mapRange,
  trackMap,
  weekendCells,
  type ChartId,
  type MapRange,
} from "../charts";
import { carsAt, clockText, lapSeconds, mapSummary, trailTraces } from "../trail";
import type { ReplayMotion } from "./useReplayMotion";
import type { RaceState } from "../types";
import { EvidenceTag, ModeTag, Panel, type PanelAccent } from "./Evidence";

/** How a Replay section is drawn as a collapsible bar: its index numeral, accent tick and whether it opens closed. */
export interface BarProps {
  bar?: { index: string; accent: PanelAccent; open?: boolean };
}
const barProps = (b: BarProps["bar"]) => (b ? { collapsible: true, index: b.index, accent: b.accent, defaultOpen: b.open ?? true } : {});
import { PlotlyChart } from "./PlotlyChart";

/** The words under the map: what the lap-end points are, what the coloured lines are, and what was drawn for display.
 * Both the 2D map and the 3D replay use it; `view3d` words the trail for the short ribbon of the 3D scene. */
export function MapNotes(p: {
  cut: number;
  lap: ReplayMotion["lap"];
  problem: string | null;
  payload: ReplayMotion["payload"];
  closing: boolean;
  view3d?: boolean;
}) {
  const { cut, lap, problem, payload } = p;
  return (
    <>
      Where each car was at the end of the leader's lap {cut}, on an outline drawn from one lap of position data.
      {cut >= 1 && (
        <span data-testid="trail-note">
          {" "}
          {lap && lap.cars.length > 0
            ? p.view3d
              ? `The fading ribbon behind each car is its latest measured position samples for lap ${cut}, joined only between neighbouring samples and never across a gap. While Play runs, each car moves along its samples at their real times (the chosen speed only scales the clock); that movement is drawn for display, not measured.`
              : `The coloured line behind each car is its measured position samples for lap ${cut}, joined only between neighbouring samples and never across a gap. While Play runs, each car moves along its samples at their real times (the chosen speed only scales the clock); that movement is drawn for display, not measured.`
            : problem
              ? `The lap's position samples could not be read (${problem}), so only the lap-end points are shown.`
              : lap
                ? `${lap.message ?? "No position samples for this lap"}; only the lap-end points are shown.`
                : "Reading this lap's position samples..."}
        </span>
      )}
      {payload && <span data-testid="trail-label"> {payload.label}</span>}
      {p.closing && (
        <span data-testid="outline-closed">
          {" "}
          <em>Outline closed for display:</em> the {p.view3d ? "track is joined end to end" : "dotted piece is a straight line joining the ends of the samples"}, not measured data.
        </span>
      )}
    </>
  );
}

/** The map. It draws the one lap clock of `useReplayMotion` (owned by the Replay view, so it never
 * unmounts between laps) on axes that are fixed for the race. */
export function TrackMapPanel({ state, pinned, motion, bar }: { state: RaceState; pinned: string | null; motion: ReplayMotion } & BarProps) {
  const cut = state.cut_lap;
  const { lap, payload, problem, tm } = motion;
  const map = useMemo(() => trackMap(state), [state]);
  const colours = useMemo(() => driverColours(stateDriverCodes(state)), [state]);

  // The axes of this race: fixed once the outline is known, grown only if a sample falls outside.
  const rangeRef = useRef<{ raceId: string; range: MapRange | null }>({ raceId: state.race_id, range: null });
  const samplePoints = useMemo(() => (lap ? lap.cars.flatMap((c) => c.x.map((x, i) => [x, c.y[i]] as [number, number])) : []), [lap]);
  const range = useMemo(() => {
    if (rangeRef.current.raceId !== state.race_id) rangeRef.current = { raceId: state.race_id, range: null };
    rangeRef.current.range = mapRange(rangeRef.current.range, [...map.outline, ...samplePoints], map.cars);
    return rangeRef.current.range;
  }, [state.race_id, map, samplePoints]);

  const shown = useMemo(() => ({ ...map, cars: carsAt(lap, tm, map.cars) }), [map, lap, tm]);
  const trails = useMemo(() => trailTraces(lap, tm, pinned, colours), [lap, tm, pinned, colours]);
  const fig = useMemo(() => buildMapFigure(shown, pinned, colours, trails, range), [shown, pinned, colours, trails, range]);
  const summary = mapSummary(state.track_outline, payload);
  return (
    <Panel
      title="Track map at the cut"
      summary={summary}
      testId="map-panel"
      note={<MapNotes cut={cut} lap={lap} problem={problem} payload={payload} closing={map.closing !== null} />}
      {...barProps(bar)}
    >
      <p className="muted small lap-clock" data-testid="lap-clock" style={{ visibility: lap && lap.cars.length > 0 ? "visible" : "hidden" }}>
        {lap && lap.cars.length > 0 ? clockText(tm, lapSeconds(lap)) : "lap time"}
      </p>
      <div data-animating={tm !== null} data-testid="map-motion">
        <PlotlyChart data={fig.data} layout={fig.layout} height={340} testId="map" revision={`map:${state.race_id}`} />
      </div>
    </Panel>
  );
}

const CHART_NOTE: Partial<Record<ChartId, string>> = {
  gap: "The gaps lap by lap, one line per car, labelled with its code at the cut. The leader is 0 s at the top; a car that is losing time to the leader hangs lower and lower. The pinned car is thick. While Play runs, each line grows from its previous lap's point to this lap's point along with the lap clock; that growth is drawn for display, and a tooltip always reads the API's own lap value.",
  stints:
    "One bar per stint, from the lap it began to the cut. Red is soft, yellow is medium, white is hard (intermediate would be green and wet blue). Every bar has a dark outline so white shows on any background.",
  pace: "One panel per tyre compound, all on the same lap-time axis; each line is one stint and each dot a clean lap. A line sloping up means the lap times grew as the tyres aged. The pinned car's stints are thick and in its own colour; the others are thin grey lines.",
};

function ChartPanel(props: { state: RaceState; pinned: string | null; id: ChartId; height: number; frac?: number | null } & BarProps) {
  const frac = props.frac ?? null;
  const spec = useMemo(
    () => buildCharts(props.state, props.pinned, frac).find((c) => c.id === props.id)!,
    [props.state, props.pinned, props.id, frac],
  );
  return (
    <Panel
      title={spec.title}
      summary={{ evidence: spec.evidence, modes: spec.modes, caveats: spec.caveats }}
      note={CHART_NOTE[spec.id]}
      testId={`chart-${spec.id}`}
      {...barProps(props.bar)}
    >
      <PlotlyChart data={spec.data} layout={spec.layout} height={props.height} testId={`plot-${spec.id}`} revision={`${spec.id}:${props.state.race_id}`} />
    </Panel>
  );
}

/** The lap-by-lap gap line, 1.6 times its old height so the lines overlap less; the height is reserved. */
export const GAP_CHART_HEIGHT = 480;
export const GapPanel = (p: { state: RaceState; pinned: string | null; frac?: number | null } & BarProps) => (
  <ChartPanel {...p} id="gap" height={GAP_CHART_HEIGHT} />
);
export const StintPanel = (p: { state: RaceState; pinned: string | null } & BarProps) => (
  <ChartPanel {...p} id="stints" height={Math.max(300, 22 * p.state.stints.length + 90)} />
);
export const PacePanel = (p: { state: RaceState; pinned: string | null } & BarProps) => <ChartPanel {...p} id="pace" height={340} />;

export function WeekendPanel({ state, bar }: { state: RaceState } & BarProps) {
  const cells = weekendCells(state);
  if (!state.weekend_coverage) {
    return (
      <Panel title="Weekend so far" testId="weekend-panel" {...barProps(bar)}>
        <p className="muted small">The weekend prior is off for this view, so no weekend coverage is shown.</p>
      </Panel>
    );
  }
  return (
    <Panel title="Weekend so far" summary={evidenceSummary(state.weekend_coverage)} testId="weekend-panel" {...barProps(bar)}>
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
