/**
 * New in Parc Fermé (design): draws the six team liveries for the 2026 prototype as decal atlases
 * (`public/cars/f12026/liveries/team-<slug>/decals.svg`), from the team looks in src/data/team-looks.ts:
 *   node --import tsx scripts/build-team-liveries.ts
 *
 * Each atlas holds three pictures projected onto the body by render/livery-decals.ts (TEAM_DECAL_LAYOUT in
 * team-looks.ts says where): the whole left side, the whole right side and the whole top, drawn to the body's measured
 * shape (nose z 2.7 m, sidepods z 0.9 to -0.3 m at x 0.88 m, engine cover to z -1.8 m, rear wing z -2.1 to -2.7 m).
 * Each picture is mostly transparent: the stripes, fades, cut lines, numbers and names lie over the body's own paint
 * zones (primary / secondary / accent), so the floor and carbon parts keep their shape. Text is set in Saira (SIL OFL),
 * embedded in the file. No logos: a team's own artwork goes in public/brand/ for the menus only.
 */
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { FIELD_TEAMS } from "../src/data/field";
import { TEAM_DECAL_LAYOUT as L, lookForDriver, lookForTeam, type TeamLook } from "../src/data/team-looks";

const ROOT = process.cwd();
const FONT = readFileSync(join(ROOT, "src/app/fonts/saira-variable.woff2")).toString("base64");

// Side picture: body z (nose +2.7 .. tail -2.7) and y (0.05 .. 1.12) to pixels; the left side reads nose -> tail
const SX = L.side.px / L.side.size[0];
const SY = L.side.py / L.side.size[1];
const sideX = (z: number) => (L.side.z0 - z) * SX;
const sideY = (y: number) => (L.side.y1 - y) * SY;
const pts = (list: [number, number][]) => list.map(([z, y]) => `${sideX(z).toFixed(1)},${sideY(y).toFixed(1)}`).join(" ");
// Top picture: body x (+0.9 left .. -0.9 right) across, z (nose at the top) down
const TX = L.top.px / L.top.size[0];
const TY = L.top.py / L.top.size[1];
const topX = (x: number) => (L.top.size[0] / 2 - x) * TX;
const topY = (z: number) => (L.top.z0 - z) * TY;

const lum = (hex: string) => {
  const c = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((v) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4));
  return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
};
/** Ink that reads on a colour */
const inkOn = (hex: string) => (lum(hex) > 0.35 ? "#121214" : "#f5f5f5");

/**
 * Owner-supplied logos for the car (public/brand/livery/<slug>/<slot>.png or .svg): embedded at their slot when present.
 * Claude never draws or fetches them; without a file the slot keeps its text.
 */
type Slot = "sidepod" | "engine" | "nose" | "rearwing" | "left" | "right" | "top";
function logoFile(slug: string, slot: Slot): string | null {
  for (const [ext, mime] of [["png", "image/png"], ["svg", "image/svg+xml"], ["webp", "image/webp"]] as const) {
    const f = join(ROOT, "public/brand/livery", slug, `${slot}.${ext}`);
    if (existsSync(f)) return `data:${mime};base64,${readFileSync(f).toString("base64")}`;
  }
  return null;
}
const image = (href: string, cx: number, cy: number, w: number, h: number) =>
  `<image href="${href}" x="${(cx - w / 2).toFixed(1)}" y="${(cy - h / 2).toFixed(1)}" width="${w.toFixed(1)}" height="${h.toFixed(1)}" preserveAspectRatio="xMidYMid meet"/>`;

/** A carbon-fibre weave, for the floor's edge and the dark panels */
const CARBON = `<pattern id="cf" width="10" height="10" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="10" height="10" fill="#0a0a0b"/><rect width="5" height="5" fill="#202125"/><rect x="5" y="5" width="5" height="5" fill="#202125"/></pattern>`;

/** The shapes of one side, by style (body coordinates: z along, y up) */
function sideArt(look: TeamLook, id: string): string {
  const { primary: p, secondary: s, accent: a } = look;
  const sweep: [number, number][] = [[2.75, 0.3], [1.6, 0.33], [0.9, 0.36], [0.3, 0.46], [-0.4, 0.6], [-1.2, 0.72], [-2.0, 0.78], [-2.75, 0.8]];
  const below = (line: [number, number][]) => pts([...line, [-2.75, 0.0], [2.75, 0.0]]);
  const pin = (line: [number, number][], dy: number, w: number, c: string) =>
    `<polyline points="${pts(line.map(([z, y]) => [z, y + dy]))}" fill="none" stroke="${c}" stroke-width="${w * SY}" stroke-linejoin="round"/>`;
  const out: string[] = [];
  switch (look.style) {
    case "split": {
      // A dark lower sweep rising from the nose to the engine cover, edged with an accent pinstripe and a thin primary gap
      out.push(`<polygon points="${below(sweep)}" fill="${s}"/>`);
      out.push(pin(sweep, 0.012, 0.022, a));
      out.push(pin(sweep, 0.05, 0.008, a));
      out.push(pin(sweep, 0.085, 0.006, "#f5f5f5"));
      // A second sweep on the engine cover, high up
      out.push(`<polygon points="${pts([[-0.6, 1.12], [-0.6, 0.98], [-1.4, 0.9], [-2.75, 0.92], [-2.75, 1.12]])}" fill="${s}" opacity="0.9"/>`);
      out.push(pin([[-0.6, 0.98], [-1.4, 0.9], [-2.75, 0.92]], -0.012, 0.014, a));
      break;
    }
    case "fade": {
      // The rear half fades from the body colour into the secondary, with accent speed lines through the sidepod
      out.push(`<defs><linearGradient id="f${id}" x1="0" x2="1" y1="0" y2="0"><stop offset="0.3" stop-color="${s}" stop-opacity="0"/><stop offset="0.62" stop-color="${s}" stop-opacity="0.92"/><stop offset="1" stop-color="${s}"/></linearGradient></defs>`);
      out.push(`<rect x="0" y="0" width="${L.side.px}" height="${L.side.py}" fill="url(#f${id})"/>`);
      out.push(`<polygon points="${below(sweep.map(([z, y]) => [z, y - 0.08] as [number, number]))}" fill="${s}"/>`);
      for (let i = 0; i < 5; i++) {
        const y = 0.36 + i * 0.045;
        out.push(`<polyline points="${pts([[1.3 - i * 0.12, y], [-0.8 - i * 0.25, y + 0.05]])}" fill="none" stroke="${a}" stroke-width="${0.012 * SY}" stroke-linecap="round" opacity="${1 - i * 0.15}"/>`);
      }
      out.push(pin(sweep.map(([z, y]) => [z, y - 0.08] as [number, number]), 0.01, 0.016, a));
      break;
    }
    case "cut-lines": {
      // Angular cuts across the sidepod and engine cover in the secondary, each with an accent slash beside it
      const cut = (z: number, w: number, lean: number, c: string) =>
        `<polygon points="${pts([[z, 0.0], [z - w, 0.0], [z - w - lean, 1.12], [z - lean, 1.12]])}" fill="${c}"/>`;
      out.push(`<polygon points="${below(sweep.map(([z, y]) => [z, y - 0.06] as [number, number]))}" fill="${s}"/>`);
      out.push(cut(1.05, 0.3, 0.7, s), cut(0.62, 0.06, 0.7, a), cut(0.45, 0.03, 0.7, a));
      out.push(cut(-0.55, 0.5, 0.55, s), cut(-1.15, 0.07, 0.55, a));
      out.push(cut(-1.95, 0.9, 0.3, s));
      out.push(pin(sweep.map(([z, y]) => [z, y - 0.06] as [number, number]), 0.01, 0.014, a));
      break;
    }
    case "stripe": {
      // A long accent racing stripe from the nose to the tail, a dark lower band beneath
      const band: [number, number][] = sweep.map(([z, y]) => [z, y - 0.04]);
      out.push(`<polygon points="${below(band)}" fill="${s}"/>`);
      out.push(pin(band, 0.035, 0.05, a));
      out.push(pin(band, 0.085, 0.012, a));
      break;
    }
    case "solid":
    default: {
      out.push(`<polygon points="${below(sweep)}" fill="${s}"/>`);
      out.push(pin(sweep, 0.015, 0.02, a));
    }
  }
  // The floor's edge and the bargeboards in bare carbon, as on a real car
  out.push(`<polygon points="${pts([[2.75, 0.0], [2.75, 0.17], [1.2, 0.17], [0.9, 0.2], [-2.0, 0.2], [-2.75, 0.22], [-2.75, 0.0]])}" fill="url(#cf)"/>`);
  out.push(`<polygon points="${pts([[1.25, 0.2], [1.0, 0.2], [0.95, 0.5], [1.15, 0.52]])}" fill="url(#cf)" opacity="0.9"/>`);
  // The rear wing's endplates: a band of accent at the top, the secondary below
  out.push(`<rect x="${sideX(-2.05)}" y="${sideY(0.95)}" width="${sideX(-2.75) - sideX(-2.05)}" height="${(0.95 - 0.72) * SY}" fill="${s}"/>`);
  out.push(`<rect x="${sideX(-2.05)}" y="${sideY(0.95)}" width="${sideX(-2.75) - sideX(-2.05)}" height="${0.05 * SY}" fill="${a}"/>`);
  return out.join("");
}

/** The words of one side, never mirrored: the number on the engine cover, the team on the sidepod, the name on the endplate */
function sideText(look: TeamLook, number: string, mirror: boolean, driver = "", slug = ""): string {
  const X = (z: number) => (mirror ? L.side.px - sideX(z) : sideX(z));
  const ink = inkOn(look.primary);
  const t = (z: number, y: number, size: number, fill: string, text: string, opts = "") =>
    `<text x="${X(z).toFixed(1)}" y="${sideY(y).toFixed(1)}" font-size="${(size * SY).toFixed(1)}" fill="${fill}" text-anchor="middle" ${opts}>${text}</text>`;
  const at = (z: number) => X(z);
  // The small print every real car carries: rescue triangle by the cockpit, high-voltage mark on the sidepod, the
  // driver's name under the cockpit rim, the number on the front wing's endplate, a build line on the engine cover
  const rescue = (() => {
    const cx = at(0.98), cy = sideY(0.72), r = 0.05 * SY;
    return `<polygon points="${cx},${cy - r} ${cx + r * 1.1},${cy + r * 0.8} ${cx - r * 1.1},${cy + r * 0.8}" fill="#ffd400" stroke="#121214" stroke-width="${0.004 * SY}"/><text x="${cx}" y="${cy + r * 1.75}" font-size="${(0.022 * SY).toFixed(1)}" fill="${ink}" text-anchor="middle" font-weight="700">RESCUE</text>`;
  })();
  const volt = (() => {
    const cx = at(-0.25), cy = sideY(0.3), w = 0.07 * SY, h = 0.045 * SY;
    const b = 0.012 * SY;
    return `<rect x="${cx - w / 2}" y="${cy - h / 2}" width="${w}" height="${h}" rx="${0.006 * SY}" fill="#ffd400" stroke="#121214" stroke-width="${0.003 * SY}"/><polyline points="${cx + b * 0.4},${cy - h * 0.38} ${cx - b * 0.5},${cy + b * 0.1} ${cx + b * 0.5},${cy - b * 0.1} ${cx - b * 0.4},${cy + h * 0.38}" fill="none" stroke="#121214" stroke-width="${0.005 * SY}"/>`;
  })();
  const logo = (slot: Slot, z: number, y: number, w: number, h: number) => {
    const f = slug ? logoFile(slug, slot) : null;
    return f ? image(f, X(z), sideY(y), w * SX, h * SY) : null;
  };
  return [
    rescue,
    volt,
    driver ? t(0.6, 0.77, 0.045, ink, driver.toUpperCase(), `font-weight="700" letter-spacing="${0.004 * SY}"`) : "",
    t(2.38, 0.25, 0.06, look.accent, number, `font-weight="800" font-style="italic"`),
    t(-1.55, 0.47, 0.03, ink, "PARC FERMÉ · 2026 PROTOTYPE", `font-weight="700" letter-spacing="${0.003 * SY}" opacity="0.85"`),
    logo("engine", -1.05, 0.93, 0.5, 0.12) ?? "",
    logo("nose", 1.9, 0.5, 0.42, 0.1) ?? "",
    t(-1.0, 0.66, 0.3, look.accent, number, `font-weight="800" font-style="italic" stroke="${look.secondary}" stroke-width="${0.012 * SY}" paint-order="stroke"`),
    logo("sidepod", 0.3, 0.58, 0.75, 0.2) ?? t(0.3, 0.6, 0.11, ink, look.short.toUpperCase(), `font-weight="800" font-style="italic" letter-spacing="${0.01 * SY}"`),
    t(2.05, 0.44, 0.075, ink, number, `font-weight="800" font-style="italic"`),
    t(-2.4, 0.805, 0.055, look.accent === "#f5f5f5" ? look.primary : "#f5f5f5", look.short.toUpperCase(), `font-weight="800"`),
  ].join("");
}

function topArt(look: TeamLook, number: string, slug = ""): string {
  const { primary: p, secondary: s, accent: a } = look;
  const out: string[] = [];
  const stripe = (half: number, z0: number, z1: number, c: string) =>
    `<rect x="${topX(half)}" y="${topY(z0)}" width="${(2 * half) * TX}" height="${(z0 - z1) * TY}" fill="${c}"/>`;
  if (look.style === "stripe") out.push(stripe(0.09, 2.75, -1.9, a), stripe(0.035, 2.75, -1.9, s));
  else if (look.style === "split") out.push(stripe(0.05, 2.75, -1.9, s), stripe(0.015, 2.75, -1.9, a));
  else out.push(stripe(0.03, 2.75, -1.9, a));
  // The rear wing's top: the secondary with the team name, an accent edge
  out.push(stripe(0.6, -2.12, -2.75, s), stripe(0.6, -2.12, -2.18, a));
  const ink = "#f5f5f5";
  const wingLogo = slug ? logoFile(slug, "rearwing") : null;
  if (wingLogo) out.push(image(wingLogo, topX(0), topY(-2.45), 1.0 * TX, 0.3 * TY));
  else out.push(
    `<text x="${topX(0)}" y="${topY(-2.45)}" font-size="${0.16 * TY}" fill="${ink}" text-anchor="middle" dominant-baseline="middle" font-weight="800" font-style="italic">${look.short.toUpperCase()}</text>`
  );
  // The number on the nose, read from the front
  out.push(
    `<text transform="translate(${topX(0)},${topY(1.42)}) rotate(180)" font-size="${0.12 * TY}" fill="${inkOn(p)}" text-anchor="middle" dominant-baseline="middle" font-weight="800" font-style="italic">${number}</text>`
  );
  return out.join("");
}

function atlas(slug: string): string {
  const team = FIELD_TEAMS.find((t) => t.slug === slug)!;
  const look = lookForTeam(team);
  const first = lookForDriver(team.drivers[0]);
  const number = first.number || "1";
  const driver = first.name.split(" ").slice(1).join(" ");
  // The owner's own full livery pictures (public/brand/livery/<slug>/left|right|top.png), drawn to the layout in
  // public/brand/README.md, replace the drawn ones side by side
  const own = { left: logoFile(slug, "left"), right: logoFile(slug, "right"), top: logoFile(slug, "top") };
  const full = (href: string, w: number, h: number) => `<image href="${href}" x="0" y="0" width="${w}" height="${h}" preserveAspectRatio="none"/>`;
  const [, ly] = L.side.atlasLeft;
  const [, ry] = L.side.atlasRight;
  const [tx, ty] = L.top.atlasAt;
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${L.atlas}" height="${L.atlas}" viewBox="0 0 ${L.atlas} ${L.atlas}">
<style>@font-face{font-family:Saira;src:url(data:font/woff2;base64,${FONT}) format("woff2");font-weight:100 900;font-stretch:50% 125%}text{font-family:Saira,sans-serif;font-stretch:112%}</style>
<defs>${CARBON}</defs>
<g transform="translate(0,${ly})">${own.left ? full(own.left, L.side.px, L.side.py) : sideArt(look, "l") + sideText(look, number, false, driver, slug)}</g>
<g transform="translate(0,${ry})">${own.right ? full(own.right, L.side.px, L.side.py) : `<g transform="translate(${L.side.px},0) scale(-1,1)">${sideArt(look, "r")}</g>` + sideText(look, number, true, driver, slug)}</g>
<g transform="translate(${tx},${ty})">${own.top ? full(own.top, L.top.px, L.top.py) : topArt(look, number, slug)}</g>
</svg>`;
}

for (const t of FIELD_TEAMS) {
  const dir = join(ROOT, "public/cars/f12026/liveries", `team-${t.slug}`);
  mkdirSync(dir, { recursive: true });
  const svg = atlas(t.slug);
  writeFileSync(join(dir, "decals.svg"), svg);
  console.log(`  ok    ${lookForTeam(t).name} (${lookForTeam(t).style}) -> team-${t.slug}/decals.svg (${(svg.length / 1024).toFixed(0)} KB)`);
}
