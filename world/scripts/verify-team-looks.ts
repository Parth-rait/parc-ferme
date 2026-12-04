// New in Parc Fermé (design): checks the display-only team/driver map (src/data/team-looks.ts). No simulation involved.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { FIELD_TEAMS, type FieldTeam } from "../src/data/field";
import { TEAM_LOOKS, DRIVER_LOOKS, liveryForTeam, lookForDriver, lookForTeam, teamColourForCode } from "../src/data/team-looks";

const HEX = /^#[0-9a-f]{6}$/i;

assert.equal(FIELD_TEAMS.length, 6);
for (const t of FIELD_TEAMS) {
  assert.ok(TEAM_LOOKS[t.slug], `no look for ${t.slug}`);
  const look = lookForTeam(t);
  for (const c of [look.primary, look.secondary, look.accent]) assert.match(c, HEX, `${t.slug} colour ${c}`);
  for (const d of t.drivers) assert.ok(DRIVER_LOOKS[d.code], `no driver look for ${d.code}`);
}
const primaries = FIELD_TEAMS.map((t) => lookForTeam(t).primary.toLowerCase());
assert.equal(new Set(primaries).size, 6, "team primaries must differ");

// Fallbacks: an unknown team or driver keeps its field values
const stranger: FieldTeam = { slug: "nobody-gp", name: "Nobody GP", color: "#123456", drivers: [] };
const fb = lookForTeam(stranger);
assert.equal(fb.name, "Nobody GP");
assert.equal(fb.primary, "#123456");
assert.equal(lookForDriver({ code: "ZZZ", name: "Zed Zee" }).name, "Zed Zee");
assert.equal(lookForDriver({ code: "ZZZ", name: "Zed Zee" }).code, "ZZZ");

// The livery handed to the car rig wears the look's colours
const rosso = FIELD_TEAMS.find((t) => t.slug === "scuderia-rosso")!;
const liv = liveryForTeam(rosso);
assert.equal(liv.primary, lookForTeam(rosso).primary);
assert.equal(liv.secondary, lookForTeam(rosso).secondary);
assert.equal(liv.accent, lookForTeam(rosso).accent);
// ... and its livery pictures: one atlas, the two sides and the top, each inside the atlas
assert.equal(liv.decals?.atlas, "/cars/f12026/liveries/team-scuderia-rosso/decals.svg");
assert.deepEqual(liv.decals?.decals.map((d) => d.face), ["left", "right", "top"]);
for (const d of liv.decals!.decals) assert.ok(d.rect.every((v) => v >= 0 && v <= 1) && d.rect[0] + d.rect[2] <= 1 && d.rect[1] + d.rect[3] <= 1, `rect ${d.rect}`);
// A team the map doesn't know paints its colours only
assert.equal(liveryForTeam(stranger).decals, undefined);

// The timing tower strip: a field code wears its team look, an unknown code keeps its own colour
assert.equal(teamColourForCode("LCL", "#000000"), lookForTeam(rosso).primary);
assert.equal(teamColourForCode("ZZZ", "#abcdef"), "#abcdef");

// Display only: never reaches into the simulation
const src = readFileSync(join(process.cwd(), "src/data/team-looks.ts"), "utf8");
assert.ok(!/lib\/sim/.test(src), "team-looks.ts must not import from lib/sim");

console.log("team looks ok:", FIELD_TEAMS.map((t) => lookForTeam(t).name).join(", "));
