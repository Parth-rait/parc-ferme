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
    <header className="topbar" data-testid="topbar">
      <div className="topbar-row topbar-row1">
        <div className="brand">
          <span className="mark">
            PARC FERM&Eacute;<sup>&reg;</sup>
          </span>
          <span className="brand-sub">Pit Wall Replay</span>
        </div>

        <nav className="modes pill" aria-label="Mode">
          {MODE_LIST.map((m) => (
            <button
              key={m.id}
              className={m.id === p.mode ? "tab active" : "tab"}
              aria-current={m.id === p.mode ? "true" : undefined}
              onClick={() => p.onMode(m.id)}
              data-testid={`mode-${m.id}`}
            >
              {m.label}
            </button>
          ))}
        </nav>

        <button
          className={p.helpOpen ? "helpbtn glass-btn open" : "helpbtn glass-btn"}
          onClick={p.onHelp}
          data-testid="help-button"
          aria-expanded={p.helpOpen}
          aria-label="How to read this"
          title="How to read this: what the cut, the tower columns, the map and the grey rows mean"
        >
          ?
        </button>
      </div>

      <div className="topbar-row topbar-row2">
        <div className="readout">
          <span className="lapnum" data-testid="lap-number">
            Lap <b>{p.requestedLap}</b> of {p.maxLap}
          </span>
          <div className="curtain" data-testid="curtain">
            {p.lockedLap === null ? "NO RACE OPEN" : `KNOWLEDGE CUT LOCKED AT LAP ${p.lockedLap}`}
            {p.loading && <span className="loading"> &middot; loading lap {p.requestedLap}</span>}
            {p.redrawMs !== null && !p.loading && <span className="redraw"> &middot; redraw {Math.round(p.redrawMs)} ms</span>}
          </div>
        </div>

        <div className="transport">
          <label className="picker">
            <span>Season</span>
            <select value={p.season ?? ""} onChange={(e) => p.onSeason(Number(e.target.value))} data-testid="season-select">
              {seasons.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
          </label>
          <label className="picker">
            <span>Race</span>
            <select value={p.raceId ?? ""} onChange={(e) => p.onRace(e.target.value)} data-testid="race-select">
              {inSeason.map((r) => (
                <option key={r.raceId} value={r.raceId} disabled={!r.openable} title={r.reason ?? undefined}>
                  {r.name}
                  {r.openable ? "" : ` (refused: ${r.code})`}
                </option>
              ))}
            </select>
          </label>
          <button
            className="glass-btn playbtn"
            onClick={p.onPlay}
            disabled={!p.canPlay}
            data-testid="play"
            aria-label={p.playing ? "Pause" : "Play"}
            title="One lap per step, redrawn from the API"
          >
            <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true" focusable="false">
              {p.playing ? <path d="M4 3h3v10H4zM9 3h3v10H9z" fill="currentColor" /> : <path d="M4.5 2.8v10.4L13 8z" fill="currentColor" />}
            </svg>
            <span className="sr-only">{p.playing ? "Pause" : "Play"}</span>
          </button>
          <div className="speeds pill" role="group" aria-label="Replay speed" data-testid="speeds" title="1x is real time: a lap takes as long as it did">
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
        </div>
      </div>
    </header>
  );
}
