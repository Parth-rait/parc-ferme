import { useEffect, useMemo, useRef, useState } from "react";
import type { ApiClient } from "../api";
import {
  carryStartS,
  currentLap,
  displayClock,
  lapFraction,
  lapSeconds,
  parsePositions,
  positionsRequest,
  prefersReducedMotion,
  runLapClock,
  shouldAnimate,
  type MotionStatus,
  type PositionLap,
  type Speed,
} from "../trail";
import type { PositionSamplesPayload, RaceState } from "../types";

interface Got {
  raceId: string;
  cut: number;
  lap: PositionLap | null;
  payload: PositionSamplesPayload | null;
  at: number;
}

/** The measured position samples of the cut now shown (never another cut). Play may have read this lap
 * ahead (`peek`, exact race and cut only); otherwise it is fetched here. The previous lap's samples are
 * not cleared when the cut changes: they are simply not for this cut, and currentLap ignores them. */
function usePositions(client: ApiClient, raceId: string, cut: number, peek?: (raceId: string, cut: number) => PositionSamplesPayload | null) {
  const [got, setGot] = useState<Got | null>(null);
  const [problem, setProblem] = useState<{ cut: number; text: string } | null>(null);
  const buffered = useMemo(() => peek?.(raceId, cut) ?? null, [peek, raceId, cut]);
  const bufLap = useMemo(() => parsePositions(buffered, raceId, cut), [buffered, raceId, cut]);
  const useBuffered = buffered !== null && bufLap !== null;
  useEffect(() => {
    if (useBuffered) return; // read ahead by Play: nothing to fetch
    const req = positionsRequest(raceId, cut); // the cut shown, never another
    if (!req) return;
    const ctl = new AbortController();
    client
      .getPositions(req.raceId, req.cut, ctl.signal)
      .then((r) => {
        setProblem(null);
        setGot({ raceId: req.raceId, cut: req.cut, lap: parsePositions(r.data, req.raceId, req.cut), payload: r.data, at: performance.now() });
      })
      .catch((e) => {
        if (e instanceof DOMException && e.name === "AbortError") return;
        setProblem({ cut: req.cut, text: e instanceof Error ? e.message : "The position samples could not be read." });
      });
    return () => ctl.abort(); // a late answer to an earlier cut is dropped here, and again by currentLap
  }, [client, raceId, cut, useBuffered]);
  const fetched = got && got.raceId === raceId && got.cut === cut ? got : null;
  const lap = currentLap(useBuffered ? bufLap : (fetched?.lap ?? null), raceId, cut);
  const payload = lap ? (useBuffered ? buffered : (fetched?.payload ?? null)) : null;
  return {
    lap,
    payload,
    /** When the samples arrived; null for a lap that was read ahead (they were there from the first frame). */
    arrivedAt: lap && !useBuffered ? (fetched?.at ?? null) : null,
    fromBuffer: lap !== null && useBuffered,
    problem: problem && problem.cut === cut ? problem.text : null,
  };
}

export interface ReplayMotion {
  lap: PositionLap | null;
  payload: PositionSamplesPayload | null;
  problem: string | null;
  /** The lap time the cars are drawn at while Play animates; null = at rest (each car on its last sample). */
  tm: number | null;
  totalS: number;
  /** How far through the lap the clock is (0 to 1), or null at rest: the gap line's tip follows it. */
  frac: number | null;
}

/** One lap clock for everything that moves with Play (the map and the gap line). It lives above the
 * panels, so a lap change swaps data in the same frame and nothing unmounts. Between laps the clock keeps
 * its overshoot, the last frame stays on screen until the next lap is in, and a pause or scrub is at rest. */
export function useReplayMotion(p: {
  client: ApiClient;
  /** null while no race state is on screen: the hook then has nothing to read and returns an empty clock. */
  state: RaceState | null;
  playing: boolean;
  speed: Speed;
  onMotion?: (m: { cut: number; status: MotionStatus }) => void;
  peekPositions?: (raceId: string, cut: number) => PositionSamplesPayload | null;
}): ReplayMotion {
  const { client, state, playing } = p;
  const cut = state?.cut_lap ?? 0;
  const raceId = state?.race_id ?? "";
  const { lap, payload, arrivedAt, fromBuffer, problem } = usePositions(client, raceId, cut, p.peekPositions);

  // The cut shown before this one, and when this one appeared: a one-lap Play step animates, a scrub does not.
  const shownAt = useRef({ raceId, cut, from: null as number | null, at: performance.now(), opened: false });
  if (shownAt.current.cut !== cut || shownAt.current.raceId !== raceId) {
    // A race opens at lap 1 (App's OPEN_LAP); count that as a step from the start (lap 0) so the first Play
    // animates lap 1 itself instead of jumping on to lap 2. Display only: the cut shown is unchanged.
    const from = shownAt.current.raceId === raceId ? shownAt.current.cut : cut === 1 ? 0 : null;
    shownAt.current = { raceId, cut, from, at: performance.now(), opened: from === 0 && shownAt.current.raceId !== raceId };
  }
  const animated = useRef<string | null>(null);
  const carry = useRef(0);

  const [clock, setClock] = useState<{ key: string; t: number } | null>(null);
  const clockRef = useRef(clock);
  clockRef.current = clock;
  // Display only: where a lap was paused, so the cars stay where they were (and Play resumes from there)
  // instead of jumping back to rest. A scrub or a new cut changes the key, and the freeze no longer applies.
  const [frozen, setFrozen] = useState<{ key: string; t: number } | null>(null);
  const speedRef = useRef<number>(p.speed);
  speedRef.current = p.speed; // read every frame: a change mid-lap continues from the current time
  const motionRef = useRef(p.onMotion);
  motionRef.current = p.onMotion;

  const key = lap ? `${lap.raceId}:${lap.cut}` : null;
  const totalS = lap ? lapSeconds(lap) : 0;
  const animatable =
    lap !== null &&
    shouldAnimate({
      playing,
      reducedMotion: prefersReducedMotion(),
      fromCut: shownAt.current.from,
      toCut: lap.cut,
      // the opening lap waits for Play, not for its data, so its samples always count as ready
      waitedMs: fromBuffer || shownAt.current.opened ? 0 : arrivedAt === null ? Number.POSITIVE_INFINITY : arrivedAt - shownAt.current.at,
      hasSamples: lap.cars.length > 0,
    });

  useEffect(() => {
    const report = (status: MotionStatus) => motionRef.current?.({ cut, status });
    if (problem && playing) report("idle");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [problem, playing, cut]);

  useEffect(() => {
    const report = (status: MotionStatus) => motionRef.current?.({ cut, status });
    if (!playing) return;
    if (!lap || !key) {
      if (cut < 1) report("idle"); // the race has not started: nothing to animate, step on at once
      return;
    }
    if (!animatable) {
      carry.current = 0;
      report("idle");
      return;
    }
    if (animated.current === key) return; // this lap has run: its last frame stays
    animated.current = key;
    if (frozen && frozen.key === key) carry.current = frozen.t; // resume where the pause left the cars
    let running = true;
    report("running");
    const stop = runLapClock(
      { raf: (cb) => window.requestAnimationFrame(cb), caf: (id) => window.cancelAnimationFrame(id) },
      totalS, // the API's window length; sample times are real elapsed seconds
      () => speedRef.current,
      (t) => setClock({ key, t }),
      (over) => {
        running = false;
        carry.current = carryStartS(over); // the next lap carries on from here
        setClock({ key, t: totalS }); // hold the last frame: no reset between laps
        report("done");
      },
      carry.current,
    );
    return () => {
      stop(); // pause, scrub, a new cut or leaving the map
      if (running) {
        const last = clockRef.current;
        setFrozen(last && last.key === key ? { key, t: last.t } : null); // a pause holds the frame
        animated.current = null; // Play resumes this lap from the held frame (or its start after a scrub)
        carry.current = 0;
        report("idle");
      }
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, playing, animatable]);

  const held = !playing && frozen !== null && frozen.key === key ? frozen.t : null;
  const tm = key ? (held ?? displayClock({ playing, animatable, clock, key, startS: carry.current })) : null;
  return { lap, payload, problem, tm, totalS, frac: lapFraction(tm, totalS) };
}
