import { defineConfig, type Plugin } from "vite";
import { createReadStream, existsSync, statSync, cpSync } from "node:fs";
import { extname, join, normalize, resolve } from "node:path";

// The existing applications stay independent. Their pages are served from where they live, unchanged:
//   /apps/machine/*     web/baseline/mech-v0   (the car viewer)
//   /apps/explainers/*  web/explainers         (ers.html, aero.html, once they are added)
// and copied beside the build. A missing file is a 404, never the site's own index page.
const LINKED: Record<string, string> = {
  "/apps/machine": resolve(__dirname, "../web/baseline/mech-v0"),
  "/apps/explainers": resolve(__dirname, "../web/explainers"),
};
const TYPES: Record<string, string> = { ".html": "text/html", ".css": "text/css", ".js": "text/javascript", ".mjs": "text/javascript", ".json": "application/json", ".png": "image/png", ".jpg": "image/jpeg", ".svg": "image/svg+xml" };

function linkedApps(): Plugin {
  return {
    name: "parc-linked-apps",
    configureServer(server) {
      for (const [mount, dir] of Object.entries(LINKED)) {
        server.middlewares.use(mount, (req, res) => {
          const rel = normalize(decodeURIComponent((req.url ?? "/").split("?")[0])).replace(/^[/\\]+/, "");
          const file = join(dir, rel);
          if (!rel || !file.startsWith(dir) || !existsSync(file) || !statSync(file).isFile()) {
            res.statusCode = 404;
            res.end("not in the repository");
            return;
          }
          res.setHeader("Content-Type", TYPES[extname(file)] ?? "application/octet-stream");
          if (req.method === "HEAD") return res.end();
          createReadStream(file).pipe(res);
        });
      }
    },
    closeBundle() {
      for (const [mount, dir] of Object.entries(LINKED)) {
        if (existsSync(dir)) cpSync(dir, resolve(__dirname, "dist" + mount), { recursive: true });
      }
    },
  };
}

// Where the landing page and lab.html link to the other apps. Local dev servers by default; for a hosted build set
// VITE_LINK_WORLD and VITE_LINK_HALO_SPARK to the public addresses (e.g. in the Cloudflare Pages project settings).
// Set here, before Vite reads the environment, so the %VITE_LINK_*% placeholders in the HTML always resolve.
for (const [key, fallback] of [
  ["VITE_LINK_WORLD", "http://localhost:3100"],
  ["VITE_LINK_HALO_SPARK", "http://127.0.0.1:4175"],
] as const) {
  process.env[key] = (process.env[key] || fallback).replace(/\/+$/, "");
}

export default defineConfig({
  plugins: [linkedApps()],
  // The Lab workspace calls the same-origin API. Development forwards /api to the local platform;
  // deployed hosting must route that same prefix to the platform service.
  server: {
    port: 4173,
    strictPort: true,
    proxy: { "/api": { target: "http://127.0.0.1:8080", changeOrigin: false } },
  },
  // three.js is most of the bundle; one chunk is fine for a single page
  build: {
    chunkSizeWarningLimit: 800,
    rollupOptions: {
      input: {
        index: resolve(__dirname, "index.html"), // the landing page
        "front-door": resolve(__dirname, "front-door.html"), // the 3D archive index, formerly index.html
        lab: resolve(__dirname, "lab.html"),
      },
    },
  },
});
