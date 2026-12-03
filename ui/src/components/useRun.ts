import { useEffect, useRef, useState } from "react";
import type { ApiResult } from "../api";

/** One finished call: what was asked, and what came back. */
export interface Run<B, T> {
  body: B;
  result: ApiResult<T>;
}

// The last run of each kind survives a switch between modes (the calls take seconds to a minute).
const memory = new Map<string, Run<unknown, unknown>>();

/** Runs one API call at a time, aborts it when the view goes away, counts seconds while it runs and
 * keeps the last result of its `kind` for when the person comes back to the mode. */
export function useRun<B, T>(kind: string, call: (body: B, signal: AbortSignal) => Promise<ApiResult<T>>) {
  const [run, setRun] = useState<Run<B, T> | null>((memory.get(kind) as Run<B, T> | undefined) ?? null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [seconds, setSeconds] = useState(0);
  const ctl = useRef<AbortController | null>(null);

  useEffect(() => () => ctl.current?.abort(), []);
  useEffect(() => {
    if (!busy) return;
    setSeconds(0);
    const id = window.setInterval(() => setSeconds((s) => s + 1), 1000);
    return () => window.clearInterval(id);
  }, [busy]);

  const start = async (body: B) => {
    ctl.current?.abort();
    const c = new AbortController();
    ctl.current = c;
    setBusy(true);
    setError(null);
    try {
      const result = await call(body, c.signal);
      const next = { body, result };
      memory.set(kind, next as Run<unknown, unknown>);
      setRun(next);
    } catch (e) {
      if (e instanceof DOMException && e.name === "AbortError") return;
      setError(e);
    } finally {
      if (ctl.current === c) setBusy(false);
    }
  };
  return { run, error, busy, seconds, start, clearError: () => setError(null) };
}
