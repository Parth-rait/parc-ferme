/**
 * Renders the 2026 prototype in each of the field's six team colours for the home hero and the Teams page:
 * `npm run team-heroes [-- <out dir>]` (a Parc Fermé addition, copied from render-car-thumbs.ts). Plain body colour from
 * config/world/field_2026.json (read through src/data/field_2026.json), now painted in each team look (src/data/team-looks.ts), no logos. Writes `<out dir>/<slug>.webp`,
 * 1200 px wide, transparent background; default `public/teams`.
 *
 * Original header of render-car-thumbs.ts follows.
 * Renders a picture of every car for the car browser: `npm run car-thumbs [-- <car id> ...]`.
 *
 * Bundles scripts/car-thumbs/render-team.ts, serves it next to `public/` (the cars' models load from their usual paths),
 * renders each car in headless Chromium with the game's own rig code and writes a 480 x 270 WebP beside the car:
 * `public/cars/<id>/thumb.webp` (the repository's 2026 prototype, which both repo cars drive: `public/lc26/thumb.webp`).
 * A hosted car's picture then goes up with it: `npm run upload-hosted -- public/cars/<id>/thumb.webp`.
 * Cars whose model files this copy doesn't have are skipped.
 */
import { createServer } from "node:http";
import { mkdtempSync, mkdirSync, readFileSync, rmSync, writeFileSync, existsSync, statSync } from "node:fs";
import { tmpdir } from "node:os";
import { extname, join, normalize } from "node:path";
import { build } from "esbuild";
import { chromium } from "playwright-core";
import sharp from "sharp";
import { TEAM_LOOKS } from "../src/data/team-looks";

const ROOT = process.cwd();
const PUBLIC = join(ROOT, "public");
const field = JSON.parse(readFileSync(join(ROOT, "src/data/field_2026.json"), "utf8")) as { drivers: { team: string; teamColorHex: string }[] };


const TYPES: Record<string, string> = {
  ".html": "text/html",
  ".js": "text/javascript",
  ".glb": "model/gltf-binary",
  ".json": "application/json",
  ".png": "image/png",
  ".svg": "image/svg+xml",
  ".jpg": "image/jpeg",
  ".webp": "image/webp",
  ".ktx2": "image/ktx2",
  ".wasm": "application/wasm",
  ".bin": "application/octet-stream",
};

async function main(): Promise<void> {
  process.env.NEXT_PUBLIC_HOSTED_CONTENT = "1";
  const outDir = process.argv[2] ? join(ROOT, process.argv[2]) : join(PUBLIC, "teams");
  const teams = new Map<string, string>();
  for (const d of field.drivers) teams.set(d.team, d.teamColorHex);
  // Parc Fermé design pass 3: each team's look (src/data/team-looks.ts) paints the render; the field colour is the fallback
  const work = mkdtempSync(join(tmpdir(), "team-heroes-"));
  await build({
    entryPoints: [join(ROOT, "scripts/car-thumbs/render-team.ts")],
    bundle: true,
    format: "esm",
    outfile: join(work, "render.js"),
    tsconfig: join(ROOT, "tsconfig.json"),
    define: { "process.env.NEXT_PUBLIC_BASE_PATH": '""', "process.env.NEXT_PUBLIC_HOSTED_CONTENT": '"1"', "process.env.NODE_ENV": '"production"' },
    logLevel: "warning",
  });
  writeFileSync(join(work, "index.html"), '<!doctype html><meta charset="utf-8"><body style="margin:0;background:transparent"><script type="module" src="/__thumbs/render.js"></script>');
  const server = createServer((req, res) => {
    const url = new URL(req.url ?? "/", "http://x");
    const file = url.pathname.startsWith("/__thumbs/")
      ? join(work, url.pathname.slice("/__thumbs/".length) || "index.html")
      : normalize(join(PUBLIC, decodeURIComponent(url.pathname)));
    if (!file.startsWith(work) && !file.startsWith(PUBLIC)) return void res.writeHead(403).end();
    if (!existsSync(file) || !statSync(file).isFile()) return void res.writeHead(404).end();
    res.writeHead(200, { "content-type": TYPES[extname(file)] ?? "application/octet-stream" }).end(readFileSync(file));
  });
  await new Promise<void>((r) => server.listen(0, "127.0.0.1", r));
  const port = (server.address() as { port: number }).port;
  const browser = await chromium.launch({
    headless: true,
    ...(process.env.CAR_THUMBS_CHROME ? { executablePath: process.env.CAR_THUMBS_CHROME } : { channel: "chrome" }),
    args: ["--use-angle=metal", "--enable-gpu", "--ignore-gpu-blocklist"],
  });
  mkdirSync(outDir, { recursive: true });
  let failed = 0;
  try {
    for (const [team, hex] of teams) {
      const slug = team.toLowerCase().normalize("NFD").replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
      const page = await browser.newPage({ viewport: { width: 1600, height: 900 } });
      page.on("pageerror", (e) => console.log(`        ${team} page error: ${e.message}`));
      const look = TEAM_LOOKS[slug];
      const q = look
        ? `primary=${encodeURIComponent(look.primary)}&secondary=${encodeURIComponent(look.secondary)}&accent=${encodeURIComponent(look.accent)}&team=${slug}`
        : `primary=${encodeURIComponent(hex)}`;
      await page.goto(`http://127.0.0.1:${port}/__thumbs/?${q}`);
      const result = await page
        .waitForFunction(() => window.__thumb ?? (window.__thumbError ? `error:${window.__thumbError}` : null), undefined, { timeout: 120_000 })
        .then((h) => h.jsonValue() as Promise<string>)
        .catch((e: unknown) => `error:${e instanceof Error ? e.message : String(e)}`);
      await page.close();
      if (result.startsWith("error:")) {
        console.log(`  FAIL  ${team}: ${result.slice(6)}`);
        failed++;
        continue;
      }
      const png = Buffer.from(result.slice(result.indexOf(",") + 1), "base64");
      const webp = await sharp(png).trim({ threshold: 1 }).resize(2000, 1000, { fit: "inside" }).webp({ quality: 90, alphaQuality: 92 }).toBuffer();
      writeFileSync(join(outDir, `${slug}.webp`), webp);
      console.log(`  ok    ${look ? `${look.name} ${look.primary}/${look.secondary}/${look.accent}` : `${team} ${hex}`} -> ${slug}.webp (${(webp.length / 1024).toFixed(1)} KB)`);
    }
  } finally {
    await browser.close();
    server.close();
    rmSync(work, { recursive: true, force: true });
  }
  if (failed) process.exit(1);
}

declare global {
  interface Window {
    __thumb?: string;
    __thumbError?: string;
  }
}

void main();
