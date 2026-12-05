import { lazy, Suspense, useState } from "react";
import { Panel } from "../components/Evidence";
import { GapPanel, PacePanel, StintPanel, TrackMapPanel, WeekendPanel } from "../components/TrackPanels";
import { useReplayMotion } from "../components/useReplayMotion";
import { webglAvailable } from "../replay3d";
import type { ModeProps } from "./types";

type Tab = "map" | "stints";

// The 3D scene (three.js) is its own chunk: it loads when the Replay view opens, never with the page shell.
const Replay3DPanel = lazy(() => import("../components/Replay3D"));

/** Replay: the centre tabs. Everything shown is the API's state at the cut. */
export function ReplayMode({ client, state, pinned, onPin, playing, speed, onMotion, peekPositions }: ModeProps) {
  const [tab, setTab] = useState<Tab>("map");
  // Without WebGL the 2D map (Plotly) stays; so it does if the 3D scene cannot be made or loses its context.
  const [gl, setGl] = useState(() => webglAvailable());
  // one lap clock for the map and the gap line, above the tabs: it never restarts when a lap changes
  const motion = useReplayMotion({ client, state, playing: !!playing, speed: speed ?? 1, onMotion, peekPositions });
  return (
    <div className="replay" data-testid="replay">
      <div className="tabs" role="tablist">
        <button className={tab === "map" ? "tab active" : "tab"} onClick={() => setTab("map")} data-testid="tab-map">
          Track map and gaps
        </button>
        <button className={tab === "stints" ? "tab active" : "tab"} onClick={() => setTab("stints")} data-testid="tab-stints">
          Stints and pace
        </button>
      </div>
      {tab === "map" ? (
        <>
          {gl ? (
            <Suspense
              fallback={
                <Panel title="Track replay at the cut" testId="map-panel">
                  <div className="scene-wrap scene-loading">Loading the 3D view...</div>
                </Panel>
              }
            >
              <Replay3DPanel state={state} pinned={pinned} onPin={onPin} motion={motion} onUnavailable={() => setGl(false)} />
            </Suspense>
          ) : (
            <TrackMapPanel state={state} pinned={pinned} motion={motion} />
          )}
          <GapPanel state={state} pinned={pinned} frac={motion.frac} />
        </>
      ) : (
        <>
          <StintPanel state={state} pinned={pinned} />
          <PacePanel state={state} pinned={pinned} />
          <WeekendPanel state={state} />
        </>
      )}
    </div>
  );
}
