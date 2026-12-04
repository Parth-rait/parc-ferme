import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { trackMap } from "../charts";
import { driverColours, stateDriverCodes } from "../palette";
import { buildOutlineModel, trailRuns, type TrailRun, type ViewMode } from "../replay3d";
import { createReplayScene, type ReplayScene, type SceneCar } from "../scene3d";
import { carsAt, clockText, lapSeconds, mapSummary } from "../trail";
import type { RaceState } from "../types";
import { Panel } from "./Evidence";
import { MapNotes } from "./TrackPanels";
import type { ReplayMotion } from "./useReplayMotion";

/** What identifies the outline of a race: it does not change from lap to lap, so the scene is not rebuilt
 * (and the camera not reset) every time a new state arrives. */
function outlineKey(state: RaceState): string {
  const o = state.track_outline.outline;
  const v = o.values ?? [];
  return [state.race_id, state.cut_lap < 1 ? "none" : "shown", v.length, (o.columns ?? []).join(","), v[0]?.join(","), v[v.length - 1]?.join(",")].join("|");
}

/** The track replay in three.js (D78): the outline as a glowing tube with its height, the cars as generic
 * spheres in the neutral driver colours with a short fading ribbon and a label, drawn from the one lap clock
 * of `useReplayMotion`. A drag turns the view; the plan view looks straight down. Everything shown is the API's;
 * the placement of a car at the outline's height and the motion between samples are drawing, and said so. */
export default function Replay3DPanel(props: {
  state: RaceState;
  pinned: string | null;
  onPin: (driver: string | null) => void;
  motion: ReplayMotion;
  /** Called when the scene cannot be made (no WebGL): the caller shows the 2D map instead. */
  onUnavailable: () => void;
}) {
  const { state, pinned, onPin, motion, onUnavailable } = props;
  const { lap, payload, problem, tm } = motion;
  const cut = state.cut_lap;
  const hostRef = useRef<HTMLDivElement>(null);
  const sceneRef = useRef<ReplayScene | null>(null);
  const [view, setView] = useState<ViewMode>("3d");

  const map = useMemo(() => trackMap(state), [state]);
  const colours = useMemo(() => driverColours(stateDriverCodes(state)), [state]);

  // the outline model: only when the outline itself changes
  const stateRef = useRef(state);
  stateRef.current = state;
  const key = outlineKey(state);
  const model = useMemo(() => {
    const s = stateRef.current;
    if (s.cut_lap < 1) return null;
    return buildOutlineModel(s.track_outline.outline.values, s.track_outline.outline.columns);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  const pinRef = useRef({ pinned, onPin });
  pinRef.current = { pinned, onPin };
  const unavailableRef = useRef(onUnavailable);
  unavailableRef.current = onUnavailable;

  // one scene for the panel's life
  useEffect(() => {
    const host = hostRef.current;
    if (!host) return;
    try {
      sceneRef.current = createReplayScene(host, {
        onPick: (d) => pinRef.current.onPin(d === pinRef.current.pinned ? null : d),
        onLost: () => unavailableRef.current(),
      });
    } catch {
      sceneRef.current = null;
      unavailableRef.current();
      return;
    }
    return () => {
      sceneRef.current?.dispose();
      sceneRef.current = null;
    };
  }, []);

  useEffect(() => {
    sceneRef.current?.setOutline(model);
  }, [model]);

  useEffect(() => {
    sceneRef.current?.setView(view);
  }, [view]);

  // the cars at the lap clock, and the trail behind each
  const shown = useMemo(() => carsAt(lap, tm, map.cars), [lap, tm, map]);
  const trails = useMemo(() => {
    const out = new Map<string, TrailRun[]>();
    if (lap) for (const car of lap.cars) out.set(car.driver, trailRuns(car, tm));
    return out;
  }, [lap, tm]);
  const sceneCars = useMemo<SceneCar[]>(() => shown.map((c) => ({ driver: c.driver, x: c.x, y: c.y, colour: colours[c.driver] ?? "#c6c6c6" })), [shown, colours]);
  useEffect(() => {
    sceneRef.current?.setCars(sceneCars, trails, pinned);
  }, [sceneCars, trails, pinned, model]);

  const toggle = useCallback((v: ViewMode) => setView(v), []);
  const summary = mapSummary(state.track_outline, payload);
  const noModel = model === null;
  return (
    <Panel
      title="Track replay at the cut"
      summary={summary}
      testId="map-panel"
      note={<MapNotes cut={cut} lap={lap} problem={problem} payload={payload} closing={map.closing !== null} view3d />}
    >
      <div className="replay-bar">
        <p className="muted small lap-clock" data-testid="lap-clock" style={{ visibility: lap && lap.cars.length > 0 ? "visible" : "hidden" }}>
          {lap && lap.cars.length > 0 ? clockText(tm, lapSeconds(lap)) : "lap time"}
        </p>
        <div className="viewtoggle" role="group" aria-label="Track view" data-testid="view-toggle">
          <button className={view === "3d" ? "tab active" : "tab"} aria-pressed={view === "3d"} onClick={() => toggle("3d")} data-testid="view-3d">
            3D view
          </button>
          <button className={view === "plan" ? "tab active" : "tab"} aria-pressed={view === "plan"} onClick={() => toggle("plan")} data-testid="view-plan">
            Plan view
          </button>
        </div>
      </div>
      <div className="scene-wrap" data-animating={tm !== null} data-testid="map-motion">
        <div className="scene-host" ref={hostRef} data-testid="map-3d" data-view={view} />
        {noModel && <div className="scene-message">{map.message ?? "no outline for this race"}</div>}
      </div>
      <p className="muted small scene-caption" data-testid="scene-caption">
        The outline and the car position samples are measured. Each car is placed at the height of the nearest outline point, and the motion between samples is drawn, both for display;
        the height is exaggerated for display too. Drag to turn the view, scroll to zoom, click a car to pin it.
        {model && !model.hasHeight && <span data-testid="flat-note"> This race's outline has no height data yet, so the track is drawn flat.</span>}
      </p>
    </Panel>
  );
}
