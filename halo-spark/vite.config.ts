import { defineConfig, type Connect } from "vite";
import { createReadStream, existsSync, mkdirSync, cpSync, writeFileSync } from "node:fs";
import { resolve, basename } from "node:path";

const PLATFORM = "http://127.0.0.1:8080";

// Answers /platform-status from the dev server itself, so the page can learn whether the Rust platform
// is up without a failed /api request in the browser console. It reports reachability only.
const platformStatus: Connect.NextHandleFunction = async (req, res, next) => {
  if (req.url !== "/platform-status") return next();
  let reachable = false;
  try {
    const response = await fetch(`${PLATFORM}/api/v1/health`, { signal: AbortSignal.timeout(1500) });
    reachable = response.ok;
  } catch {
    reachable = false;
  }
  res.setHeader("Content-Type", "application/json");
  res.setHeader("Cache-Control", "no-store");
  res.end(JSON.stringify({ reachable }));
};

// The archive photos live in the owner's brand folder (CLAUDE.md invariant 12); the page reads them from there.
const ARCHIVE = resolve(__dirname, "../world/public/brand/photos/archive");
const archive: Connect.NextHandleFunction = (req, res, next) => {
  const match = req.url?.match(/^\/archive\/([a-z0-9-]+\.(?:jpg|json))$/);
  if (!match) return next();
  const file = resolve(ARCHIVE, basename(match[1]));
  if (!existsSync(file)) { res.statusCode = 404; return res.end(); }
  res.setHeader("Content-Type", file.endsWith(".json") ? "application/json" : "image/jpeg");
  createReadStream(file).pipe(res);
};

// Look-development only (dev server, never built): the metal preview posts a canvas PNG here.
const saveRender: Connect.NextHandleFunction = (req, res, next) => {
  const match = req.url?.match(/^\/__look-dev\/save\?name=([a-z0-9-]+)$/);
  if (req.method !== "POST" || !match) return next();
  const chunks: Buffer[] = [];
  req.on("data", (c: Buffer) => chunks.push(c));
  req.on("end", () => {
    const dir = resolve(__dirname, "look-dev/renders");
    mkdirSync(dir, { recursive: true });
    writeFileSync(resolve(dir, `${match[1]}.png`), Buffer.concat(chunks));
    res.end("saved");
  });
};

// The workbench links back to the Parc Fermé site's Lab workspace. Local site by default; for a hosted build set
// VITE_LINK_SITE to the site's public address. Set here, before Vite reads the environment, so %VITE_LINK_SITE% resolves.
process.env.VITE_LINK_SITE = (process.env.VITE_LINK_SITE || "http://localhost:4173").replace(/\/+$/, "");

export default defineConfig({
  plugins: [
    {
      name: "archive-photos",
      configureServer: (server) => { server.middlewares.use(archive); server.middlewares.use(saveRender); },
      configurePreviewServer: (server) => { server.middlewares.use(archive); },
      closeBundle: () => { if (existsSync(resolve(__dirname, "dist"))) cpSync(ARCHIVE, resolve(__dirname, "dist/archive"), { recursive: true }); },
    },
    {
      name: "platform-status",
      configureServer: (server) => { server.middlewares.use(platformStatus); },
      configurePreviewServer: (server) => { server.middlewares.use(platformStatus); },
    },
  ],
  server: { proxy: { "/api": { target: PLATFORM, changeOrigin: false } } },
  preview: { proxy: { "/api": { target: PLATFORM, changeOrigin: false } } },
  build: { target: "es2022", chunkSizeWarningLimit: 900 },
});
