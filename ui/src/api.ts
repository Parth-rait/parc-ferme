// The typed fetch layer. Request and error types come from src/api.gen.ts (generated from
// ui/openapi.json), so a change to the API breaks the build here. The payloads the schema types as
// `Any` are typed by hand in src/types.ts.

import type { components } from "./api.gen";
import type {
  AskResult,
  CompareResponse,
  DecisionAuditResult,
  MetricsResponse,
  PositionSamplesPayload,
  RaceEntry,
  RaceState,
  WhatIfResult,
} from "./types";

type Schemas = components["schemas"];

export const DEFAULT_API_URL = "http://localhost:8000";
export const START_API_HINT =
  "Start the API: uv run --extra track-a uvicorn parc.api.app:app --port 8000";

export function apiBaseFromEnv(): string {
  return normaliseBase(import.meta.env.VITE_API_URL ?? DEFAULT_API_URL);
}

export function normaliseBase(base: string): string {
  return base.replace(/\/+$/, "");
}

export function buildUrl(
  base: string,
  path: string,
  params?: Record<string, string | number | undefined>,
): string {
  const url = normaliseBase(base) + path;
  if (!params) return url;
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined) q.set(k, String(v));
  const qs = q.toString();
  return qs ? `${url}?${qs}` : url;
}

/** A failed call: the API's structured `{code, message, hint}`, or a stand-in when there is none. */
export class ApiError extends Error {
  readonly code: string;
  readonly hint: string;
  readonly status: number;
  readonly endpoint: string;
  constructor(init: { code: string; message: string; hint: string; status: number; endpoint: string }) {
    super(init.message);
    this.name = "ApiError";
    this.code = init.code;
    this.hint = init.hint;
    this.status = init.status;
    this.endpoint = init.endpoint;
  }
}

/** What every call returns: the typed payload, the raw JSON (for "Under the hood"), the latency. */
export interface ApiResult<T> {
  data: T;
  raw: unknown;
  ms: number;
  endpoint: string;
}

type ErrorShape = Schemas["ErrorBody"];

function isErrorBody(x: unknown): x is ErrorShape {
  if (typeof x !== "object" || x === null) return false;
  const o = x as Record<string, unknown>;
  return typeof o.code === "string" && typeof o.message === "string" && typeof o.hint === "string";
}

export type FetchLike = typeof fetch;

export function createClient(baseUrl: string = apiBaseFromEnv(), fetchImpl?: FetchLike) {
  const base = normaliseBase(baseUrl);
  const doFetch: FetchLike = fetchImpl ?? ((...a) => fetch(...a));

  async function call<T>(
    path: string,
    opts: { params?: Record<string, string | number | undefined>; body?: unknown; signal?: AbortSignal } = {},
  ): Promise<ApiResult<T>> {
    const url = buildUrl(base, path, opts.params);
    const init: RequestInit =
      opts.body === undefined
        ? { method: "GET", signal: opts.signal }
        : {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(opts.body),
            signal: opts.signal,
          };
    const t0 = performance.now();
    let res: Response;
    try {
      res = await doFetch(url, init);
    } catch (e) {
      if (e instanceof DOMException && e.name === "AbortError") throw e;
      throw new ApiError({
        code: "NETWORK",
        message: `Cannot reach the API at ${base}.`,
        hint: START_API_HINT,
        status: 0,
        endpoint: path,
      });
    }
    const text = await res.text();
    const ms = performance.now() - t0;
    let parsed: unknown;
    try {
      parsed = JSON.parse(text);
    } catch {
      parsed = undefined;
    }
    if (!res.ok) {
      if (isErrorBody(parsed)) {
        throw new ApiError({ ...parsed, status: res.status, endpoint: path });
      }
      throw new ApiError({
        code: `HTTP_${res.status}`,
        message: `The API answered ${res.status} without a structured error.`,
        hint: "Check the API log; see /openapi.json for the endpoints.",
        status: res.status,
        endpoint: path,
      });
    }
    if (parsed === undefined) {
      throw new ApiError({
        code: "BAD_RESPONSE",
        message: "The API answered with something that is not JSON.",
        hint: "Check that VITE_API_URL points at the Parc Ferme API.",
        status: res.status,
        endpoint: path,
      });
    }
    return { data: parsed as T, raw: parsed, ms, endpoint: path };
  }

  return {
    baseUrl: base,
    getRaces: (signal?: AbortSignal) => call<RaceEntry[]>("/api/races", { signal }),
    getRaceState: (raceId: string, cutLap: number, signal?: AbortSignal) =>
      call<RaceState>("/api/race/state", { params: { race_id: raceId, cut_lap: cutLap }, signal }),
    getPositions: (raceId: string, cutLap: number, signal?: AbortSignal) =>
      call<PositionSamplesPayload>("/api/race/positions", { params: { race_id: raceId, cut_lap: cutLap }, signal }),
    compare: (body: Schemas["CompareRequest"], signal?: AbortSignal) =>
      call<CompareResponse>("/api/race/compare", { body, signal }),
    whatIf: (body: Schemas["WhatIfRequest"], signal?: AbortSignal) =>
      call<WhatIfResult>("/api/what-if", { body, signal }),
    decisionAudit: (body: Schemas["DecisionAuditRequest"], signal?: AbortSignal) =>
      call<DecisionAuditResult>("/api/decision-audit", { body, signal }),
    ask: (body: Schemas["AskRequest"]) => call<AskResult>("/api/ask", { body }),
    getMetrics: () => call<MetricsResponse>("/metrics"),
    health: () => call<Schemas["HealthResponse"]>("/health"),
  };
}

export type ApiClient = ReturnType<typeof createClient>;
