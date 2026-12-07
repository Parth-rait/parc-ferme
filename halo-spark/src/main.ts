import "@fontsource/inter-tight/300.css";
import "@fontsource/inter-tight/400.css";
import "@fontsource/inter-tight/500.css";
import "@fontsource/inter-tight/800.css";
import "@fontsource/newsreader/200-italic.css";
import "@fontsource/newsreader/300-italic.css";
import "./style.css";
import { loadRecorded, probePlatform, listRuns, getRun, runComparison, submitComparison, summarizeComparison, type Recorded, type Live } from "./data";
import { createDialog, renderView, drawCharts, renderCatalog, renderRuns, fillParameters, differenceText, type View } from "./workbench";
import { speedTrace, dataTable, SERIES, DASH } from "./charts";
import { COMPARISON_GRAPH } from "./evidence.mjs";
import { startMotion, onScrollFrame, pinGallery, trackProgress } from "./motion";
import { createStages, keyed } from "./stage";

const $ = <T extends HTMLElement = HTMLElement>(id: string) => document.getElementById(id) as T;
const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
// Display rounding only: every number below is copied from the artifact.
const n = (v: number, d = 3) => v.toLocaleString("en-GB", { minimumFractionDigits: d, maximumFractionDigits: d });
const el = <K extends keyof HTMLElementTagNameMap>(tag: K, props: Partial<HTMLElementTagNameMap[K]> = {}, ...kids: (Node | string)[]) => {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...kids);
  return node;
};

let recorded: Recorded | null = null;
let live: Live | null = null;
let view: View | null = null;
// The landing page shows only the pinned, hash-checked recorded artifact; live runs stay in the workbench.
let landing: View | null = null;
let selectedRun: string | null = null;

const motion = startMotion(reduced);

// —— header: a backing once the hero is behind it, light type over the dark bands ——
onScrollFrame(() => {
  document.body.classList.toggle("scrolled", scrollY > innerHeight * 0.6);
  const under = document.elementsFromPoint(innerWidth / 2, 30).find((e) => e.closest("main, footer") && !e.closest(".chrome"));
  document.body.classList.toggle("on-dark", Boolean(under?.closest(".stage-dark, .heritage, .close, .footer")));
});

// —— the three model stages: real cars and a part, posed by scroll ——
const stages = createStages([
  { id: "hero", url: "/models/f40.glb", size: 4.6, ground: "light", pose: keyed([
    [0, { yaw: -0.7, distance: 11.5, height: 1.5, lookY: 0.55, lift: 0 }],
    [0.45, { yaw: 0.55, distance: 9.6, height: 0.9, lookY: 0.5, lift: 0 }],
    [1, { yaw: 2.5, distance: 8.6, height: 2.6, lookY: 0.3, lift: 0 }],
  ]) },
  { id: "machine", url: "/models/gt40.glb", size: 4.4, ground: "light", pose: keyed([
    [0, { yaw: 0.9, distance: 13, height: 2.4, lookY: 0.6, lift: 0, x: 1.25 }],
    [1, { yaw: 0.9 + Math.PI * 1.5, distance: 11.5, height: 1.4, lookY: 0.5, lift: 0, x: 1.25 }],
  ]) },
], { reduced, heldAt: 0.3 });
onScrollFrame(stages.update);
// The hero's type lifts away over the last part of its track, as the figures arrive.
onScrollFrame(() => { if (!reduced) $("top").style.setProperty("--exit", String(Math.max(0, (trackProgress($("top")) - 0.72) / 0.28))); });

// —— heritage: archive photographs, read with their credits from the owner's brand folder ——
type Photo = { id: string; caption: string; year: number; artist: string; licence: string; licence_url: string; source: string };
const GALLERY = ["ferrari-1957-nurburgring", "brabham-1966-zandvoort", "lotus-49", "stewart-1968-zandvoort-rain", "senna-1985-brands-hatch", "senna-1991-mp4-6", "senna-1991-spa"];

function licenceLink(p: Photo) {
  return p.licence_url ? el("a", { href: p.licence_url, rel: "license noopener", target: "_blank", textContent: p.licence }) : p.licence;
}

async function loadArchive() {
  const credits = (await fetch("/archive/credits.json").then((r) => (r.ok ? r.json() : null)).catch(() => null)) as { photos: Photo[] } | null;
  if (!credits) { $("gallery").replaceChildren(el("li", { className: "gallery-missing", textContent: "The archive photographs are not available." })); return; }
  const byId = new Map(credits.photos.map((p) => [p.id, p]));
  $("gallery").replaceChildren(...GALLERY.flatMap((id) => {
    const p = byId.get(id);
    if (!p) return [];
    const img = el("img", { src: `/archive/${id}-1200.jpg`, srcset: `/archive/${id}-1200.jpg 1200w, /archive/${id}.jpg 2400w`, sizes: "(max-width: 760px) 86vw, 46vw", alt: p.caption, decoding: "async" });
    const credit = el("span", { className: "plate-credit" }, el("a", { href: p.source, rel: "noopener", target: "_blank", textContent: p.artist }), " · ", licenceLink(p));
    const caption = el("figcaption", {},
      el("b", { className: "plate-year", textContent: String(p.year) }),
      el("span", { className: "plate-caption", textContent: p.caption }),
      credit);
    return [el("li", { className: "plate" }, el("figure", {}, img, caption))];
  }));
  $("photo-credits").replaceChildren(...credits.photos.map((p) => el("li", {}, `${p.caption} (${p.year}): `, el("a", { href: p.source, rel: "noopener", target: "_blank", textContent: p.artist }), ", ", licenceLink(p), ".")));
}

// —— heritage: pinned on wide screens, the strip travels sideways with the scroll ——
const pinOn = () => !reduced && innerWidth > 760;
const pin = document.querySelector<HTMLElement>(".heritage-pin")!;
const syncPin = () => pin.classList.toggle("pinned", pinOn());
syncPin();
addEventListener("resize", syncPin);
pinGallery($("heritage"), $("gallery"), pinOn);

// —— the Lab's one chart: the two speed traces, drawn in as the section scrolls ——
let setTrace: ((p: number) => void) | null = null;
onScrollFrame(() => setTrace?.(reduced ? 1 : Math.min(1, trackProgress($("trace-track")) * 1.25)));
function drawLanding() {
  if (!landing) return;
  const s = landing.summary;
  const pts = (ys: number[]) => s.profile.distanceM.map((x, i) => ({ x, y: ys[i] ?? null }));
  const host = $("lab-trace");
  setTrace = speedTrace(host, [
    { id: "qss", name: "Lab QSS", color: SERIES.qss, points: pts(s.profile.qssMps) },
    { id: "world", name: `World lap ${s.world.lapNumber}`, color: SERIES.world, dash: DASH.world, points: pts(s.profile.worldMps) },
  ], { title: `Speed along one lap of ${s.world.trackId}: Lab QSS and World lap ${s.world.lapNumber}`, yLabel: "m/s", xLabel: "m", format: (v) => `${n(v, 1)} m/s` });
  const stride = 20;
  dataTable(host, "Speed along the lap", ["Distance (m)", "QSS (m/s)", "World (m/s)"],
    s.profile.distanceM.filter((_, i) => i % stride === 0).map((x, k) => [n(x, 0), n(s.profile.qssMps[k * stride], 1), n(s.profile.worldMps[k * stride], 1)]),
    `every ${stride}th of ${s.worldSamples} samples`);
  $("trace-label").textContent = (s.evidence.join(" · ") || "MODELLED").toLowerCase();
  motion.refresh();
}
let resizeTimer = 0;
addEventListener("resize", () => {
  window.clearTimeout(resizeTimer);
  resizeTimer = window.setTimeout(() => { drawLanding(); if (view && dialog.isOpen()) drawCharts(view); }, 150);
});

// —— figures, the spec table and the dock ——
function bindFigures(root: Element, v: View) {
  const s = v.summary;
  const set = (key: string, text: string) => root.querySelectorAll(`[data-bind="${key}"]`).forEach((node) => (node.textContent = text));
  set("schema", s.schema);
  set("qss", `${n(s.qssLapS)} s`);
  set("world", `${n(s.worldLapS)} s`);
  set("worldLap", String(s.world.lapNumber));
  set("delta", `${n(s.deltaS)} s`);
  set("mae", `${n(s.maeMps, 2)} m/s`);
}

function bindEvidence(v: View) {
  const s = v.summary;
  bindFigures($("main"), v);

  const label = s.evidence.join(" · ") || "MODELLED";
  const rows: [string, string, string][] = [
    ["Lab QSS lap time", `${n(s.qssLapS)} s`, label],
    [`World lap ${s.world.lapNumber} time`, `${n(s.worldLapS)} s`, label],
    ["QSS − World", `${n(s.deltaS)} s (${n(s.deltaPct, 2)} %)`, label],
    [`Speed error, mean absolute, ${s.weighting}-weighted`, `${n(s.maeMps, 2)} m/s`, label],
    ["Speed error, root mean square", `${n(s.rmseMps, 2)} m/s`, label],
    ["Largest speed gap", `${n(s.maxAbsMps, 2)} m/s`, label],
    ["World samples compared", `${s.worldSamples} (${s.dropped} dropped)`, label],
    ["Solver", `QSS, ${s.qssConverged ? "converged" : "did not converge"} · integrator ${s.parameters.integrator}`, "configuration"],
    ["Verdict", v.source.verdict, "a person's call"],
  ];
  $("spec-rows").replaceChildren(...rows.map(([k, val, tag]) => el("tr", {},
    el("td", { className: /\d/.test(val.charAt(0)) || val.startsWith("-") ? "value" : "value value-text", textContent: val }),
    el("th", { scope: "row", textContent: k }),
    el("td", {}, el("span", { className: `label ${/ASSUMED/.test(tag) ? "label-assumed" : ""}`, textContent: tag.toLowerCase() })))));

  $("evidence-source").textContent = v.source.runId
    ? `Source: platform run ${v.source.runId} · top knot ${s.parameters.topKnotPolicy.replace(/_/g, " ")} · World run ${s.world.sourceRunId}`
    : `Source: the pinned recorded runner output · top knot ${s.parameters.topKnotPolicy.replace(/_/g, " ")} · World run ${s.world.sourceRunId}`;
  $("differences-list").replaceChildren(...s.differences.filter((d) => d.status !== "matched").map((d) => el("li", { textContent: differenceText(d) })));
}

function updateDock() {
  $("dock-dot").className = `status-dot ${live ? "live" : "offline"}`;
  const s = view?.summary;
  const where = live ? "Platform live" : "Recorded";
  $("dock-detail").textContent = s ? `${where} · ${view!.source.verdict}` : where;
}

const lapsPin = (files: Record<string, string>) => Object.entries(files).find(([path]) => path.endsWith("world_run/export/laps.json"))?.[1];

function recordedView(r: Recorded, label: string, isLive = false): View {
  return {
    summary: r.comparison,
    laps: r.laps,
    ggv: r.ggv,
    sha256: r.sha256,
    source: { live: isLive, label, runId: null, execution: "Not a platform run", assessment: "—", verdict: r.comparison.verdict, evidence: r.comparison.evidence },
  };
}

function show(v: View) {
  view = v;
  renderView(v);
  bindFigures($("workbench"), v);
  updateDock();
}

function showLanding(v: View) {
  landing = v;
  bindEvidence(v);
  drawLanding();
}

// —— live platform ——
async function refreshRuns(selectLatest: boolean) {
  if (!live) { renderRuns(null, selectRun, null); return; }
  try {
    const runs = await listRuns();
    renderRuns(runs, selectRun, selectedRun);
    if (selectLatest) {
      const latest = runs.find((r) => r.kind === "lab_qss" && r.status?.execution === "SUCCEEDED");
      if (latest) await selectRun(latest.run_id);
    }
  } catch (error) {
    $("run-message").textContent = `Could not list runs: ${String(error)}`;
  }
}

async function selectRun(runId: string) {
  if (!recorded) return;
  const message = $("run-message");
  try {
    const [run, found] = await Promise.all([getRun(runId), runComparison(runId)]);
    if (!found) { message.textContent = `Run ${runId} has no ${COMPARISON_GRAPH} artifact to chart.`; return; }
    selectedRun = runId;
    const summary = summarizeComparison(found.artifact);
    show({
      summary,
      // The pinned laps and GGV are the files this run's artifact hash-pins; check before reusing them.
      laps: lapsPin(summary.sourceFiles) === lapsPin(recorded.comparison.sourceFiles) ? recorded.laps : [],
      ggv: recorded.ggv,
      sha256: found.sha256,
      source: {
        live: true,
        label: `Live · ${live?.health.service ?? "platform"} ${live?.health.version ?? ""}`,
        runId,
        execution: run.status?.execution ?? "UNKNOWN",
        assessment: run.status?.assessment ?? "UNKNOWN",
        verdict: run.status?.verdict ?? summary.verdict,
        evidence: run.provenance?.evidence_class ?? summary.evidence,
      },
    });
    message.textContent = `Showing run ${runId}. Its artifact ${found.sha256 === recorded.sha256 ? "is byte-identical to the pinned recorded output" : "differs from the pinned recorded output"}.`;
    renderRuns(await listRuns(), selectRun, selectedRun);
  } catch (error) {
    message.textContent = `Could not load run ${runId}: ${String(error)}`;
  }
}

async function connect() {
  live = await probePlatform();
  renderCatalog(live?.catalog ?? recorded?.catalog ?? null, Boolean(live));
  fillParameters(live?.graph ?? null);
  updateDock();
  if (!live) {
    renderRuns(null, selectRun, null);
    $("run-message").textContent = "The platform is offline. Start it on 127.0.0.1:8080 to list and submit runs.";
    return;
  }
  if (!live.graph?.available) $("run-message").textContent = `The comparison graph is registered but not available: ${live.graph?.unavailable_reason ?? "no operator registration"}.`;
  if (recorded) show(recordedView(recorded, "Live platform · no comparison run yet · showing pinned output", true));
  await refreshRuns(true);
}

$("run-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!live?.graph) return;
  const button = $<HTMLButtonElement>("run-submit");
  const message = $("run-message");
  button.disabled = true;
  try {
    const parameters = { top_knot_policy: $<HTMLSelectElement>("p-top-knot").value, integrator: $<HTMLSelectElement>("p-integrator").value };
    const accepted = await submitComparison(live.graph, parameters);
    message.textContent = `Platform accepted ${accepted.run_id}. Following its execution…`;
    await refreshRuns(false);
    for (let i = 0; i < 120; i++) {
      await new Promise((r) => window.setTimeout(r, 1000));
      const run = await getRun(accepted.run_id);
      const state = run.status?.execution;
      message.textContent = `Run ${accepted.run_id} · ${String(state).toLowerCase()}`;
      if (state === "SUCCEEDED") { await selectRun(accepted.run_id); break; }
      if (state === "FAILED" || state === "CANCELLED") { message.textContent = `Run ${accepted.run_id} ${String(state).toLowerCase()}. Inspect its manifest on the platform.`; await refreshRuns(false); break; }
    }
  } catch (error) {
    message.textContent = `Submission failed: ${String(error)}`;
  } finally {
    button.disabled = !live?.graph?.available;
    if (document.activeElement === document.body) $("run-message").focus?.();
  }
});

// Charts inside the closed "more" section have no width until it opens.
$("wb-more").addEventListener("toggle", () => { if (view && ($("wb-more") as HTMLDetailsElement).open) drawCharts(view); });

// —— start ——
const dialog = createDialog({
  reduced,
  setSwell: () => {},
  // The page holds still under the workbench: smoothing stops, the stages stop drawing.
  setLowPower: (on) => { if (on) motion.stop(); else { motion.start(); motion.refresh(); } },
  onShown: () => { if (view) drawCharts(view); },
});
void loadArchive();

loadRecorded(() => {})
  .then((r) => {
    recorded = r;
    showLanding(recordedView(r, "Pinned recorded runner output"));
    if (!view?.source.live) show(recordedView(r, "Recorded runner output · platform offline"));
  })
  .catch((error) => {
    const box = $("evidence-error");
    box.hidden = false;
    box.textContent = `The recorded evidence could not be verified, so no figures are shown: ${String(error)}`;
    $("dock-detail").textContent = "Evidence unavailable";
  })
  .finally(() => {
    void connect();
    if (location.hash === "#workbench") dialog.open();
  });
