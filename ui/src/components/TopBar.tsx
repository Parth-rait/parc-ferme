import { useMemo } from "react";
import { racePicker, seasonsOf } from "../charts";
import { MODE_LIST, type ModeId } from "../modes/types";
import { SPEEDS, speedLabel, type Speed } from "../trail";
import type { RaceEntry } from "../types";

export interface TopBarProps {
  races: RaceEntry[];
  season: number | null;
  raceId: string | null;
  onSeason: (s: number) => void;
  onRace: (id: string) => void;
  playing: boolean;
  onPlay: () => void;
  speed: Speed;
  onSpeed: (s: Speed) => void;
  requestedLap: number;
  maxLap: number;
  onLap: (n: number) => void;
  lockedLap: number | null;
  loading: boolean;
  redrawMs: number | null;
  mode: ModeId;
  onMode: (m: ModeId) => void;
  canPlay: boolean;
  helpOpen: boolean;
  onHelp: () => void;
}

export function TopBar(p: TopBarProps) {
  const picks = useMemo(() => racePicker(p.races), [p.races]);
  const seasons = seasonsOf(picks);
  const inSeason = picks.filter((r) => r.season === p.season);
  return (
    <div className="topbar" data-testid="topbar">
      <div className="topbar-row topbar-row1">
      <div className="brand">Parc Ferme &middot; Pit Wall Replay</div>
      <button className={p.helpOpen ? "helpbtn open" : "helpbtn"} onClick={p.onHelp} data-testid="help-button" aria-expanded={p.helpOpen} title="What the cut, the tower columns, the map and the grey rows mean">
        ? How to read this
      </button>

      <label>
        Season{" "}
        <select value={p.season ?? ""} onChange={(e) => p.onSeason(Number(e.target.value))} data-testid="season-select">
          {seasons.map((s) => (
            <option key={s} value={s}>
              {s}
            </option>
          ))}
        </select>
      </label>
      <label>
        Race{" "}
        <select value={p.raceId ?? ""} onChange={(e) => p.onRace(e.target.value)} data-testid="race-select">
          {inSeason.map((r) => (
            <option key={r.raceId} value={r.raceId} disabled={!r.openable} title={r.reason ?? undefined}>
              {r.name}
              {r.openable ? "" : ` (refused: ${r.code})`}
            </option>
          ))}
        </select>
      </label>

      <nav className="modes" aria-label="Mode">
        {MODE_LIST.map((m) => (
          <button
            key={m.id}
            className={m.id === p.mode ? "tab active" : "tab"}
            onClick={() => p.onMode(m.id)}
            data-testid={`mode-${m.id}`}
          >
            {m.label}
          </button>
        ))}
      </nav>
      </div>

      <div className="topbar-row topbar-row2">
      <div className="transport">
        <button onClick={p.onPlay} disabled={!p.canPlay} data-testid="play" title="One lap per step, redrawn from the API">
          {p.playing ? "Pause" : "Play"}
        </button>
        <div className="speeds" role="group" aria-label="Replay speed" data-testid="speeds" title="1x is real time: a lap takes as long as it did">
          {SPEEDS.map((v) => (
            <button
              key={v}
              className={v === p.speed ? "tab active" : "tab"}
              aria-pressed={v === p.speed}
              onClick={() => p.onSpeed(v)}
              data-testid={`speed-${v}`}
            >
              {speedLabel(v)}
            </button>
          ))}
        </div>
        <input
          type="range"
          min={0}
          max={p.maxLap}
          value={p.requestedLap}
          onChange={(e) => p.onLap(Number(e.target.value))}
          disabled={!p.canPlay}
          aria-label="Lap"
          data-testid="lap-slider"
        />
        <span className="lapnum" data-testid="lap-number">
          Lap {p.requestedLap} of {p.maxLap}
        </span>
      </div>

      <div className="curtain" data-testid="curtain">
        {p.lockedLap === null ? "NO RACE OPEN" : `KNOWLEDGE CUT LOCKED AT LAP ${p.lockedLap}`}
        {p.loading && <span className="loading"> &middot; loading lap {p.requestedLap}</span>}
        {p.redrawMs !== null && !p.loading && <span className="redraw"> &middot; redraw {Math.round(p.redrawMs)} ms</span>}
      </div>
      </div>
    </div>
  );
}
