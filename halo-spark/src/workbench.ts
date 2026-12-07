// The workbench overlay: a plain sheet over the page that shows the Lab's registered
// comparison, its World inputs, the platform's runs and the full provenance. All figures are
// copied from artifacts; the formatting below only rounds them for display.
import { barChart, dataTable, lineChart, SERIES, DASH, type Bar } from "./charts";
import type { ComparisonSummary, LapRow } from "./evidence.mjs";
import type { Recorded, Json } from "./data";

const $ = <T extends HTMLElement = HTMLElement>(id: string) => document.getElementById(id) as T;
const n = (v: number, d = 3) => v.toLocaleString("en-GB", { minimumFractionDigits: d, maximumFractionDigits: d });
const item = (text: string, cls?: string) => { const li = document.createElement("li"); li.textContent = text; if (cls) li.className = cls; return li; };

export type View = {
  summary: ComparisonSummary;
  laps: LapRow[];
  ggv: Recorded["ggv"];
  sha256: string;
  source: { live: boolean; label: string; runId: string | null; execution: string; assessment: string; verdict: string; evidence: string[] };
};

const DIFFERENCE_NAMES: Record<string, string> = {
  fuel_mass_kg: "Fuel mass (kg)",
  top_speed_mps: "Top speed (m/s)",
  track_id: "Where it was measured in the simulator",
  driver_pace: "Driver (World pace setting)",
  compound: "Tyre compound",
  car_config_hash: "Car configuration hash",
};
export const differenceText = (d: { name: string; ggv: unknown; world: unknown; status: string }) =>
  `${DIFFERENCE_NAMES[d.name] ?? d.name}: GGV ${d.ggv ?? "not recorded"} · World ${d.world ?? "not recorded"} — ${d.status.replace(/_/g, " ")}`;

function renderStatus(v: View) {
  const s = v.source;
  $("st-source").innerHTML = `<span class="status-dot ${s.live ? "live" : "offline"}"></span>${s.label}`;
  $("st-graph").textContent = `${v.summary.graphId}@${v.summary.graphVersion}`;
  $("st-run").textContent = s.runId ?? "Recorded runner output · no run_id";
  $("st-exec").textContent = s.execution;
  $("st-assess").textContent = s.assessment;
  $("st-verdict").innerHTML = `<span class="chip chip-verdict">${s.verdict}</span>`;
  $("st-evidence").innerHTML = s.evidence.map((e) => `<span class="chip chip-${e.toLowerCase()}">${e}</span>`).join(" ");
  $("st-sha").textContent = v.sha256;
}

function renderSpeed(v: View) {
  const s = v.summary;
  const pts = (ys: number[]) => s.profile.distanceM.map((x, i) => ({ x, y: ys[i] ?? null }));
  const host = $("speed-chart");
  lineChart(host, [
    { id: "qss", name: "Lab QSS", color: SERIES.qss, points: pts(s.profile.qssMps) },
    { id: "world", name: `World lap ${s.world.lapNumber}`, color: SERIES.world, dash: DASH.world, points: pts(s.profile.worldMps) },
  ], { title: "Speed against distance, QSS and World, Catalunya", xLabel: "Distance (m)", yLabel: "Speed (m/s)", yFormat: (y) => n(y, y % 1 ? 1 : 0), xFormat: (x) => Math.round(x).toLocaleString("en-GB"), yMin: 0, direct: true });
  const stride = 10;
  dataTable(host, "Speed against distance", ["Distance (m)", "QSS (m/s)", "World (m/s)"],
    s.profile.distanceM.filter((_, i) => i % stride === 0).map((x, k) => [n(x, 1), n(s.profile.qssMps[k * stride], 2), n(s.profile.worldMps[k * stride], 2)]),
    `every ${stride}th of ${s.worldSamples} samples`);
  $("speed-sub").textContent = `${s.world.trackId} · World run ${s.world.sourceRunId}, lap ${s.world.lapNumber} · QSS ${s.qssConverged ? "converged" : "did not converge"} · ${s.worldSamples} samples, ${s.dropped} dropped`;
  const metrics: [string, string][] = [
    ["QSS lap", `${n(s.qssLapS)} s`],
    ["World lap", `${n(s.worldLapS)} s`],
    ["QSS − World", `${n(s.deltaS)} s (${n(s.deltaPct, 2)} %)`],
    [`MAE, ${s.weighting}-weighted`, `${n(s.maeMps, 2)} m/s`],
    ["RMSE", `${n(s.rmseMps, 2)} m/s`],
    ["Largest gap", `${n(s.maxAbsMps, 2)} m/s`],
  ];
  $("speed-metrics").innerHTML = metrics.map(([k, val]) => `<div><dt>${k}</dt><dd>${val}</dd></div>`).join("");
}

function renderLaps(v: View) {
  const s = v.summary;
  const bars: Bar[] = v.laps.map((lap) => ({
    label: `World lap ${lap.lap}`,
    value: lap.timeS,
    color: lap.comparable ? SERIES.world : SERIES.aqua,
    note: lap.comparable ? "compared" : lap.notes.join(", ") || undefined,
    emphasis: lap.comparable ? true : false,
  }));
  bars.unshift({ label: "Lab QSS", value: s.qssLapS, color: SERIES.qss, note: "solved", emphasis: true });
  const host = $("laps-chart");
  barChart(host, bars, { title: "Lap times: Lab QSS and World laps 1 to 5", unit: "s", format: (x) => `${n(x)} s` });
  dataTable(host, "Lap times", ["Lap", "Time (s)", "Notes"], [
    ["Lab QSS", n(s.qssLapS), "solved on the World geometry"],
    ...v.laps.map((l) => [`World ${l.lap}`, n(l.timeS), [l.comparable ? "compared with QSS" : "", ...l.notes].filter(Boolean).join(", ") || "—"]),
  ]);
}

function renderGgv(v: View) {
  const g = v.ggv;
  const color: Record<string, string> = { lateral: SERIES.qss, drive: SERIES.world, brake: SERIES.world };
  const dash: Record<string, string | undefined> = { brake: DASH.world };
  const host = $("ggv-chart");
  lineChart(host, g.series.map((s) => ({ id: s.id, name: s.name, color: color[s.id], dash: dash[s.id], markers: true, points: s.points.map((p) => ({ x: p.speed, y: p.value })) })),
    { title: "World GGV capability: acceleration limits against speed", xLabel: "Speed (m/s)", yLabel: "Acceleration (m/s²)", yFormat: (y) => n(y, 0), xFormat: (x) => String(x), direct: true });
  const speeds = g.series[0].points.map((p) => p.speed);
  dataTable(host, "World GGV capability", ["Speed (m/s)", ...g.series.map((s) => `${s.name} (m/s²)`)],
    speeds.map((sp, i) => [sp, ...g.series.map((s) => (s.points[i].value === null ? "no steady point" : n(s.points[i].value as number, 2)))]));
  $("ggv-label").textContent = g.provenance?.label ?? "MODELLED";
}

function renderProvenance(v: View) {
  const s = v.summary;
  $("prov-caveats").replaceChildren(...Object.entries(s.caveats).map(([k, t]) => item(`${k.toUpperCase()}: ${t}`)));
  $("prov-limits").replaceChildren(...s.limitations.map((t) => item(t)));
  $("prov-assumed").replaceChildren(
    ...s.assumed.map((a) => item(`${a.name} = ${a.value} · ${a.label}`)),
    item(`integrator = ${s.parameters.integrator}`),
    item(`top_knot_policy = ${s.parameters.topKnotPolicy}`),
  );
  $("prov-inputs").replaceChildren(...s.inputs.map((i) => item(`${i.name} · ${i.relpath} · ${i.sha256}`)));
  $("prov-runtime").textContent = `${Object.entries(s.runtime).map(([k, val]) => `${k} ${val}`).join(" · ")} · functions ${s.functions.join(", ")} · World commit ${s.world.worldCommit.slice(0, 12)}`;
}

export function renderView(v: View) {
  renderStatus(v);
  renderProvenance(v);
  if (!$("workbench").hidden) drawCharts(v);
}

export function drawCharts(v: View) {
  renderSpeed(v);
  renderLaps(v);
  renderGgv(v);
}

export function renderCatalog(catalog: Json | null, live: boolean) {
  const chip = $("catalog-chip");
  chip.textContent = live ? "LIVE CATALOG" : catalog ? "PINNED BY THE ARTIFACT" : "PLATFORM OFFLINE";
  chip.className = `chip ${live ? "chip-live" : "chip-offline"}`;
  const list = $("graph-list");
  if (!catalog) {
    list.replaceChildren(item("The graph catalog is read from the running platform. Start it to list the registered graphs."));
    return;
  }
  list.replaceChildren(...(catalog.graphs ?? []).map((g: Json) => {
    const li = document.createElement("li");
    const available = g.available === false ? `unavailable: ${g.unavailable_reason ?? "not registered"}` : g.available ? "available" : "registered";
    const declared = (g.inputs ?? []).filter((i: Json) => i.evidence_class?.length);
    const inputs = declared.length
      ? declared.map((i: Json) => `${i.name} [${i.evidence_class.join(", ")}]`).join(" · ")
      : (g.input_artifacts ?? []).map((i: Json) => `${i.relpath} · ${String(i.sha256).slice(0, 19)}…`).join(" · ");
    li.innerHTML = `<b></b><span class="graph-meta"></span><span class="graph-fns"></span><span class="graph-inputs"></span>`;
    (li.children[0] as HTMLElement).textContent = `${g.graph_id}@${g.version}`;
    (li.children[1] as HTMLElement).textContent = `${g.kind} · ${g.fidelity} · ${available}`;
    (li.children[2] as HTMLElement).textContent = (g.functions ?? []).map((f: Json) => `${f.function_id}@${f.version}`).join(" → ");
    (li.children[3] as HTMLElement).textContent = inputs;
    return li;
  }));
}

export function renderRuns(runs: Json[] | null, onSelect: (runId: string) => void, selected: string | null) {
  const body = $("run-rows");
  const chip = $("run-chip");
  chip.textContent = runs ? "LIVE" : "PLATFORM OFFLINE";
  chip.className = `chip ${runs ? "chip-live" : "chip-offline"}`;
  if (!runs) {
    body.innerHTML = `<tr><td colspan="4">The Rust platform is not running, so there are no live runs to list. The charts show the pinned recorded output.</td></tr>`;
    return;
  }
  if (!runs.length) {
    body.innerHTML = `<tr><td colspan="4">No runs registered yet. Submit the comparison above.</td></tr>`;
    return;
  }
  body.replaceChildren(...runs.map((run) => {
    const tr = document.createElement("tr");
    if (run.run_id === selected) tr.className = "is-selected";
    const first = document.createElement("td");
    const button = document.createElement("button");
    button.type = "button";
    button.className = "link-button";
    button.textContent = run.run_id;
    button.setAttribute("aria-label", `Show run ${run.run_id}`);
    button.addEventListener("click", () => onSelect(run.run_id));
    first.append(button);
    const kind = document.createElement("small");
    kind.textContent = ` ${run.kind}`;
    first.append(kind);
    tr.append(first);
    for (const value of [run.status?.execution, run.status?.verdict, (run.provenance?.evidence_class ?? ["UNLABELLED"]).join(" · ")]) {
      const td = document.createElement("td");
      td.textContent = value ?? "—";
      tr.append(td);
    }
    return tr;
  }));
}

export function fillParameters(graph: Json | null) {
  const selects: [string, string][] = [["p-top-knot", "top_knot_policy"], ["p-integrator", "integrator"]];
  for (const [id, key] of selects) {
    const select = $<HTMLSelectElement>(id);
    const spec = graph?.parameters?.[key];
    select.replaceChildren(...(spec?.choices ?? []).map((c: string) => { const o = document.createElement("option"); o.value = c; o.textContent = c.replace(/_/g, " "); o.selected = c === spec.default; return o; }));
    select.disabled = !graph?.available;
  }
  $<HTMLButtonElement>("run-submit").disabled = !graph?.available;
}

// —— the dialog ——

type DialogHooks = { reduced: boolean; setSwell(v: number): void; setLowPower(v: boolean): void; onShown(): void };

export function createDialog(hooks: DialogHooks) {
  const dialog = $("workbench");
  const background = [document.querySelector(".skip")!, document.querySelector("main")!, document.querySelector(".chrome")!, $("dock")] as HTMLElement[];
  let trigger: HTMLElement | null = null;
  let open = false;
  let swellAnim = 0;

  const tweenSwell = (from: number, to: number, ms: number) => {
    cancelAnimationFrame(swellAnim);
    if (hooks.reduced) { hooks.setSwell(to); return; }
    const start = performance.now();
    const step = (now: number) => {
      const t = Math.min(1, (now - start) / ms);
      const e = t < 0.5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2;
      hooks.setSwell(from + (to - from) * e);
      if (t < 1) swellAnim = requestAnimationFrame(step);
    };
    swellAnim = requestAnimationFrame(step);
  };

  function show() {
    if (open) return;
    open = true;
    trigger = (document.activeElement as HTMLElement) ?? null;
    document.body.classList.add("wb-opening");
    background.forEach((el) => (el.inert = true));
    tweenSwell(0, 1, 1100);
    const reveal = () => {
      dialog.hidden = false;
      // A forced reflow, not a frame callback: frames pause in a background tab and the panel would never open.
      void dialog.offsetWidth;
      dialog.classList.add("is-open");
      $("wb-title").focus({ preventScroll: true });
      hooks.onShown();
      hooks.setLowPower(true);
    };
    if (hooks.reduced) reveal(); else window.setTimeout(reveal, 520);
  }

  function hide() {
    if (!open) return;
    open = false;
    hooks.setLowPower(false);
    dialog.classList.remove("is-open");
    const finish = () => {
      dialog.hidden = true;
      document.body.classList.remove("wb-opening");
      background.forEach((el) => (el.inert = false));
      tweenSwell(1, 0, 900);
      (trigger && document.contains(trigger) ? trigger : $("dock")).focus({ preventScroll: true });
    };
    if (hooks.reduced) finish(); else window.setTimeout(finish, 480);
  }

  // The overlay is a route: #workbench. Back closes it, a shared link opens it.
  const request = () => { if (location.hash !== "#workbench") history.pushState({ workbench: true }, "", "#workbench"); show(); };
  const dismiss = () => { if (location.hash === "#workbench" && history.state?.workbench) history.back(); else { history.replaceState(null, "", location.pathname + location.search); hide(); } };
  addEventListener("popstate", () => (location.hash === "#workbench" ? show() : hide()));
  addEventListener("hashchange", () => (location.hash === "#workbench" ? show() : hide()));
  document.querySelectorAll<HTMLElement>("[data-open-workbench]").forEach((b) => b.addEventListener("click", request));
  $("wb-close").addEventListener("click", dismiss);
  // On the document, so Escape still works if focus fell to <body> (e.g. a button disabled itself).
  document.addEventListener("keydown", (e) => { if (open && e.key === "Escape") { e.preventDefault(); dismiss(); } });
  return { open: () => (location.hash === "#workbench" ? show() : request()), isOpen: () => open };
}
