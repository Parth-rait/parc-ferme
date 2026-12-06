import { useEffect, useMemo, useRef } from "react";
import { trackMap } from "../charts";
import { driverColours, stateDriverCodes } from "../palette";
import { buildOutlineModel, pitLaneScenePoints, trailRuns, type StageLayoutLike, type TrailRun, type ViewMode } from "../replay3d";
import { createReplayScene, type ReplayScene, type SceneCar } from "../scene3d";
import { carsAt } from "../trail";
import type { RaceState } from "../types";
import type { ReplayMotion } from "./useReplayMotion";
import "./track-stage.css";

export type StageLayout = StageLayoutLike;

/** What identifies the outline of a race: it does not change from lap to lap, so the track is not rebuilt (and the
 * camera not reset) every time a new state arrives. The sector ends belong to it. */
function outlineKey(state: RaceState): string {
  const o = state.track_outline.outline;
  const v = o.values ?? [];
  const ends = state.track_outline.sectors?.ends?.join(",") ?? "-";
  return [state.race_id, state.cut_lap < 1 ? "none" : "shown", v.length, (o.columns ?? []).join(","), v[0]?.join(","), v[v.length - 1]?.join(","), ends].join("|");
}

function pitKey(state: RaceState): string {
  const p = state.track_outline.pit_lane;
  const v = p?.values ?? [];
  if (!p || v.length < 2) return "none";
  return [state.race_id, v.length, (p.columns ?? []).join(","), v[0]?.join(","), v[v.length - 1]?.join(",")].join("|");
}

/** The track stage (D78, glass design): the circuit lit by sector, its height, the pit lane when the API has
 * one, and the cars as glowing orbs with labels, drawn from the one lap clock of `useReplayMotion`. It fills its
 * parent (the parent is positioned by the app) and holds one WebGL context. Everything shown is the API's; the
 * car placement at the outline's height, the motion between samples and the height exaggeration are drawing. */
export default function TrackStage(props: {
  state: RaceState;
  pinned: string | null;
  onPin: (driver: string | null) => void;
  motion: ReplayMotion;
  view: ViewMode;
  layout: StageLayout;
  resetSignal: number;
  onUnavailable: () => void;
}) {
  const { state, pinned, onPin, motion, view, layout, resetSignal, onUnavailable } = props;
  const { lap, tm } = motion;
  const hostRef = useRef<HTMLDivElement>(null);
  const sceneRef = useRef<ReplayScene | null>(null);

  const map = useMemo(() => trackMap(state), [state]);
  const colours = useMemo(() => driverColours(stateDriverCodes(state)), [state]);

  const stateRef = useRef(state);
  stateRef.current = state;
  const key = outlineKey(state);
  const model = useMemo(() => {
    const s = stateRef.current;
    if (s.cut_lap < 1) return null;
    return buildOutlineModel(s.track_outline.outline.values, s.track_outline.outline.columns);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
  const pk = pitKey(state);
  const pit = useMemo(() => (model ? pitLaneScenePoints(model, stateRef.current.track_outline.pit_lane) : null), [model, pk]);

  const pinRef = useRef({ pinned, onPin });
  pinRef.current = { pinned, onPin };
  const unavailableRef = useRef(onUnavailable);
  unavailableRef.current = onUnavailable;
  const initial = useRef({ view, layout });

  // one scene for the stage's life
  useEffect(() => {
    const host = hostRef.current;
    if (!host) return;
    try {
      const scene = createReplayScene(host, {
        onPick: (d) => pinRef.current.onPin(d === pinRef.current.pinned ? null : d),
        onLost: () => unavailableRef.current(),
      });
      scene.setView(initial.current.view);
      scene.setLayout(initial.current.layout);
      sceneRef.current = scene;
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
    sceneRef.current?.setTrack(model, stateRef.current.track_outline.sectors?.ends ?? null);
  }, [model, key]);

  useEffect(() => {
    sceneRef.current?.setPit(pit);
  }, [pit, model]);

  useEffect(() => {
    sceneRef.current?.setView(view);
  }, [view]);

  const { mode, insetLeft, insetRight, insetTop, insetBottom } = layout;
  useEffect(() => {
    sceneRef.current?.setLayout({ mode, insetLeft, insetRight, insetTop, insetBottom });
  }, [mode, insetLeft, insetRight, insetTop, insetBottom]);

  const firstReset = useRef(resetSignal);
  useEffect(() => {
    if (resetSignal === firstReset.current) return;
    sceneRef.current?.reset();
  }, [resetSignal]);

  // the cars at the lap clock, and the trail behind each
  const shown = useMemo(() => carsAt(lap, tm, map.cars), [lap, tm, map]);
  const trails = useMemo(() => {
    const out = new Map<string, TrailRun[]>();
    if (lap) for (const car of lap.cars) out.set(car.driver, trailRuns(car, tm));
    return out;
  }, [lap, tm]);
  const sceneCars = useMemo<SceneCar[]>(() => shown.map((c) => ({ driver: c.driver, x: c.x, y: c.y, colour: colours[c.driver] ?? "#c6c6c6" })), [shown, colours]);
  const tower = useMemo(() => state.timing_tower.rows.map((r) => r.driver), [state.timing_tower.rows]);
  useEffect(() => {
    sceneRef.current?.setCars(sceneCars, trails, pinned, tower);
  }, [sceneCars, trails, pinned, tower, model]);

  return (
    <div
      className="track-stage"
      ref={hostRef}
      data-testid="map-3d"
      data-view={view}
      data-layout={layout.mode}
      data-flat={model ? String(!model.hasHeight) : undefined}
      data-animating={tm !== null}
    />
  );
}
