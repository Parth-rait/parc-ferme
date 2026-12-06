import "./lab.css";
import "./lab-summary.css";

type Json = Record<string, any>;
type CatalogPage = { available: boolean; total: number; limit: number; offset: number; milestones: Record<string, { entries: number; by_kind: Record<string, number> }>; kinds: Record<string, number>; entries: Json[] };
type GraphCatalog = { schema: string; graphs: Json[]; configuration: Record<string, string>; input_artifacts: Json[] };
type RunSummary = { run_id: string; kind: string; status: { execution: string; assessment: string; verdict: string }; provenance: { evidence_class: string[]; caveat?: string }; created_at_utc?: string };

const $ = <T extends HTMLElement>(id: string) => document.getElementById(id) as T;
const catalogBody = $("catalog-rows");
const runBody = $("run-rows");
const limit = 50;
let offset = 0;
let total = 0;
let runs: RunSummary[] = [];
let graphCatalog: GraphCatalog | null = null;
const escText = (el: HTMLElement, value: unknown) => { el.textContent = value == null ? "—" : String(value); };

async function request(path: string, init?: RequestInit): Promise<Json> {
  const response = await fetch(path, init);
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(body.message ?? `${response.status} ${response.statusText}`);
  return body;
}

function cell(row: HTMLTableRowElement, value: unknown, className?: string) {
  const td = document.createElement("td");
  const span = document.createElement(className ? "span" : "span");
  if (className) span.className = className;
  escText(span, value);
  td.append(span);
  row.append(td);
}

function fillSelect(select: HTMLSelectElement, values: string[]) {
  const first = select.options[0];
  select.replaceChildren(...(first ? [first] : []));
  values.forEach((value) => {
    const option = document.createElement("option");
    option.value = value;
    option.textContent = value;
    select.append(option);
  });
}

async function loadCatalog(reset = false) {
  if (reset) offset = 0;
  const params = new URLSearchParams({ limit: String(limit), offset: String(offset) });
  const milestone = ($("milestone-filter") as HTMLSelectElement).value;
  const kind = ($("kind-filter") as HTMLSelectElement).value;
  const q = ($("catalog-search") as HTMLInputElement).value.trim();
  if (milestone) params.set("milestone", milestone);
  if (kind) params.set("kind", kind);
  if (q) params.set("q", q);
  const message = $("catalog-message");
  try {
    const body = await request(`/api/v1/lab/catalog?${params}`) as CatalogPage;
    total = body.total;
    $("catalog-total").textContent = `${total} ENTRIES`;
    message.textContent = "";
    if (!milestone && !kind && !q) {
      const summary = $("milestone-summary");
      summary.replaceChildren();
      Object.entries(body.milestones ?? {}).sort(([a], [b]) => a.localeCompare(b)).forEach(([name, data]) => {
        const item = document.createElement("div");
        item.className = "milestone-chip";
        const title = document.createElement("strong");
        title.textContent = name;
        const count = document.createElement("span");
        count.textContent = String(data.entries);
        const kinds = document.createElement("small");
        kinds.textContent = Object.entries(data.by_kind).map(([k, n]) => `${k} ${n}`).join(" · ");
        item.append(title, count, kinds);
        summary.append(item);
      });
    }
    if (!milestone && !kind && !q) {
      fillSelect($("milestone-filter"), Object.keys(body.milestones ?? {}).sort());
      fillSelect($("kind-filter"), Object.keys(body.kinds ?? {}).sort());
    }
    catalogBody.replaceChildren();
    body.entries.forEach((entry) => {
      const row = document.createElement("tr");
      cell(row, entry.id);
      cell(row, entry.milestone);
      cell(row, entry.kind);
      cell(row, entry.status);
      const evidence = Array.isArray(entry.labels) ? entry.labels.join(" · ") : "UNLABELLED";
      cell(row, evidence, `badge ${evidence.includes("MEASURED") ? "measured" : evidence.includes("MODELLED") ? "modelled" : ""}`);
      const sources = Array.isArray(entry.sources) ? entry.sources.join(" · ") : entry.link;
      cell(row, sources, "source-link");
      catalogBody.append(row);
    });
    if (!body.entries.length) {
      const row = document.createElement("tr");
      const td = document.createElement("td");
      td.colSpan = 6;
      td.className = "empty";
      td.textContent = "No catalog entries match these filters.";
      row.append(td);
      catalogBody.append(row);
    }
    $("catalog-page").textContent = `${total ? offset + 1 : 0}–${Math.min(offset + body.entries.length, total)} / ${total}`;
    $("catalog-prev").toggleAttribute("disabled", offset === 0);
    $("catalog-next").toggleAttribute("disabled", offset + limit >= total);
  } catch (error) {
    $("catalog-total").textContent = "CATALOG NOT CONNECTED";
    catalogBody.replaceChildren();
    message.textContent = `Catalog unavailable. Generate it from the results source tree and set PLATFORM_CATALOG_JSON (default: outputs/catalog/catalog.json). ${String(error)}`;
    $("catalog-page").textContent = "";
  }
}

function renderRuns() {
  runBody.replaceChildren();
  runs.forEach((run) => {
    const row = document.createElement("tr");
    row.tabIndex = 0;
    row.setAttribute("role", "button");
    row.setAttribute("aria-label", `Open run ${run.run_id}`);
    cell(row, run.run_id);
    cell(row, run.kind);
    cell(row, run.status?.execution);
    cell(row, run.status?.assessment);
    cell(row, run.status?.verdict);
    cell(row, run.provenance?.evidence_class?.join(" · ") ?? "UNLABELLED");
    const open = () => showRun(run.run_id);
    row.addEventListener("click", open);
    row.addEventListener("keydown", (event) => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); open(); } });
    runBody.append(row);
  });
  if (!runs.length) {
    const row = document.createElement("tr");
    const td = document.createElement("td");
    td.colSpan = 6;
    td.className = "empty";
      td.textContent = "No platform runs registered yet. Launch the registered GGV → QSS graph or standalone synthetic benchmark below.";
    row.append(td);
    runBody.append(row);
  }
}

async function loadRuns() {
  const message = $("run-message");
  try {
    const body = await request("/api/v1/runs?limit=100");
    runs = body.runs ?? [];
    renderRuns();
    message.textContent = `${runs.length} most recent registered runs. Select a row to inspect its manifest, provenance, and artifact references.`;
  } catch (error) {
    message.textContent = `Platform runs unavailable: ${String(error)}`;
  }
}

function renderOutputVisuals(contents: Json[], manifest: Json) {
  const host = $("run-visuals");
  host.replaceChildren();
  const content = contents.map((item) => item?.content).find((item) => item?.outputs && typeof item.outputs === "object");
  if (!content) {
    host.hidden = true;
    return;
  }
  const outputs = content.outputs as Json;
  const evidence = manifest.provenance?.evidence_class;
  const header = document.createElement("div");
  header.className = "result-visual-heading";
  const title = document.createElement("h3");
  title.textContent = content.graph_id === "world_ggv_to_qss" ? "QSS result" : "Registered run result";
  const source = document.createElement("span");
  source.textContent = Array.isArray(evidence) ? evidence.join(" · ") : "UNLABELLED OUTPUT";
  header.append(title, source);
  host.append(header);

  const metrics = document.createElement("div");
  metrics.className = "result-metrics";
  const addMetric = (label: string, value: string) => {
    const item = document.createElement("div");
    item.className = "result-metric";
    const name = document.createElement("span");
    name.textContent = label;
    const reading = document.createElement("strong");
    reading.textContent = value;
    item.append(name, reading);
    metrics.append(item);
  };
  if (typeof outputs.lap_time_s === "number" && Number.isFinite(outputs.lap_time_s)) {
    addMetric("LAP TIME · MODELLED", `${outputs.lap_time_s.toFixed(3)} s`);
  }
  if (typeof outputs.converged === "boolean") addMetric("SOLVER", outputs.converged ? "CONVERGED" : "NOT CONVERGED");
  if (typeof outputs.max_lateral_utilisation === "number" && Number.isFinite(outputs.max_lateral_utilisation)) {
    addMetric("MAX LATERAL UTILISATION", outputs.max_lateral_utilisation.toFixed(4));
  }
  if (metrics.childElementCount) host.append(metrics);

  const speed = outputs.speed_mps;
  if (Array.isArray(speed) && speed.length > 1 && speed.every((value) => typeof value === "number" && Number.isFinite(value))) {
    const chart = document.createElement("div");
    chart.className = "result-chart-wrap";
    const chartLabel = document.createElement("div");
    chartLabel.className = "chart-label";
    const chartName = document.createElement("span");
    chartName.textContent = "SPEED PROFILE";
    const chartUnits = document.createElement("span");
    chartUnits.textContent = "ACTUAL REGISTERED OUTPUT · m/s";
    chartLabel.append(chartName, chartUnits);
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 760 250");
    svg.setAttribute("role", "img");
    svg.setAttribute("aria-label", "QSS speed profile by solver sample index, in metres per second");
    const min = Math.min(...speed);
    const max = Math.max(...speed);
    const span = Math.max(max - min, 1e-9);
    const left = 48;
    const right = 742;
    const top = 18;
    const bottom = 205;
    const axis = document.createElementNS(svg.namespaceURI, "path");
    axis.setAttribute("d", `M ${left} ${top} V ${bottom} H ${right}`);
    axis.setAttribute("class", "chart-axis");
    svg.append(axis);
    const path = document.createElementNS(svg.namespaceURI, "path");
    const points = speed.map((value: number, index: number) => {
      const x = left + (right - left) * index / (speed.length - 1);
      const y = bottom - (value - min) / span * (bottom - top - 8);
      return `${index === 0 ? "M" : "L"} ${x.toFixed(2)} ${y.toFixed(2)}`;
    }).join(" ");
    path.setAttribute("d", points);
    path.setAttribute("class", "chart-line");
    svg.append(path);
    const minLabel = document.createElementNS(svg.namespaceURI, "text");
    minLabel.setAttribute("x", "4");
    minLabel.setAttribute("y", String(bottom));
    minLabel.setAttribute("class", "chart-tick");
    minLabel.textContent = `${min.toFixed(1)} m/s`;
    const maxLabel = document.createElementNS(svg.namespaceURI, "text");
    maxLabel.setAttribute("x", "4");
    maxLabel.setAttribute("y", String(top + 4));
    maxLabel.setAttribute("class", "chart-tick");
    maxLabel.textContent = `${max.toFixed(1)} m/s`;
    const xLabel = document.createElementNS(svg.namespaceURI, "text");
    xLabel.setAttribute("x", String(left));
    xLabel.setAttribute("y", "232");
    xLabel.setAttribute("class", "chart-tick");
    xLabel.textContent = "SAMPLE INDEX (DISTANCE ARRAY NOT EXPORTED)";
    svg.append(minLabel, maxLabel, xLabel);
    chart.append(chartLabel, svg);
    host.append(chart);
  }
  host.hidden = false;
}

async function showRun(runId: string) {
  const detail = $("run-detail");
  const visuals = $("run-visuals");
  detail.hidden = false;
  visuals.hidden = true;
  visuals.replaceChildren();
  $("empty-run-detail").hidden = true;
  detail.textContent = "Loading run manifest and artifacts…";
  try {
    const [manifest, artifacts] = await Promise.all([
      request(`/api/v1/runs/${encodeURIComponent(runId)}`),
      request(`/api/v1/runs/${encodeURIComponent(runId)}/artifacts`),
    ]);
    const contents = await Promise.all((artifacts.artifacts ?? []).map((artifact: Json) =>
      request(`/api/v1/artifacts/${encodeURIComponent(artifact.artifact_id)}`),
    ));
    renderOutputVisuals(contents, manifest);
    detail.textContent = JSON.stringify({ manifest, artifacts: artifacts.artifacts, results: contents }, null, 2);
  } catch (error) {
    detail.textContent = `Could not load run detail: ${String(error)}`;
  }
}

async function loadGraphs() {
  const message = $("graph-message");
  const button = $("launch-graph") as HTMLButtonElement;
  try {
    graphCatalog = await request("/api/v1/lab/graphs") as GraphCatalog;
    const graph = graphCatalog.graphs.find((item) => item.graph_id === "world_ggv_to_qss");
    if (!graph) throw new Error("Registered World GGV → QSS graph is missing.");
    $("graph-title").textContent = graph.title;
    $("graph-description").textContent = graph.description;
    const policy = graph.parameters.top_knot_policy;
    const integrator = graph.parameters.integrator;
    const versionLabel = $("graph-id");
    if (versionLabel) versionLabel.textContent = `GRAPH / ${graph.graph_id} · V${graph.version}`;
    fillSelect($("top-knot-policy"), policy.choices);
    fillSelect($("qss-integrator"), integrator.choices);
    ($("top-knot-policy") as HTMLSelectElement).value = policy.default;
    ($("qss-integrator") as HTMLSelectElement).value = integrator.default;
    const functions = $("graph-functions");
    functions.replaceChildren();
    (graph.functions ?? []).forEach((fn: Json) => {
      const chip = document.createElement("span");
      chip.className = "function-chip";
      chip.textContent = `${fn.function_id} · v${fn.version}`;
      functions.append(chip);
    });
    const inputs = $("graph-inputs");
    inputs.replaceChildren();
    (graphCatalog.input_artifacts ?? []).forEach((artifact: Json) => {
      const row = document.createElement("div");
      row.className = "input-evidence";
      const source = document.createElement("span");
      source.textContent = artifact.name ?? "INPUT";
      const evidence = document.createElement("b");
      const labels = Array.isArray(artifact.evidence_class) ? artifact.evidence_class.join(" · ") : "UNLABELLED";
      evidence.textContent = labels;
      const path = document.createElement("span");
      path.textContent = "SOURCE";
      const relpath = document.createElement("b");
      relpath.textContent = artifact.relpath ?? "No source path reported";
      const hash = document.createElement("span");
      hash.textContent = "PINNED SHA-256";
      const digest = document.createElement("b");
      digest.textContent = artifact.sha256 ?? "Not available";
      row.append(source, evidence, path, relpath, hash, digest);
      inputs.append(row);
    });
    button.disabled = false;
    const evidence = (graphCatalog.input_artifacts ?? []).flatMap((item: Json) => item.evidence_class ?? []);
    message.textContent = `Registered graph ready · ${graph.functions?.length ?? 0} functions · input evidence: ${[...new Set(evidence)].join(" / ") || "not labelled"}.`;
  } catch (error) {
    graphCatalog = null;
    button.disabled = true;
    message.textContent = `Lab graph catalog unavailable: ${String(error)}`;
  }
}

function ulid(): string {
  const random = new Uint8Array(10);
  crypto.getRandomValues(random);
  let bits = BigInt(Date.now()) << 80n;
  random.forEach((byte, index) => { bits |= BigInt(byte) << BigInt((9 - index) * 8); });
  const alphabet = "0123456789ABCDEFGHJKMNPQRSTVWXYZ";
  let value = "";
  for (let i = 0; i < 26; i++) {
    value = alphabet[Number(bits & 31n)] + value;
    bits >>= 5n;
  }
  return value;
}

async function launchDemo() {
  const button = $("launch-demo") as HTMLButtonElement;
  const message = $("run-message");
  button.disabled = true;
  message.textContent = "Submitting the standalone Lab benchmark…";
  const requestId = `req_${ulid()}`;
  const body = {
    target_system: "lab",
    run_request: {
      schema_version: "1.0", request_id: requestId,
      run_id: { value: null, reason: "Minted by platform" }, external_refs: {},
      kind: "lab_strategy_search", engine: { name: "synthetic_demo", version: null }, fidelity: null,
      mode: "NOT_APPLICABLE", cut: { mode: "NOT_APPLICABLE", event_id: null, session_id: null, lap_number: null },
      scenario: { track_id: null, laps: null, cars: null, track_length_m: null, native_argv: [], native_request: { program: "synthetic_demo" } },
      configuration: { demo: `sha256:${"a".repeat(64)}` }, inputs: [],
      execution: { seed: 20261125, replicate_count: 1, max_runtime_s: 120, resource_profile: null, output_profile: null },
      solver: { name: null, version: null, options: {} },
      world_commit: { value: null, reason: "World is not used" },
      parent_run_id: { value: null, reason: "No parent run" }, created_at_utc: null,
      notes: "Standalone synthetic Lab benchmark; independent of Pit Wall and World data.",
    },
  };
  try {
    const result = await request("/api/v1/runs", {
      method: "POST", headers: { "Content-Type": "application/json", "Idempotency-Key": `lab-demo-${crypto.randomUUID()}` },
      body: JSON.stringify(body),
    });
    message.textContent = `Queued ${result.run_id}; executor job ${result.job_id}. Watching run state…`;
    for (let i = 0; i < 60; i++) {
      await new Promise((resolve) => setTimeout(resolve, 1000));
      const run = await request(`/api/v1/runs/${encodeURIComponent(result.run_id)}`);
      if (["SUCCEEDED", "FAILED"].includes(run.status?.execution)) {
        message.textContent = `Run ${run.status.execution.toLowerCase()}: ${result.run_id}. Evidence: ${run.provenance?.evidence_class?.join(" · ")}.`;
        break;
      }
    }
    await loadRuns();
    await showRun(result.run_id);
  } catch (error) {
    message.textContent = `Lab submission failed: ${String(error)}`;
  } finally {
    button.disabled = false;
  }
}

async function launchGraph() {
  const button = $("launch-graph") as HTMLButtonElement;
  const message = $("graph-message");
  if (!graphCatalog) return;
  const graph = graphCatalog.graphs.find((item) => item.graph_id === "world_ggv_to_qss");
  if (!graph) return;
  button.disabled = true;
  message.textContent = "Submitting the registered World GGV → Lab envelope → QSS graph…";
  const integrator = ($("qss-integrator") as HTMLSelectElement).value;
  const parameters = {
    top_knot_policy: ($("top-knot-policy") as HTMLSelectElement).value,
    integrator,
  };
  const body = {
    target_system: "lab",
    run_request: {
      schema_version: "1.0", request_id: `req_${ulid()}`,
      run_id: { value: null, reason: "Minted by platform" }, external_refs: {},
      kind: graph.kind, engine: { name: graph.engine, version: "1" }, fidelity: graph.fidelity,
      mode: "NOT_APPLICABLE", cut: { mode: "NOT_APPLICABLE", event_id: null, session_id: null, lap_number: null },
      scenario: {
        track_id: null, laps: null, cars: null, track_length_m: 1200, native_argv: [],
        native_request: { program: graph.graph_id, graph_id: graph.graph_id, graph_version: graph.version, parameters },
      },
      configuration: graphCatalog.configuration,
      inputs: graphCatalog.input_artifacts.map(({ relpath, sha256, size_bytes, media_type }) => ({ relpath, sha256, size_bytes, media_type })),
      execution: { seed: 0, replicate_count: 1, max_runtime_s: 120, resource_profile: "local-small", output_profile: "summary" },
      solver: { name: "qss", version: "1", options: { integrator } },
      world_commit: { value: null, reason: "The source World commit is carried by the pinned GGV input." },
      parent_run_id: { value: null, reason: "No parent run" }, created_at_utc: null,
      notes: `Registered World GGV capability → Lab envelope → QSS graph. Input evidence: ${[...new Set(graphCatalog.input_artifacts.flatMap((item: Json) => item.evidence_class ?? []))].join(" / ") || "not labelled"}.`,
    },
  };
  try {
    const result = await request("/api/v1/runs", {
      method: "POST", headers: { "Content-Type": "application/json", "Idempotency-Key": `lab-graph-${crypto.randomUUID()}` },
      body: JSON.stringify(body),
    });
    message.textContent = `Accepted ${result.run_id}; execution job ${result.job_id} is running.`;
    for (let i = 0; i < 130; i++) {
      await new Promise((resolve) => setTimeout(resolve, 1000));
      const run = await request(`/api/v1/runs/${encodeURIComponent(result.run_id)}`);
      if (["SUCCEEDED", "FAILED"].includes(run.status?.execution)) {
        message.textContent = `Graph ${run.status.execution.toLowerCase()}: ${result.run_id}. Evidence: ${run.provenance?.evidence_class?.join(" · ")}.`;
        break;
      }
    }
    await loadRuns();
    await showRun(result.run_id);
  } catch (error) {
    message.textContent = `Lab graph submission failed: ${String(error)}`;
  } finally {
    button.disabled = false;
  }
}

async function connect() {
  const state = $("platform-state");
  try {
    await request("/api/v1/health");
    state.textContent = "PLATFORM CONNECTED";
    state.classList.add("connected");
    state.classList.remove("offline");
  } catch {
    state.textContent = "START PLATFORM API · 127.0.0.1:8080";
    state.classList.add("offline");
    state.classList.remove("connected");
  }
  try {
    const body = await request("/api/v1/systems");
    const statuses: Json[] = body.systems ?? [];
    const lab = statuses.find((s) => s.id === "lab");
    const world = statuses.find((s) => s.id === "world");
    $("lab-source-state").textContent = lab ? `LAB FILES · ${lab.state}` : "PLATFORM RUNS";
    $("world-source-state").textContent = world ? `WORLD · ${world.state}` : "WORLD OUTPUTS";
  } catch {
    $("lab-source-state").textContent = "PLATFORM STATUS UNAVAILABLE";
    $("world-source-state").textContent = "WORLD STATUS UNAVAILABLE";
  }
}

$("empty-run-detail").hidden = false;

$("catalog-refresh").addEventListener("click", () => void loadCatalog(true));
$("catalog-search").addEventListener("input", () => void loadCatalog(true));
$("milestone-filter").addEventListener("change", () => void loadCatalog(true));
$("kind-filter").addEventListener("change", () => void loadCatalog(true));
$("catalog-prev").addEventListener("click", () => { offset = Math.max(0, offset - limit); void loadCatalog(); });
$("catalog-next").addEventListener("click", () => { if (offset + limit < total) offset += limit; void loadCatalog(); });
$("runs-refresh").addEventListener("click", () => void loadRuns());
$("launch-demo").addEventListener("click", () => void launchDemo());
$("launch-graph").addEventListener("click", () => void launchGraph());
void connect();
void loadGraphs();
void loadCatalog();
void loadRuns();
