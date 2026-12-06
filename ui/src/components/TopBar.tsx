import { useMemo } from "react";
import { racePicker, seasonsOf } from "../charts";
import { MODE_LIST, type ModeId } from "../modes/types";
import type { RaceEntry } from "../types";

export interface TopBarProps {
  races: RaceEntry[];
  season: number | null;
  raceId: string | null;
  onSeason: (s: number) => void;
  onRace: (id: string) => void;
  requestedLap: number;
  maxLap: number;
  lockedLap: number | null;
  loading: boolean;
  redrawMs: number | null;
  mode: ModeId;
  onMode: (m: ModeId) => void;
  helpOpen: boolean;
  onHelp: () => void;
}

/** The navigation: plain-text brand, season, race and the knowledge-cut line top-left, ONE glass pill of the four
 * modes top-right, and the help circle. Play, speed and the lap slider live in the Replay controls pill. */
/** The portal (front door). The brand mark links back to it; override with VITE_PORTAL_URL. */
const PORTAL_URL = import.meta.env.VITE_PORTAL_URL ?? "http://localhost:5180/";

export function TopBar(p: TopBarProps) {
  const picks = useMemo(() => racePicker(p.races), [p.races]);
  const seasons = seasonsOf(picks);
  const inSeason = picks.filter((r) => r.season === p.season);
  return (
    <header className="nav" data-testid="topbar">
      <div className="nav-l">
        <div className="brand">
          <a className="back-portal" href={PORTAL_URL}>
            &larr; Back to portal
          </a>
          <a className="brand-name" href={PORTAL_URL} title="Back to the Parc Fermé portal">
            PARC FERM&Eacute;<sup>&reg;</sup>
          </a>
          <span className="brand-sub">Pit Wall Replay</span>
        </div>
        <div className="nav-pick">
          <label className="pick">
            <span>Season</span>
            <select value={p.season ?? ""} onChange={(e) => p.onSeason(Number(e.target.value))} data-testid="season-select">
              {seasons.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
          </label>
          <label className="pick">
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
        </div>
        <div className="nav-status">
          <div className="curtain" data-testid="curtain" data-state={p.lockedLap === null ? "none" : "locked"}>
            <i className="cut-dot" aria-hidden="true" />
            <span>
              {p.lockedLap === null ? "NO RACE OPEN" : `KNOWLEDGE CUT LOCKED AT LAP ${p.lockedLap}`}
              {p.loading && <span className="loading"> &middot; loading lap {p.requestedLap}</span>}
              {p.redrawMs !== null && !p.loading && <span className="redraw"> &middot; redraw {Math.round(p.redrawMs)} ms</span>}
            </span>
          </div>
          <span className="lapnum" data-testid="lap-number">
            Lap <b>{p.requestedLap}</b> of {p.maxLap}
          </span>
        </div>
      </div>

      <div className="nav-r">
        <nav className="nav-pill pill-glass" aria-label="Mode">
          {MODE_LIST.map((m) => (
            <button key={m.id} className="mt" aria-current={m.id === p.mode ? "true" : undefined} onClick={() => p.onMode(m.id)} data-testid={`mode-${m.id}`}>
              {m.label}
            </button>
          ))}
        </nav>
        <button
          className="help-btn"
          onClick={p.onHelp}
          data-testid="help-button"
          aria-expanded={p.helpOpen}
          aria-label="How to read this"
          title="How to read this: what the cut, the tower columns, the map and the grey rows mean"
        >
          ?
        </button>
      </div>
    </header>
  );
}
