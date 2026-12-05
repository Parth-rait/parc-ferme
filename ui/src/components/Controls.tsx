import type { CSSProperties } from "react";
import type { ViewMode } from "../replay3d";
import { SPEEDS, speedLabel, type Speed } from "../trail";

export function PlayButton(p: { playing: boolean; disabled: boolean; onPlay: () => void; testId: string }) {
  return (
    <button
      className={p.playing ? "play is-playing" : "play"}
      onClick={p.onPlay}
      disabled={p.disabled}
      data-testid={p.testId}
      aria-label={p.playing ? "Pause" : "Play"}
      title="One lap per step, redrawn from the API"
    >
      <svg viewBox="0 0 16 16" aria-hidden="true" focusable="false">
        {p.playing ? <path d="M4 3h3v10H4zM9 3h3v10H9z" /> : <path d="M4.5 2.8v10.4L13 8z" />}
      </svg>
    </button>
  );
}

export function LapSlider(p: { lap: number; max: number; disabled: boolean; onLap: (n: number) => void; testId: string }) {
  const pct = p.max > 0 ? Math.min(100, Math.max(0, (p.lap / p.max) * 100)) : 0;
  return (
    <input
      type="range"
      className="lap-range"
      min={0}
      max={p.max}
      step={1}
      value={p.lap}
      onChange={(e) => p.onLap(Number(e.target.value))}
      disabled={p.disabled}
      aria-label="Lap"
      data-testid={p.testId}
      style={{ "--fill": `${pct}%` } as CSSProperties}
    />
  );
}

export interface ControlsProps {
  playing: boolean;
  onPlay: () => void;
  canPlay: boolean;
  speed: Speed;
  onSpeed: (s: Speed) => void;
  requestedLap: number;
  maxLap: number;
  onLap: (n: number) => void;
  view: ViewMode;
  onView: (v: ViewMode) => void;
  onReset: () => void;
  /** False without WebGL: the 3D view and its reset do not exist then. */
  scene: boolean;
}

/** The Replay controls: one slim glass pill, bottom centre. */
export function ReplayControls(p: ControlsProps) {
  return (
    <div className="replay-controls pill-glass" role="group" aria-label="Replay controls" data-testid="controls">
      <PlayButton playing={p.playing} disabled={!p.canPlay} onPlay={p.onPlay} testId="play" />
      <div className="seg speedseg" role="group" aria-label="Replay speed" data-testid="speeds" title="1x is real time: a lap takes as long as it did">
        {SPEEDS.map((v) => (
          <button key={v} aria-pressed={v === p.speed} onClick={() => p.onSpeed(v)} data-testid={`speed-${v}`}>
            {speedLabel(v)}
          </button>
        ))}
      </div>
      <label className="slider">
        <span className="slider-l">Lap</span>
        <LapSlider lap={p.requestedLap} max={p.maxLap} disabled={!p.canPlay} onLap={p.onLap} testId="lap-slider" />
        <output className="num">{p.requestedLap}</output>
      </label>
      {p.scene && (
        <>
          <div className="seg viewseg" role="group" aria-label="Track view">
            <button aria-pressed={p.view === "3d"} onClick={() => p.onView("3d")} data-testid="ctl-view-3d">
              3D view
            </button>
            <button aria-pressed={p.view === "plan"} onClick={() => p.onView("plan")} data-testid="ctl-view-plan">
              Plan view
            </button>
          </div>
          <button className="cap small" onClick={p.onReset} data-testid="reset-view" title="Put the camera back where it started">
            Reset view
          </button>
        </>
      )}
    </div>
  );
}

/** Over the stage when it is the mini player (every mode but Replay): play, the lap and the way back. */
export function MiniPlayer(p: {
  title: string;
  playing: boolean;
  onPlay: () => void;
  canPlay: boolean;
  requestedLap: number;
  maxLap: number;
  onLap: (n: number) => void;
  onExpand: () => void;
}) {
  return (
    <div className="mini-ui" aria-label="Mini player" data-testid="mini-player">
      <div className="mini-top">
        <span className="mini-title">{p.title}</span>
        <button className="cap small" onClick={p.onExpand} data-testid="mini-expand" title="Back to the full Replay">
          Expand
        </button>
      </div>
      <div className="mini-bar">
        <PlayButton playing={p.playing} disabled={!p.canPlay} onPlay={p.onPlay} testId="mini-play" />
        <LapSlider lap={p.requestedLap} max={p.maxLap} disabled={!p.canPlay} onLap={p.onLap} testId="mini-lap-slider" />
        <output className="num mini-lap">
          {p.requestedLap} / {p.maxLap}
        </output>
      </div>
    </div>
  );
}
