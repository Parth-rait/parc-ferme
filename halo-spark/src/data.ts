// Loads the evidence Halo Spark shows: the pinned, hash-checked files shipped with the page, and the
// Rust platform's live API when it is running. It never fabricates a fallback figure: a source that
// cannot be read or verified is reported as unavailable.
import { PINS, sha256Hex, summarizeComparison, classifyLaps, ggvSeries, trackOutline, COMPARISON_GRAPH, COMPARISON_SCHEMA } from "./evidence.mjs";
import type { ComparisonSummary, TrackOutline } from "./evidence.mjs";

export type Json = Record<string, any>;

export async function fetchVerified(url: string, pin: string): Promise<Json> {
  const response = await fetch(url);
  if (!response.ok) throw new Error(`${url} is missing (${response.status})`);
  const text = await response.text();
  const hex = await sha256Hex(text);
  if (hex !== pin) throw new Error(`${url} does not match its pinned SHA-256`);
  return JSON.parse(text);
}

export type Recorded = {
  comparison: ComparisonSummary;
  laps: ReturnType<typeof classifyLaps>;
  ggv: ReturnType<typeof ggvSeries>;
  sha256: string;
  /** The Lab graph catalog exactly as this artifact's run pinned it (configuration.graph_catalog). */
  catalog: Json | null;
};

export async function loadRecorded(step: (label: string) => void): Promise<Recorded> {
  step("Verifying the recorded comparison");
  const artifact = await fetchVerified("/data/qss_world_comparison.json", PINS.comparison);
  const comparison = summarizeComparison(artifact);
  step("Verifying the World laps");
  // The laps file must be the exact file the comparison's own run pinned.
  const recordedLaps = Object.entries(comparison.sourceFiles).find(([path]) => path.endsWith("world_run/export/laps.json"));
  if (recordedLaps?.[1] !== `sha256:${PINS.laps}`) throw new Error("the comparison does not pin this laps file");
  const laps = classifyLaps((await fetchVerified("/data/world-laps-catalunya-ref.json", PINS.laps)) as unknown as unknown[], comparison.world.lapNumber);
  step("Verifying the World GGV capability");
  const ggv = ggvSeries(await fetchVerified("/data/world-ggv-capability.json", PINS.ggv));
  const catalogPin = String(artifact.configuration?.graph_catalog ?? "").replace(/^sha256:/, "");
  const catalog = catalogPin ? await fetchVerified("/data/lab-graph-catalog.json", catalogPin).catch(() => null) : null;
  return { comparison, laps, ggv, sha256: `sha256:${PINS.comparison}`, catalog };
}

/** The World's own circuit, RISE Motordrome, checked against its pin. */
export const loadOutline = async (): Promise<TrackOutline> => trackOutline(await fetchVerified("/data/rise-motordrome-outline.json", PINS.riseOutline));

/**
 * One of the repo's own explainer pages, checked against its pin and handed to an iframe as a blob URL,
 * so the frame can only ever show the exact bytes that were pinned.
 */
export async function loadApp(name: "car" | "ers"): Promise<string> {
  const pin = name === "car" ? PINS.carApp : PINS.ersApp;
  const response = await fetch(`/apps/${name}.html`);
  if (!response.ok) throw new Error(`/apps/${name}.html is missing (${response.status})`);
  const text = await response.text();
  if ((await sha256Hex(text)) !== pin) throw new Error(`/apps/${name}.html does not match its pinned SHA-256`);
  return URL.createObjectURL(new Blob([text], { type: "text/html" }));
}

// —— live platform API ——

async function api(path: string, init?: RequestInit, timeoutMs = 2500): Promise<Json> {
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeoutMs);
  try {
    const response = await fetch(path, { ...init, signal: controller.signal });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(body.message ?? `${path} returned ${response.status}`);
    return body;
  } finally {
    window.clearTimeout(timer);
  }
}

export type Live = { health: Json; catalog: Json; graph: Json | null };

/** Health plus the graph catalog, or null when the platform is not reachable. */
export async function probePlatform(): Promise<Live | null> {
  try {
    // The dev server checks reachability first, so an offline platform never shows as a failed request.
    const status = await fetch("/platform-status", { cache: "no-store" }).then((r) => (r.ok ? r.json() : null)).catch(() => null);
    if (status && status.reachable === false) return null;
    const [health, catalog] = await Promise.all([api("/api/v1/health"), api("/api/v1/lab/graphs")]);
    if (health.status !== "ok") return null;
    const graph = (catalog.graphs ?? []).find((g: Json) => g.graph_id === COMPARISON_GRAPH) ?? null;
    return { health, catalog, graph };
  } catch {
    return null;
  }
}

export const listRuns = async () => ((await api("/api/v1/runs")).runs ?? []) as Json[];
export const getRun = (runId: string) => api(`/api/v1/runs/${encodeURIComponent(runId)}`);

/** The run's registered comparison artifact, if it has one. */
export async function runComparison(runId: string): Promise<{ artifact: Json; artifactId: string; sha256: string } | null> {
  const list = await api(`/api/v1/runs/${encodeURIComponent(runId)}/artifacts`);
  for (const ref of list.artifacts ?? []) {
    if (!String(ref.relpath ?? "").endsWith("qss_world_comparison.json")) continue;
    const item = await api(`/api/v1/artifacts/${encodeURIComponent(ref.artifact_id)}`, undefined, 6000);
    if (item.content?.schema === COMPARISON_SCHEMA) return { artifact: item.content, artifactId: ref.artifact_id, sha256: item.sha256 };
  }
  return null;
}

const CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ";
/** A ULID body: the platform requires `req_<ulid>` request ids. */
export function ulid() {
  let time = Date.now();
  let head = "";
  for (let i = 0; i < 10; i++) { head = CROCKFORD[time % 32] + head; time = Math.floor(time / 32); }
  const random = crypto.getRandomValues(new Uint8Array(16));
  return head + Array.from(random, (b) => CROCKFORD[b % 32]).join("");
}

/** Submit the registered comparison graph exactly as the catalog pins it; only the two registered parameters vary. */
export async function submitComparison(graph: Json, parameters: { top_knot_policy: string; integrator: string }) {
  const id = ulid();
  const body = {
    target_system: "lab",
    run_request: {
      schema_version: "1.0",
      request_id: `req_${id}`,
      run_id: { value: null, reason: "Minted by platform" },
      external_refs: {},
      kind: graph.kind,
      engine: { name: graph.engine, version: graph.version },
      fidelity: graph.fidelity,
      mode: "NOT_APPLICABLE",
      cut: { mode: "NOT_APPLICABLE", event_id: null, session_id: null, lap_number: null },
      scenario: {
        track_id: graph.registration?.track_id ?? null,
        laps: null,
        cars: null,
        track_length_m: null,
        native_argv: [],
        native_request: { program: "world_qss_vs_replay", graph_id: graph.graph_id, graph_version: graph.version, parameters },
      },
      configuration: graph.configuration,
      inputs: (graph.input_artifacts ?? []).map(({ relpath, sha256, size_bytes, media_type }: Json) => ({ relpath, sha256, size_bytes, media_type })),
      execution: { seed: 0, replicate_count: 1, max_runtime_s: 120, resource_profile: "local-small", output_profile: "summary" },
      solver: { name: "qss", version: "1", options: { integrator: parameters.integrator } },
      world_commit: { value: null, reason: "Pinned source commit is carried by the World GGV input." },
      parent_run_id: { value: null, reason: "No parent run" },
      created_at_utc: null,
      notes: "Submitted from the Halo Spark workbench: registered World GGV and World replay compared with QSS.",
    },
  };
  return api("/api/v1/runs", { method: "POST", headers: { "Content-Type": "application/json", "Idempotency-Key": `halo-${id}` }, body: JSON.stringify(body) }, 8000);
}

export { summarizeComparison };
