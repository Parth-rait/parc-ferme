import { createHash } from "node:crypto";
import { existsSync } from "node:fs";
import { mkdir, readFile, readdir, rm, writeFile } from "node:fs/promises";
import { basename, join, resolve } from "node:path";
import { pathToFileURL } from "node:url";

const CATALOG_SCHEMA = "parc.world.hpc_replay_catalog/1";
const BUNDLE_SCHEMA = "parc.world.hpc_replay/1";
const sha256 = (bytes: Buffer) => `sha256:${createHash("sha256").update(bytes).digest("hex")}`;

/** Verify a run catalog and stage only checksum-matching bundles into the static World asset directory. */
export async function syncWorldReplays(sourceDir: string, targetDir: string): Promise<number> {
  let raw: Buffer;
  try {
    raw = await readFile(join(sourceDir, "catalog.json"));
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code !== "ENOENT") throw error;
    await mkdir(targetDir, { recursive: true });
    await writeFile(join(targetDir, "catalog.json"), JSON.stringify({ schema: CATALOG_SCHEMA, runs: [] }, null, 2) + "\n");
    return 0;
  }
  const catalog = JSON.parse(raw.toString("utf8")) as { schema?: string; runs?: unknown[] };
  if (catalog.schema !== CATALOG_SCHEMA || !Array.isArray(catalog.runs)) throw new Error("World replay catalog schema is invalid");

  const verified: Array<{ entry: Record<string, unknown>; bytes: Buffer }> = [];
  for (const value of catalog.runs) {
    if (!value || typeof value !== "object") throw new Error("World replay catalog entry is invalid");
    const entry = value as Record<string, unknown>;
    const id = entry.replay_id;
    const file = entry.bundle_file;
    const session = entry.session as Record<string, unknown> | null;
    if (typeof id !== "string" || !/^[A-Za-z0-9_-]{1,128}$/.test(id) || file !== `${id}.json` || basename(String(file)) !== file ||
        typeof entry.bundle_sha256 !== "string" || !/^sha256:[0-9a-f]{64}$/.test(entry.bundle_sha256) ||
        !session || session.evidence_class !== "MODELLED" || session.source !== "World W6 HPC simulation replay" ||
        typeof session.source_run_id !== "string" || typeof session.track_id !== "string") {
      throw new Error("World replay catalog entry has invalid identity or provenance");
    }
    const bytes = await readFile(join(sourceDir, file));
    if (sha256(bytes) !== entry.bundle_sha256) throw new Error(`World replay checksum failed for ${file}`);
    const bundle = JSON.parse(bytes.toString("utf8")) as { schema?: string; replay_id?: string; session?: Record<string, unknown> };
    if (bundle.schema !== BUNDLE_SCHEMA || bundle.replay_id !== id || bundle.session?.evidence_class !== "MODELLED" ||
        bundle.session?.source_run_id !== session.source_run_id || bundle.session?.track_id !== session.track_id) {
      throw new Error(`World replay content does not match its catalogue entry: ${file}`);
    }
    verified.push({ entry, bytes });
  }

  await mkdir(targetDir, { recursive: true });
  const wanted = new Set(["catalog.json", ...verified.map(({ entry }) => String(entry.bundle_file))]);
  for (const name of await readdir(targetDir)) {
    if (name.endsWith(".json") && !wanted.has(name)) await rm(join(targetDir, name));
  }
  for (const { entry, bytes } of verified) await writeFile(join(targetDir, String(entry.bundle_file)), bytes);
  await writeFile(join(targetDir, "catalog.json"), raw);
  return verified.length;
}

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
  void (async () => {
    const target = resolve(process.cwd(), "public/sim-runs");
    const configuredSource = process.env.PARC_WORLD_REPLAY_DIR;
    const generatedSource = resolve(configuredSource ?? join(process.cwd(), "../outputs/world_replays"));
    // On a clean checkout the private/generated outputs directory is absent. In that case, verify and retain
    // replay bundles committed with the World app instead of replacing their catalogue with an empty one.
    const source = !configuredSource && !existsSync(generatedSource) ? target : generatedSource;
    const count = await syncWorldReplays(source, target);
    console.log(`Staged ${count} checksum-verified World replay bundle(s) in ${target}`);
  })().catch((error: unknown) => {
    console.error(error);
    process.exitCode = 1;
  });
}
