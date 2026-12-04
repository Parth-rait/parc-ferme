import { useState } from "react";
import { GapPanel, PacePanel, StintPanel, TrackMapPanel, WeekendPanel } from "../components/TrackPanels";
import { useReplayMotion } from "../components/useReplayMotion";
import type { ModeProps } from "./types";

type Tab = "map" | "stints";

/** Replay: the centre tabs. Everything shown is the API's state at the cut. */
export function ReplayMode({ client, state, pinned, playing, speed, onMotion, peekPositions }: ModeProps) {
  const [tab, setTab] = useState<Tab>("map");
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
          <TrackMapPanel state={state} pinned={pinned} motion={motion} />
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
