import { defineConfig, type Plugin } from "vite";
import { createReadStream, existsSync, statSync, cpSync } from "node:fs";
import { extname, join, normalize, resolve } from "node:path";

// The existing applications stay independent. Their pages are served from where they live, unchanged:
//   /apps/machine/*     web/baseline/mech-v0   (the car viewer)
//   /apps/explainers/*  web/explainers         (ers.html, aero.html, once they are added)
// Paths are relative to night-lap/.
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

export default defineConfig({
  plugins: [linkedApps()],
  // the dev port is left unspecified: the launcher passes it
  build: {
    chunkSizeWarningLimit: 800,
    rollupOptions: { input: { index: resolve(__dirname, "index.html"), archive: resolve(__dirname, "archive.html") } },
  },
});
