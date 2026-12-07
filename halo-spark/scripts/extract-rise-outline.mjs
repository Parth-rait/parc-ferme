// Writes public/data/rise-motordrome-outline.json: the centreline and corner positions of RISE Motordrome,
// copied from the World's committed track file (world/public/tracks/rwanda_official/track_data.json).
// RISE Motordrome © 2026 Alp Yalay (LibreCorsa), CC BY-NC-SA 4.0. Change made: only the plan-view
// centreline (x, z rounded to 0.1 m) and the corner list are kept; elevation and everything else is dropped.
// Run from halo-spark/: node scripts/extract-rise-outline.mjs
import { readFileSync, writeFileSync } from "node:fs";
import { createHash } from "node:crypto";
import { fileURLToPath } from "node:url";

export const SOURCE_RELPATH = "world/public/tracks/rwanda_official/track_data.json";

/** The outline exactly as the page stores it. Pure: same input bytes, same output. */
export function extractOutline(sourceText) {
  const track = JSON.parse(sourceText);
  const round = (v) => Math.round(v * 10) / 10;
  const samples = track.samples;
  const nearest = (s) => samples.reduce((best, sample, i) => (Math.abs(sample.s - s) < Math.abs(samples[best].s - s) ? i : best), 0);
  return {
    schema: "halo.track_outline/1",
    source: {
      relpath: SOURCE_RELPATH,
      sha256: createHash("sha256").update(sourceText).digest("hex"),
      credit: "RISE Motordrome by Alp Yalay (LibreCorsa), https://librecorsa.org",
      licence: "CC BY-NC-SA 4.0",
      licence_url: "https://creativecommons.org/licenses/by-nc-sa/4.0/",
      changes: "plan-view centreline (x, z rounded to 0.1 m) and corner list only",
    },
    name: track.metadata.name,
    length_m: track.metadata.lengthMeters,
    direction: track.metadata.direction,
    points: samples.map((sample) => [round(sample.p[0]), round(sample.p[2])]),
    turns: track.turns.map((turn) => ({ number: turn.number, name: turn.complexName, sample: nearest(turn.sApprox) })),
  };
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const root = new URL("../../", import.meta.url);
  const text = readFileSync(new URL(SOURCE_RELPATH, root), "utf-8");
  writeFileSync(new URL("../public/data/rise-motordrome-outline.json", import.meta.url), `${JSON.stringify(extractOutline(text))}\n`);
  console.log("wrote public/data/rise-motordrome-outline.json");
}
