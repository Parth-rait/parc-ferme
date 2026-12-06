import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { createClient } from "./api";
import { defaultDecisionLap, latestDecisionStop } from "./auditor";
import type { AskRequest } from "./types";
import { racePicker } from "./charts";
import { AuditorPanel, type AuditorEntry } from "./components/AuditorPanel";
import { appendEntry, entryLabel } from "./thread";
import { decisionNoun } from "./auditor";
import { MiniPlayer, ReplayControls } from "./components/Controls";
import { ErrorBanner } from "./components/ErrorBanner";
import { Hero } from "./components/Hero";
import { HelpPanel } from "./components/Help";
import { TimingTower } from "./components/TimingTower";
import { TopBar } from "./components/TopBar";
import { useReplayMotion } from "./components/useReplayMotion";
import { MODE_VIEWS } from "./modes";
import type { ModeId } from "./modes/types";
import { createLapBuffer, prefetchTarget } from "./playbuffer";
import { loadSpeed, playStepDelayMs, prefersReducedMotion, saveSpeed, type MotionStatus, type Speed } from "./trail";
import { webglAvailable, type ViewMode } from "./replay3d";
import type { RaceEntry, RaceState } from "./types";

// The track stage (three.js) is its own chunk, loaded when a race is open, never with the page shell.
const TrackStage = lazy(() => import("./components/TrackStage"));

const TOWER_W = { collapsed: 210, open: 440 };
const DRAWER_W = 440;


/** The lap a race opens at: the first cut at which the track outline may be shown. */
const OPEN_LAP = 1;

function initialParams(): { race: string | null; lap: number } {
  try {
    const q = new URLSearchParams(window.location.search);
    // A race opens at lap 1, the first cut that may show the track (the outline is the leader's lap-1
    // samples, so it is hidden at lap 0 by the knowledge cut). Lap 0 stays reachable with the slider.
    const raw = q.get("lap");
    const lap = raw === null ? OPEN_LAP : Number(raw);
    return { race: q.get("race"), lap: Number.isInteger(lap) && lap >= 0 ? lap : OPEN_LAP };
  } catch {
    return { race: null, lap: OPEN_LAP };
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
  const [entries, setEntries] = useState<AuditorEntry[]>([]);
  const [pendingLabel, setPendingLabel] = useState<string | null>(null);
  const entryId = useRef(0);
  const addEntry = (e: AuditorEntry extends infer U ? (U extends AuditorEntry ? Omit<U, "id"> : never) : never) => setEntries((l) => appendEntry(l, { ...e, id: ++entryId.current } as AuditorEntry));
  const [busy, setBusy] = useState(false);
  /** Which Auditor request is in flight, so the drawer can say which one it is waiting for. */
  const [running, setRunning] = useState<"ask" | "judge" | null>(null);
  const [helpOpen, setHelpOpen] = useState(false);
  const [towerOpen, setTowerOpen] = useState(false);
  const [auditorOpen, setAuditorOpen] = useState(false);
  const [view, setView] = useState<ViewMode>("3d");
  const [resetSignal, setResetSignal] = useState(0);
  // Without WebGL the 2D map (Plotly) stays; so it does if the 3D scene cannot be made or loses its context.
  const [gl, setGl] = useState(() => webglAvailable());
  const [vw, setVw] = useState(() => (typeof window === "undefined" ? 1400 : window.innerWidth));
  const dialRef = useRef<HTMLButtonElement>(null);
  const drawerRef = useRef<HTMLDivElement>(null);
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
      replay: gl || mode === "replay", // the stage animates in every mode while it is mounted (the mini player)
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
  }, [playing, loading, state, requestedLap, total, mode, gl, motion, bufTick, raceId]);

  useEffect(() => {
    setDecisionOverride(null);
  }, [state?.cut_lap, pinned]);

  const cut = state?.cut_lap ?? requestedLap;
  const decisionLap = decisionOverride ?? (state ? defaultDecisionLap(state, pinned) : Math.max(1, cut - 2));

  const openRace = useCallback((id: string) => {
    setRaceId(id);
    setRequestedLap(OPEN_LAP);
    shownRef.current = null;
    setState(null);
    setPinned(null);
    setEntries([]);
    setPendingLabel(null);
    setPlaying(false);
  }, []);

  const onSeason = (s: number) => {
    setSeason(s);
    const first = racePicker(races).find((p) => p.season === s && p.openable);
    if (first) openRace(first.raceId);
  };

  const judge = async () => {
    if (!state || !pinned || !raceId) return;
    const label = entryLabel({ judge: { noun: decisionNoun(state, pinned, decisionLap), lap: decisionLap } });
    setBusy(true);
    setRunning("judge");
    setPendingLabel(label);
    try {
      const read = { raceId, cut: state.cut_lap, driver: pinned, decisionLap };
      try {
        const r = await client.decisionAudit({ race_id: raceId, driver: pinned, decision_lap: decisionLap, view_lap: state.cut_lap });
        addEntry({ kind: "audit", label, result: r.data, raw: r.raw, ms: r.ms, endpoint: r.endpoint, read });
      } catch (e) {
        addEntry({ kind: "error", label, error: e, endpoint: "/api/decision-audit", ms: null, read });
      }
    } finally {
      setBusy(false);
      setRunning(null);
      setPendingLabel(null);
    }
  };

  const ask = async (text: string) => {
    if (!raceId) return;
    const label = entryLabel({ question: text });
    setBusy(true);
    setRunning("ask");
    setPendingLabel(label);
    try {
      const read = { raceId, cut: state?.cut_lap ?? requestedLap, driver: pinned, decisionLap: null };
      try {
        // decision_lap: a hint for the backend (its field is being added to /api/ask); null when no driver is pinned or no judgeable stop
        const body: AskRequest & { decision_lap?: number | null } = {
          race_id: raceId,
          cut_lap: read.cut,
          question: text,
          driver: pinned ?? undefined,
          decision_lap: state && pinned ? latestDecisionStop(state, pinned) : null,
        };
        const r = await client.ask(body);
        addEntry({ kind: "ask", label, result: r.data, raw: r.raw, ms: r.ms, endpoint: r.endpoint, read });
        setQuestion("");
      } catch (e) {
        addEntry({ kind: "error", label, error: e, endpoint: "/api/ask", ms: null, read });
      }
    } finally {
      setBusy(false);
      setRunning(null);
      setPendingLabel(null);
    }
  };

  const View = MODE_VIEWS[mode];
  const replayMode = mode === "replay";
  const mini = !replayMode;

  // one lap clock for the stage, the map fallback and the gap line, above every mode: it never restarts on a mode change
  const replayMotion = useReplayMotion({ client, state, playing, speed, onMotion: setMotion, peekPositions });

  useEffect(() => {
    const on = () => setVw(window.innerWidth);
    window.addEventListener("resize", on);
    return () => window.removeEventListener("resize", on);
  }, []);

  // the page scrolls over the fixed stage: the scrim darkens as the first screen leaves
  useEffect(() => {
    const root = document.documentElement;
    if (!replayMode) {
      root.style.setProperty("--scrim", "0");
      return;
    }
    const on = () => root.style.setProperty("--scrim", Math.min(1, Math.max(0, window.scrollY / (window.innerHeight * 0.7))).toFixed(3));
    on();
    window.addEventListener("scroll", on, { passive: true });
    return () => window.removeEventListener("scroll", on);
  }, [replayMode]);

  // Escape closes Help first, then the Auditor drawer (and gives the focus back to the dial)
  useEffect(() => {
    const on = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      if (helpOpen) setHelpOpen(false);
      else if (auditorOpen) {
        setAuditorOpen(false);
        dialRef.current?.focus();
      }
    };
    window.addEventListener("keydown", on);
    return () => window.removeEventListener("keydown", on);
  }, [helpOpen, auditorOpen]);
  useEffect(() => {
    window.scrollTo(0, 0);
  }, [mode]);
  useEffect(() => {
    if (auditorOpen) drawerRef.current?.focus();
  }, [auditorOpen]);

  const layout = useMemo(
    () =>
      mini
        ? { mode: "mini" as const, insetLeft: 0, insetRight: 0, insetTop: 0, insetBottom: 0 }
        : {
            mode: "full" as const,
            insetLeft: 20 + (towerOpen ? TOWER_W.open : TOWER_W.collapsed) + 24,
            insetRight: auditorOpen && vw >= 1100 ? DRAWER_W + 44 : 0,
            insetTop: 290, // nav + race title + lap line + weather line: the track is framed below them
            insetBottom: 104,
          },
    [mini, towerOpen, auditorOpen, vw],
  );
  const raceName = races.find((r) => r.race_id === raceId)?.name ?? null;
  const onLap = (n: number) => {
    setPlaying(false);
    setRequestedLap(n);
  };
  const onPlay = () => setPlaying((p) => !p);
  const showStage = !!state && gl;

  return (
    <div
      className={`app${mini ? " mini" : ""}${auditorOpen ? " auditor-open" : ""}`}
      style={{ "--tower-w": `${towerOpen ? TOWER_W.open : TOWER_W.collapsed}px` } as React.CSSProperties}
    >
      <a className="skip" href="#workspace">
        Skip to the workspace
      </a>
      {showStage && (
        <div className="stage-host" data-testid="stage-host" aria-label="Track replay at the cut">
          <Suspense fallback={null}>
            <TrackStage state={state} pinned={pinned} onPin={setPinned} motion={replayMotion} view={view} layout={layout} resetSignal={resetSignal} onUnavailable={() => setGl(false)} />
          </Suspense>
          {mini && <MiniPlayer title={(raceName ?? "").toUpperCase()} playing={playing} onPlay={onPlay} canPlay={state !== null} requestedLap={requestedLap} maxLap={total} onLap={onLap} onExpand={() => setMode("replay")} />}
        </div>
      )}
      <div className="atmos" aria-hidden="true" />
      <div className="scrim" aria-hidden="true" />
      <TopBar
        races={races}
        season={season}
        raceId={raceId}
        onSeason={onSeason}
        onRace={openRace}
        requestedLap={requestedLap}
        maxLap={total}
        lockedLap={state ? state.cut_lap : null}
        loading={loading}
        redrawMs={redrawMs}
        mode={mode}
        onMode={setMode}
        helpOpen={helpOpen}
        onHelp={() => setHelpOpen((o) => !o)}
      />
      {helpOpen && <HelpPanel onClose={() => setHelpOpen(false)} />}
      <ErrorBanner error={error} onDismiss={() => setError(null)} />
      <main className="page">
        {replayMode && <Hero raceName={raceName} season={season} state={state} pinned={pinned} requestedLap={requestedLap} loading={loading} maxLap={total} />}
        <div className="workspace" id="workspace" tabIndex={-1}>
          {state ? (
            <View
              client={client}
              raceId={state.race_id}
              cutLap={state.cut_lap}
              state={state}
              pinned={pinned}
              onPin={setPinned}
              decisionLap={decisionLap}
              onDecisionLap={setDecisionOverride}
              setMode={setMode}
              playing={playing}
              speed={speed}
              motion={replayMotion}
              gl={gl}
              view={view}
              onView={setView}
            />
          ) : (
            <p className="muted empty-note">{loading ? "Loading the race state..." : raceId ? "No state loaded." : "Choose a race."}</p>
          )}
        </div>
      </main>
      {state && (
        <TimingTower
          state={state}
          pinned={pinned}
          onPin={setPinned}
          decisionLap={decisionLap}
          onDecisionLap={setDecisionOverride}
          onJudge={() => {
            setAuditorOpen(true);
            void judge();
          }}
          onWhatIf={() => setMode("whatif")}
          onAsk={() => {
            setAuditorOpen(true);
            void ask(question.trim() || `What should ${pinned} do?`);
          }}
          busy={busy}
          open={towerOpen}
          onToggle={() => setTowerOpen((o) => !o)}
        />
      )}
      {replayMode && (
        <ReplayControls
          playing={playing}
          onPlay={onPlay}
          canPlay={state !== null}
          speed={speed}
          onSpeed={setSpeed}
          requestedLap={requestedLap}
          maxLap={total}
          onLap={onLap}
          view={view}
          onView={setView}
          onReset={() => setResetSignal((n) => n + 1)}
          scene={showStage}
        />
      )}
      <div
        className={auditorOpen ? "drawer glass open" : "drawer glass"}
        ref={drawerRef}
        tabIndex={-1}
        role="dialog"
        aria-label="Auditor"
        aria-hidden={!auditorOpen}
        data-testid="auditor-drawer"
        {...(auditorOpen ? {} : ({ inert: "" } as object))}
      >
        <div className="drawer-head">
          <div className="drawer-head-r">
            <h2>Auditor</h2>
            <button
              className="cap small"
              onClick={() => {
                setAuditorOpen(false);
                dialRef.current?.focus();
              }}
              data-testid="auditor-close"
            >
              Close
            </button>
          </div>
          <div className="drawer-ctx">
            <span>{raceName ?? "No race open"}</span>
            <span>cut after lap {cut}</span>
            {pinned && <span>{pinned} pinned</span>}
          </div>
        </div>
        <div className="drawer-body">
          <AuditorPanel
            client={client}
            state={state}
            entries={entries}
            pendingLabel={pendingLabel}
            busy={busy}
            running={running}
            pinned={pinned}
            decisionLap={decisionLap}
            raceId={raceId}
            question={question}
            onQuestion={setQuestion}
            onDecisionLap={setDecisionOverride}
            onAsk={() => ask(question.trim())}
            onJudge={judge}
          />
        </div>
      </div>
      <div className="ask-dial">
        <button ref={dialRef} className="dial" onClick={() => setAuditorOpen((o) => !o)} aria-expanded={auditorOpen} aria-label="Ask: open the Auditor drawer" title="Open the Auditor drawer" data-testid="ask-dial">
          <span className="dial-ring" aria-hidden="true" />
          <span className="dial-core" aria-hidden="true">
            {auditorOpen ? "×" : "ASK"}
          </span>
        </button>

      </div>
    </div>
  );
}
