import { useMemo } from "react";
import { statusChip, towerRows, weatherLine, type Cell } from "../charts";
import { driverColours, stateDriverCodes } from "../palette";
import type { RaceState } from "../types";
import { EvidenceTag, ModeTag } from "./Evidence";

/** Flip-style digits: one card per character; a card whose character changed replays the flip. */
export function Flip({ text, label }: { text: string; label: string }) {
  return (
    <div className="flip" role="img" aria-label={`${label}: ${text}`}>
      {[...text].map((ch, i) => {
        const sep = ch === "." || ch === ":" || ch === "+" || ch === " " || ch === "-" || ch === "s";
        return (
          <span key={`${i}:${ch}`} className={`fd${sep ? " sep" : ""}${ch === "P" ? " pre" : ""}${sep ? "" : " flipping"}`} aria-hidden="true">
            <i>{ch === " " ? " " : ch}</i>
          </span>
        );
      })}
    </div>
  );
}

function Tags({ cell }: { cell: Cell | undefined }) {
  return (
    <div className="rd-tags">
      <EvidenceTag evidence={cell?.evidence} />
      <ModeTag mode={cell?.mode} />
    </div>
  );
}

/** The track status at the cut and the weather at the cut, as the API sent them. Each value carries its evidence word. */
function StatusStrip({ state }: { state: RaceState }) {
  const chip = statusChip(state);
  const parts = weatherLine(state);
  return (
    <div className="ts-strip" data-testid="ts-strip">
      {chip && (
        <span className="ts-chip" title={chip.title} data-testid="ts-chip">
          {chip.text}
          {chip.evidence && <EvidenceTag evidence={chip.evidence} />}
        </span>
      )}
      <span className="ts-weather" data-testid="ts-weather">
        {parts.map((p) => (
          <span key={p.label} className="ts-wx">
            {p.label} <b className="num">{p.text}</b>
            {p.evidence && <EvidenceTag evidence={p.evidence} />}
            {p.mode && <ModeTag mode={p.mode} />}
          </span>
        ))}
      </span>
    </div>
  );
}

/** The first viewport of Replay: the race title, the lap line, and the pinned car's position and gap as flip digits.
 * Every value is a cell of the API's timing tower, shown as the API sent it, with its evidence word and mode. */
export function Hero(p: {
  raceName: string | null;
  season: number | null;
  state: RaceState | null;
  pinned: string | null;
  requestedLap: number;
  loading: boolean;
  maxLap: number;
}) {
  const { state, pinned } = p;
  const rows = useMemo(() => (state ? towerRows(state) : []), [state]);
  const colours = useMemo(() => (state ? driverColours(stateDriverCodes(state)) : {}), [state]);
  const row = pinned ? rows.find((r) => r.driver === pinned) : undefined;
  const cell = (key: string) => row?.cells.find((c) => c.key === key);
  const pos = cell("order");
  const gap = cell("gap_to_leader");
  const notTimed = row?.kind === "not_yet_timed";
  const posText = pos ? (/^\d+$/.test(pos.text) ? `P${pos.text}` : pos.text) : "—";
  return (
    <section className="hero" aria-label="Race" data-testid="hero">
      <div className="hero-title">
        <p className="eyebrow">
          {p.season ?? ""} &middot; Track replay at the cut
        </p>
        <h1 className="race-title" data-testid="race-title">
          {p.raceName ?? "Choose a race"}
        </h1>
        <div className="stage-line">
          <span className="lap-pill num" data-testid="hero-lap">
            {state ? `Lap ${p.loading ? p.requestedLap : state.cut_lap} of ${p.maxLap}` : "NO RACE OPEN"}
          </span>
        </div>
        {state && <StatusStrip state={state} />}
        {state && state.cut_lap < 1 && !p.loading && (
          <p className="not-started" data-testid="hero-not-started">
            <span className="dot" aria-hidden="true" />
            The race has not started. The track and the cars appear once lap 1 has ended: press Play or move the lap slider.
          </p>
        )}
      </div>
      <div className="hero-read" aria-live="polite" data-testid="hero-read">
        {state && pinned && row ? (
          <>
            <div className="rd" data-testid="hero-pos">
              <div className="rd-l">
                <span className="colour-chip" style={{ background: colours[pinned] }} aria-hidden="true" />
                <span className="code">{pinned}</span>
                <span>Position</span>
              </div>
              <Flip text={notTimed ? "—" : posText} label="Position" />
              {notTimed ? <p className="none">{row.text}</p> : <Tags cell={pos} />}
            </div>
            {!notTimed && (
              <div className="rd" data-testid="hero-gap">
                <div className="rd-l">
                  <span>Gap to leader</span>
                </div>
                <Flip text={gap?.text ?? "—"} label="Gap to leader" />
                <Tags cell={gap} />
              </div>
            )}
          </>
        ) : state ? (
          <p className="none">Pin a car in the timing tower to read its position and gap here.</p>
        ) : null}
      </div>
    </section>
  );
}
