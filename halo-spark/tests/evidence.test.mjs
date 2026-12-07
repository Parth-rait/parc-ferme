import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { PINS, sha256Hex, summarizeComparison, classifyLaps, ggvSeries, assertComparison, trackOutline, speedBands } from "../src/evidence.mjs";
import { extractOutline, SOURCE_RELPATH } from "../scripts/extract-rise-outline.mjs";

const read = (name) => readFileSync(new URL(`../public/data/${name}`, import.meta.url), "utf-8");
const comparisonText = read("qss_world_comparison.json");
const lapsText = read("world-laps-catalunya-ref.json");
const ggvText = read("world-ggv-capability.json");

test("checked-in data files match their SHA-256 pins", async () => {
  assert.equal(await sha256Hex(comparisonText), PINS.comparison);
  assert.equal(await sha256Hex(lapsText), PINS.laps);
  assert.equal(await sha256Hex(ggvText), PINS.ggv);
});

test("the laps file is the one the comparison artifact hash-pinned", () => {
  const artifact = JSON.parse(comparisonText);
  const recorded = Object.entries(artifact.source_files).find(([path]) => path.endsWith("world_run/export/laps.json"));
  assert.ok(recorded, "artifact records laps.json");
  assert.equal(recorded[1], `sha256:${PINS.laps}`);
});

test("the comparison summary copies the artifact and keeps its labels", () => {
  const artifact = JSON.parse(comparisonText);
  const s = summarizeComparison(artifact);
  assert.deepEqual(s.evidence, ["MODELLED", "ASSUMED"]);
  assert.ok(!s.evidence.includes("MEASURED"));
  assert.equal(s.verdict, "NOT_REVIEWED");
  assert.equal(s.qssLapS, artifact.outputs.comparison.qss_lap_time_s);
  assert.equal(s.worldLapS, artifact.outputs.comparison.world_lap_time_s);
  assert.equal(s.maeMps, artifact.outputs.comparison.speed_mae_mps);
  assert.equal(s.profile.distanceM.length, s.worldSamples);
  assert.deepEqual(s.assumed.map((a) => a.name).sort(), ["curvature_window_m", "ds_m"]);
  assert.ok(s.differences.some((d) => d.name === "fuel_mass_kg" && d.status === "recorded_difference"));
});

test("a comparison that claims measured evidence is refused", () => {
  const artifact = JSON.parse(comparisonText);
  artifact.provenance.evidence_class = ["MODELLED", "MEASURED"];
  assert.throws(() => assertComparison(artifact), /never be MEASURED/);
  assert.throws(() => assertComparison({ schema: "other/1" }), /not a/);
});

test("laps carry their caveats and only the compared lap is comparable", () => {
  const rows = classifyLaps(JSON.parse(lapsText), 2);
  assert.deepEqual(rows[0].notes, ["standing start"]);
  assert.deepEqual(rows.filter((r) => r.comparable).map((r) => r.lap), [2]);
  assert.ok(rows.find((r) => r.lap === 4).notes.includes("pit in"));
  assert.ok(rows.find((r) => r.lap === 5).notes.includes("pit out"));
});

test("GGV series keep the World's missing knots as gaps", () => {
  const { series } = ggvSeries(JSON.parse(ggvText));
  const lateral = series.find((s) => s.id === "lateral");
  assert.ok(lateral.points.some((p) => p.value === null));
  assert.equal(lateral.points.length, JSON.parse(ggvText).envelope.speed_mps.length);
});

test("the offline graph catalog is the one the comparison pinned", async () => {
  const artifact = JSON.parse(comparisonText);
  const catalog = read("lab-graph-catalog.json");
  assert.equal(`sha256:${await sha256Hex(catalog)}`, artifact.configuration.graph_catalog);
  assert.ok(JSON.parse(catalog).graphs.some((g) => g.graph_id === artifact.graph_id));
});

const repo = (relpath) => readFileSync(new URL(`../../${relpath}`, import.meta.url), "utf-8");
const app = (name) => readFileSync(new URL(`../public/apps/${name}`, import.meta.url), "utf-8");

test("the embedded car and energy pages are byte copies of the repo's own pages, and pinned", async () => {
  assert.equal(app("car.html"), repo("web/baseline/mech-v0/f1-car-light.html"));
  assert.equal(app("ers.html"), repo("web/explainers/ers.html"));
  assert.equal(await sha256Hex(app("car.html")), PINS.carApp);
  assert.equal(await sha256Hex(app("ers.html")), PINS.ersApp);
});

test("the RISE outline is exactly what the extractor makes from the World's committed track file", async () => {
  const outlineText = read("rise-motordrome-outline.json");
  assert.equal(await sha256Hex(outlineText), PINS.riseOutline);
  const source = repo(SOURCE_RELPATH);
  assert.deepEqual(JSON.parse(outlineText), extractOutline(source));
  assert.equal(JSON.parse(outlineText).source.sha256, await sha256Hex(source));
});

test("the track outline reader keeps the credit and places every corner on the line", () => {
  const t = trackOutline(JSON.parse(read("rise-motordrome-outline.json")));
  assert.match(t.credit, /Alp Yalay/);
  assert.equal(t.licence, "CC BY-NC-SA 4.0");
  assert.equal(t.turns.length, 17);
  for (const turn of t.turns) assert.deepEqual([turn.x, turn.z], t.points[turn.sample]);
  assert.throws(() => trackOutline({ schema: "other/1" }), /not a/);
});

test("speed bands copy the artifact's two profiles without combining them", () => {
  const s = summarizeComparison(JSON.parse(comparisonText));
  const bands = speedBands(s);
  assert.deepEqual(bands.map((b) => b.id), ["qss", "world"]);
  assert.equal(bands[0].values, s.profile.qssMps);
  assert.equal(bands[1].values, s.profile.worldMps);
  assert.equal(bands[0].distanceM, s.profile.distanceM);
});
