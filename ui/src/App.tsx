import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { createClient } from "./api";
import { racePicker } from "./charts";
import { AuditorPanel, type AuditorEntry } from "./components/AuditorPanel";
import { ErrorBanner } from "./components/ErrorBanner";
import { HelpPanel } from "./components/Help";
import { TimingTower } from "./components/TimingTower";
import { TopBar } from "./components/TopBar";
import { MODE_VIEWS } from "./modes";
import type { ModeId } from "./modes/types";
import type { RaceEntry, RaceState } from "./types";

const STEP_MS = 600; // pause between laps while playing, after the previous lap has been drawn

function initialParams(): { race: string | null; lap: number } {
  try {
    const q = new URLSearchParams(window.location.search);
    const lap = Number(q.get("lap"));
    return { race: q.get("race"), lap: Number.isInteger(lap) && lap >= 0 ? lap : 0 };
  } catch {
    return { race: null, lap: 0 };
  }
}

export function App() {
  const client = useMemo(() => createClient(), []);
  const init = useRef(initialParams());

  const [races, setRaces] = useState<RaceEntry[]>([]);
  const [season, setSeason] = useState<number | null>(null);
  const [raceId, setRaceId] = useState<string | null>(null);
  const [requestedLap, setRequestedLap] = useState(init.current.lap);
  const [state, setState] = useState<RaceState | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [loading, setLoading] = useState(false);
  const [redrawMs, setRedrawMs] = useState<number | null>(null);
  const [playing, setPlaying] = useState(false);
  const [mode, setMode] = useState<ModeId>("replay");
  const [pinned, setPinned] = useState<string | null>(null);
  const [decisionOverride, setDecisionOverride] = useState<number | null>(null);
  const [question, setQuestion] = useState("");
  const [entry, setEntry] = useState<AuditorEntry | null>(null);
  const [busy, setBusy] = useState(false);
  const [helpOpen, setHelpOpen] = useState(false);

  // ---- the race list
  useEffect(() => {
    const ctl = new AbortController();
    client
      .getRaces(ctl.signal)
      .then((r) => {
        setRaces(r.data);
        const picks = racePicker(r.data);
        const wanted = picks.find((p) => p.raceId === init.current.race && p.openable);
        const first = wanted ?? picks.find((p) => p.openable && p.season === 2024) ?? picks.find((p) => p.openable);
        if (first) {
          setSeason(first.season);
          setRaceId(first.raceId);
        }
      })
      .catch((e) => {
        if (!(e instanceof DOMException)) setError(e);
      });
    return () => ctl.abort();
  }, [client]);

  // ---- the race state at the requested cut
  const t0 = useRef(0);
  useEffect(() => {
    if (!raceId) return;
    const ctl = new AbortController();
    setLoading(true);
    t0.current = performance.now();
    const started = t0.current;
    client
      .getRaceState(raceId, requestedLap, ctl.signal)
      .then((r) => {
        setState(r.data);
        setError(null);
        setLoading(false);
        // the redraw: from the request to the next painted frames
        requestAnimationFrame(() =>
          requestAnimationFrame(() => {
            const ms = performance.now() - started;
            console.log(`[redraw] ${raceId} lap ${requestedLap}: ${ms.toFixed(0)} ms (API ${r.ms.toFixed(0)} ms)`);
            setRedrawMs(ms);
          }),
        );
      })
      .catch((e) => {
        if (e instanceof DOMException && e.name === "AbortError") return;
        setError(e);
        setLoading(false);
        setPlaying(false);
      });
    return () => ctl.abort();
  }, [client, raceId, requestedLap]);

  // keep the address in step, so a view can be linked
  useEffect(() => {
    if (!raceId) return;
    try {
      const q = new URLSearchParams({ race: raceId, lap: String(requestedLap) });
      window.history.replaceState(null, "", `?${q.toString()}`);
    } catch {
      /* a sandboxed frame may refuse; the page works without it */
    }
  }, [raceId, requestedLap]);

  // ---- play: one lap per step, redrawn from the API
  const total = state ? Number(state.race_laps.figure.value) : 0;
  useEffect(() => {
    if (!playing || loading || !state || state.cut_lap !== requestedLap) return;
    if (requestedLap >= total) {
      setPlaying(false);
      return;
    }
    const id = window.setTimeout(() => setRequestedLap((l) => l + 1), STEP_MS);
    return () => window.clearTimeout(id);
  }, [playing, loading, state, requestedLap, total]);

  useEffect(() => setDecisionOverride(null), [state?.cut_lap]);

  const cut = state?.cut_lap ?? requestedLap;
  const decisionLap = decisionOverride ?? Math.max(1, cut - 2);

  const openRace = useCallback((id: string) => {
    setRaceId(id);
    setRequestedLap(0);
    setState(null);
    setPinned(null);
    setEntry(null);
    setPlaying(false);
  }, []);

  const onSeason = (s: number) => {
    setSeason(s);
    const first = racePicker(races).find((p) => p.season === s && p.openable);
    if (first) openRace(first.raceId);
  };

  const judge = async () => {
    if (!state || !pinned || !raceId) return;
    setBusy(true);
    try {
      const read = { raceId, cut: state.cut_lap, driver: pinned, decisionLap };
      try {
        const r = await client.decisionAudit({ race_id: raceId, driver: pinned, decision_lap: decisionLap, view_lap: state.cut_lap });
        setEntry({ kind: "audit", result: r.data, raw: r.raw, ms: r.ms, endpoint: r.endpoint, read });
      } catch (e) {
        setEntry({ kind: "error", error: e, endpoint: "/api/decision-audit", ms: null, read });
      }
    } finally {
      setBusy(false);
    }
  };

  const ask = async (text: string) => {
    if (!raceId) return;
    setBusy(true);
    try {
      const read = { raceId, cut: state?.cut_lap ?? requestedLap, driver: pinned, decisionLap: null };
      try {
        const r = await client.ask({ race_id: raceId, cut_lap: read.cut, question: text, driver: pinned ?? undefined });
        setEntry({ kind: "ask", result: r.data, raw: r.raw, ms: r.ms, endpoint: r.endpoint, read });
      } catch (e) {
        setEntry({ kind: "error", error: e, endpoint: "/api/ask", ms: null, read });
      }
    } finally {
      setBusy(false);
    }
  };

  const View = MODE_VIEWS[mode];

  return (
    <div className="app">
      <TopBar
        races={races}
        season={season}
        raceId={raceId}
        onSeason={onSeason}
        onRace={openRace}
        playing={playing}
        onPlay={() => setPlaying((p) => !p)}
        requestedLap={requestedLap}
        maxLap={total}
        onLap={(n) => {
          setPlaying(false);
          setRequestedLap(n);
        }}
        lockedLap={state ? state.cut_lap : null}
        loading={loading}
        redrawMs={redrawMs}
        mode={mode}
        onMode={setMode}
        canPlay={state !== null}
        helpOpen={helpOpen}
        onHelp={() => setHelpOpen((o) => !o)}
      />
      {helpOpen && <HelpPanel onClose={() => setHelpOpen(false)} />}
      <ErrorBanner error={error} onDismiss={() => setError(null)} />
      <main className="main">
        <div className="left">
          {state && (
            <TimingTower
              state={state}
              pinned={pinned}
              onPin={setPinned}
              decisionLap={decisionLap}
              onDecisionLap={setDecisionOverride}
              onJudge={judge}
              onWhatIf={() => setMode("whatif")}
              onAsk={() => ask(question.trim() || `What should ${pinned} do?`)}
              busy={busy}
            />
          )}
        </div>
        <div className="centre">
          {state ? (
            <View client={client} raceId={state.race_id} cutLap={state.cut_lap} state={state} pinned={pinned} onPin={setPinned} decisionLap={decisionLap} onDecisionLap={setDecisionOverride} setMode={setMode} />
          ) : (
            <p className="muted">{loading ? "Loading the race state..." : raceId ? "No state loaded." : "Choose a race."}</p>
          )}
        </div>
        <div className="right">
          <AuditorPanel
            client={client}
            entry={entry}
            busy={busy}
            pinned={pinned}
            decisionLap={decisionLap}
            cutLap={cut}
            raceId={raceId}
            question={question}
            onQuestion={setQuestion}
            onAsk={() => ask(question.trim())}
            onJudge={judge}
          />
        </div>
      </main>
    </div>
  );
}
