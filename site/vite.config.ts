import { defineConfig, type Plugin } from "vite";
import { createReadStream, existsSync, statSync, cpSync } from "node:fs";
import { extname, join, normalize, resolve } from "node:path";

// The existing applications stay independent. The car viewer (web/baseline/mech-v0) is served from where it lives
// at /apps/machine/ in development and copied beside the build, never edited.
const MACHINE = resolve(__dirname, "../web/baseline/mech-v0");
const TYPES: Record<string, string> = { ".html": "text/html", ".css": "text/css", ".js": "text/javascript", ".mjs": "text/javascript", ".json": "application/json" };

function linkedApps(): Plugin {
  return {
    name: "parc-linked-apps",
    configureServer(server) {
      server.middlewares.use("/apps/machine", (req, res, next) => {
        const rel = normalize(decodeURIComponent((req.url ?? "/").split("?")[0])).replace(/^[/\\]+/, "");
        const file = join(MACHINE, rel || "f1-car.html");
        if (!file.startsWith(MACHINE) || !existsSync(file) || !statSync(file).isFile()) return next();
        res.setHeader("Content-Type", TYPES[extname(file)] ?? "application/octet-stream");
        createReadStream(file).pipe(res);
      });
    },
    closeBundle() {
      cpSync(MACHINE, resolve(__dirname, "dist/apps/machine"), { recursive: true });
    },
  };
}

export default defineConfig({
  plugins: [linkedApps()],
  server: { port: 4173, strictPort: true },
  // three.js is most of the bundle; one chunk is fine for a single page
  build: { chunkSizeWarningLimit: 800 },
});
