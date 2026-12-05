import { useMemo } from "react";
import { trackMap } from "../charts";
import { Panel } from "../components/Evidence";
import { Glossary } from "../components/Help";
import { GapPanel, MapNotes, PacePanel, StintPanel, TrackMapPanel, WeekendPanel } from "../components/TrackPanels";
import { HELP_SECTIONS } from "../glossary";
import { trackHasHeight } from "../replay3d";
import { clockText, lapSeconds, mapSummary } from "../trail";
import type { ModeProps } from "./types";

/** Replay: every section is a collapsible bar under the hero, in this order. The 3D track itself is the fixed stage
 * behind the page (rendered once by the shell); this view holds the words, the lap clock and the charts. Everything
 * shown is the API's state at the cut. */
export function ReplayMode({ state, pinned, motion, gl = true, view = "3d", onView }: ModeProps) {
  const map = useMemo(() => trackMap(state), [state]);
  const noOutline = state.cut_lap < 1 || map.outline.length < 2;
  const flat = useMemo(() => !noOutline && !trackHasHeight(state), [state, noOutline]);
  if (!motion) return null;
  const { lap, payload, problem, tm } = motion;
  return (
    <div className="replay" data-testid="replay">
      {gl ? (
        <Panel
          title="Track replay at the cut"
          summary={mapSummary(state.track_outline, payload)}
          testId="map-panel"
          note={<MapNotes cut={state.cut_lap} lap={lap} problem={problem} payload={payload} closing={map.closing !== null} view3d />}
          collapsible
          index="01"
          accent="live"
        >
          <div data-animating={tm !== null} data-testid="map-motion">
            <div className="replay-bar">
              <p className="muted small lap-clock" data-testid="lap-clock" style={{ visibility: lap && lap.cars.length > 0 ? "visible" : "hidden" }}>
                {lap && lap.cars.length > 0 ? clockText(tm, lapSeconds(lap)) : "lap time"}
              </p>
              <div className="seg" role="group" aria-label="Track view" data-testid="view-toggle">
                <button aria-pressed={view === "3d"} onClick={() => onView?.("3d")} data-testid="view-3d">
                  3D view
                </button>
                <button aria-pressed={view === "plan"} onClick={() => onView?.("plan")} data-testid="view-plan">
                  Plan view
                </button>
              </div>
            </div>
            {noOutline && <p className="muted small" data-testid="scene-message">{map.message ?? "no outline for this race"}</p>}
            <p className="muted small scene-caption" data-testid="scene-caption">
              The outline and the car position samples are measured. Each car is placed at the height of the nearest outline point, and the motion between samples is drawn, both for display;
              the height is exaggerated for display too. Drag to turn the view, scroll to zoom, click a car to pin it.
              {flat && <span data-testid="flat-note"> This race's outline has no height data yet, so the track is drawn flat.</span>}
            </p>
          </div>
        </Panel>
      ) : (
        <TrackMapPanel state={state} pinned={pinned} motion={motion} bar={{ index: "01", accent: "live" }} />
      )}
      <GapPanel state={state} pinned={pinned} frac={motion.frac} bar={{ index: "02", accent: "live" }} />
      <StintPanel state={state} pinned={pinned} bar={{ index: "03", accent: "data" }} />
      <PacePanel state={state} pinned={pinned} bar={{ index: "04", accent: "data" }} />
      <WeekendPanel state={state} bar={{ index: "05", accent: "data" }} />
      <Panel title="How to read this" testId="howto-panel" collapsible index="06" accent="data" defaultOpen={false}>
        <div className="helpgrid">
          {HELP_SECTIONS.map((s) => (
            <div key={s.title}>
              <h4>{s.title}</h4>
              <p>{s.body}</p>
            </div>
          ))}
        </div>
        <Glossary />
      </Panel>
    </div>
  );
}
