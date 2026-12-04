import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { createClient } from "./api";
import { defaultDecisionLap } from "./auditor";
import { racePicker } from "./charts";
import { AuditorPanel, type AuditorEntry } from "./components/AuditorPanel";
import { ErrorBanner } from "./components/ErrorBanner";
import { HelpPanel } from "./components/Help";
import { TimingTower } from "./components/TimingTower";
import { TopBar } from "./components/TopBar";
import { MODE_VIEWS } from "./modes";
import type { ModeId } from "./modes/types";
import { createLapBuffer, prefetchTarget } from "./playbuffer";
import { loadSpeed, playStepDelayMs, prefersReducedMotion, saveSpeed, type MotionStatus, type Speed } from "./trail";
import type { RaceEntry, RaceState } from "./types";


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
  const [speed, setSpeedState] = useState<Speed>(() => loadSpeed());
  const [motion, setMotion] = useState<{ cut: number; status: MotionStatus } | null>(null);
  // Play reads one lap ahead into this buffer (src/playbuffer.ts); it is never drawn until its cut is the shown cut.
  const buffer = useRef(createLapBuffer());
  const [bufTick, setBufTick] = useState(0);
  const shownRef = useRef<RaceState | null>(null); // the state on screen, kept in step with `state`
  const playStart = useRef<number | null>(null);
  const peekPositions = useCallback((rid: string, c: number) => buffer.current.positions(rid, c), []);
  const setSpeed = useCallback((s: Speed) => {
    setSpeedState(s);
    saveSpeed(s);
  }, []);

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
    const on = shownRef.current;
    if (on && on.race_id === raceId && on.cut_lap === requestedLap) {
      setLoading(false); // Play already put this cut on screen from the read-ahead buffer
      return;
    }
    const ctl = new AbortController();
    setLoading(true);
    t0.current = performance.now();
    const started = t0.current;
    client
      .getRaceState(raceId, requestedLap, ctl.signal)
      .then((r) => {
        shownRef.current = r.data;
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
  const shownCut = state && state.race_id === raceId ? state.cut_lap : null;

  // Read the next lap ahead while a lap animates: only while playing, one lap, never past the last lap. A
  // pause, a scrub, a new cut or a new race clears the buffer. Each request carries its own cut to the API.
  useEffect(() => {
    const b = buffer.current;
    const target = prefetchTarget({ playing, raceId, shownCut, requestedCut: requestedLap, total });
    if (!raceId || shownCut === null || target === null) {
      b.clear();
      return;
    }
    b.anchor(raceId, shownCut, target);
    if (b.ready(raceId, target)) return;
    const ctl = new AbortController();
    const settle = (kind: "state" | "positions") => (e: unknown) => {
      if (e instanceof DOMException && e.name === "AbortError") return;
      b.fail(raceId, target, kind);
      setBufTick((t) => t + 1);
    };
    if (!b.state(raceId, target)) {
      client
        .getRaceState(raceId, target, ctl.signal)
        .then((r) => {
          b.putState(raceId, target, r.data);
          setBufTick((t) => t + 1);
        })
        .catch(settle("state"));
    }
    if (!b.positions(raceId, target)) {
      client
        .getPositions(raceId, target, ctl.signal)
        .then((r) => {
          b.putPositions(raceId, target, r.data);
          setBufTick((t) => t + 1);
        })
        .catch(settle("positions"));
    }
    return () => ctl.abort();
  }, [client, raceId, playing, shownCut, requestedLap, total]);

  useEffect(() => {
    playStart.current = playing ? requestedLap : null;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [playing]);

  useEffect(() => {
    if (!playing || loading || !state || state.cut_lap !== requestedLap) return;
    if (requestedLap >= total) {
      setPlaying(false);
      return;
    }
    const next = requestedLap + 1;
    // Real time: in Replay the next lap starts the moment this lap's animation is done, if its data is in the buffer.
    const wait = playStepDelayMs({
      replay: mode === "replay",
      reducedMotion: prefersReducedMotion(),
      status: motion && motion.cut === requestedLap ? motion.status : "none",
      ready: !!raceId && buffer.current.ready(raceId, next),
      first: playStart.current === requestedLap,
    });
    if (wait === null) return;
    const id = window.setTimeout(() => {
      // The buffered lap goes on screen in one step (state and samples together); no loading state in between.
      const b = buffer.current;
      const st = raceId ? b.state(raceId, next) : null;
      if (raceId && st) {
        b.commit(raceId, next);
        shownRef.current = st;
        setState(st);
      }
      setRequestedLap(next);
    }, wait);
    return () => window.clearTimeout(id);
  }, [playing, loading, state, requestedLap, total, mode, motion, bufTick, raceId]);

  useEffect(() => setDecisionOverride(null), [state?.cut_lap, pinned]);

  const cut = state?.cut_lap ?? requestedLap;
  const decisionLap = decisionOverride ?? (state ? defaultDecisionLap(state, pinned) : Math.max(1, cut - 2));

  const openRace = useCallback((id: string) => {
    setRaceId(id);
    setRequestedLap(0);
    shownRef.current = null;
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
        speed={speed}
        onSpeed={setSpeed}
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
            <View client={client} raceId={state.race_id} cutLap={state.cut_lap} state={state} pinned={pinned} onPin={setPinned} decisionLap={decisionLap} onDecisionLap={setDecisionOverride} setMode={setMode} playing={playing} speed={speed} onMotion={setMotion} peekPositions={peekPositions} />
          ) : (
            <p className="muted">{loading ? "Loading the race state..." : raceId ? "No state loaded." : "Choose a race."}</p>
          )}
        </div>
        <div className="right">
          <AuditorPanel
            client={client}
            state={state}
            entry={entry}
            busy={busy}
            pinned={pinned}
            decisionLap={decisionLap}
            cutLap={cut}
            raceId={raceId}
            question={question}
            onQuestion={setQuestion}
            onDecisionLap={setDecisionOverride}
            onAsk={() => ask(question.trim())}
            onJudge={judge}
          />
        </div>
      </main>
    </div>
  );
}
