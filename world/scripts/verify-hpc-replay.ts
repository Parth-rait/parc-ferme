import assert from "node:assert/strict";
import { mkdtemp, mkdir, readFile, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { syncWorldReplays } from "./sync-world-replays";
import { parseHpcReplayBundle, sampleHpcReplay } from "../src/lib/sim/hpc-replay";

const bundle = {
  schema: "parc.world.hpc_replay/1",
  replay_id: "w6-demo-ALZ-lap-1",
  session: {
    source_run_id: "w6-demo", race_id: "race-demo", track_id: "catalunya", vehicle_id: "f12026-car",
    driver_code: "ALZ", lap_number: 1, lap_time_s: 1, sample_interval_s: 1,
    source: "World W6 HPC simulation replay", evidence_class: "MODELLED", provenance_caveat: "World simulation.",
    world_commit: "70b4bf7fb42e410c91782687f49af1bb3ae0161b", available_channels: [
      "position_m", "speed_mps", "throttle_fraction", "brake_fraction", "steering_input", "gear", "engine_rpm",
      "distance_m", "yaw_rad",
    ], limitations: [],
  },
  frames: [
    { t_s: 0, distance_m: -1, position_m: [0, 0, 0], quaternion_xyzw: [0, 0, 0, 1], speed_mps: 10, throttle_fraction: 1, brake_fraction: 0, steering_input: 0, gear: 3, engine_rpm: 8000 },
    { t_s: 1, distance_m: 10, position_m: [10, 0, 0], quaternion_xyzw: [0, 0, 0, 1], speed_mps: 20, throttle_fraction: 0.5, brake_fraction: 0, steering_input: 0.2, gear: 4, engine_rpm: 9000 },
  ],
};

const parsed = parseHpcReplayBundle(bundle);
assert.equal(parsed.frames.length, 2);
assert.equal(parsed.frames[1].cars[0].speedKmh, 72);
assert.equal(sampleHpcReplay(parsed.bundle, 0.5).speed_mps, 15);
const partialChannels = ["position_m", "yaw_rad"];
const partialBundle = {
  ...bundle,
  session: { ...bundle.session, available_channels: partialChannels },
  frames: bundle.frames.map(({ t_s, distance_m, position_m, quaternion_xyzw }) => ({ t_s, distance_m, position_m, quaternion_xyzw })),
};
const partial = parseHpcReplayBundle(partialBundle);
assert.equal(partial.frames[0].cars[0].speedKmh, 0, "missing telemetry must not block pose replay");
assert.equal(sampleHpcReplay(partial.bundle, 0.5).speed_mps, undefined, "missing telemetry remains unavailable");
assert.throws(() => parseHpcReplayBundle({ ...bundle, session: { ...bundle.session, evidence_class: "MEASURED" } }), /MODELLED/);
assert.throws(() => parseHpcReplayBundle({ ...bundle, frames: [bundle.frames[1], bundle.frames[0]] }), /Invalid replay frame/);

async function main(): Promise<void> {
  const dir = await mkdtemp(join(tmpdir(), "parc-world-replay-"));
  const prior = process.env.PARC_WORLD_REPLAY_DIR;
  try {
  const sourceDir = join(dir, "source");
  const targetDir = join(dir, "static");
  await mkdir(sourceDir, { recursive: true });
  const bytes = Buffer.from(JSON.stringify(bundle));
  const digest = `sha256:${(await import("node:crypto")).createHash("sha256").update(bytes).digest("hex")}`;
  await writeFile(join(sourceDir, `${bundle.replay_id}.json`), bytes);
  await writeFile(join(sourceDir, "catalog.json"), JSON.stringify({
    schema: "parc.world.hpc_replay_catalog/1",
    runs: [{ replay_id: bundle.replay_id, bundle_file: `${bundle.replay_id}.json`, bundle_sha256: digest, session: bundle.session }],
  }));
  assert.equal(await syncWorldReplays(sourceDir, targetDir), 1);
  assert.deepEqual(JSON.parse(await readFile(join(targetDir, `${bundle.replay_id}.json`), "utf8")), bundle);
  assert.equal(JSON.parse(await readFile(join(targetDir, "catalog.json"), "utf8")).runs.length, 1);
  await writeFile(join(sourceDir, `${bundle.replay_id}.json`), "tampered");
  await assert.rejects(syncWorldReplays(sourceDir, targetDir), /checksum failed/);
  assert.deepEqual(JSON.parse(await readFile(join(targetDir, `${bundle.replay_id}.json`), "utf8")), bundle,
    "checksum failure must not replace already staged replay assets");
  } finally {
    if (prior === undefined) delete process.env.PARC_WORLD_REPLAY_DIR;
    else process.env.PARC_WORLD_REPLAY_DIR = prior;
    await rm(dir, { recursive: true, force: true });
  }

// When run against the ignored local/HPC catalogue, also validate the genuine exported World lap.
if (process.env.PARC_WORLD_REPLAY_DIR) {
  const catalog = JSON.parse(await readFile(join(process.env.PARC_WORLD_REPLAY_DIR, "catalog.json"), "utf8")) as {
    runs: Array<{ replay_id: string }>;
  };
  assert.ok(catalog.runs.length > 0, "genuine replay catalog must have at least one run");
  const bytes = await readFile(join(process.env.PARC_WORLD_REPLAY_DIR, catalog.runs[0].replay_id + ".json"));
  const hash = `sha256:${(await import("node:crypto")).createHash("sha256").update(bytes).digest("hex")}`;
  const entry = catalog.runs[0] as { bundle_sha256?: string };
  assert.equal(hash, entry.bundle_sha256, "genuine replay bundle must match the catalogue checksum");
  const realRaw = JSON.parse(bytes.toString("utf8"));
  const real = parseHpcReplayBundle(realRaw);
  assert.equal(real.bundle.session.source_run_id, "w6-2a6a2bf842730ceb");
  assert.equal(real.bundle.session.evidence_class, "MODELLED");
  assert.equal(real.bundle.session.track_id, "catalunya");
  assert.ok(real.frames.length > 1000, "genuine HPC lap should contain the recorded trajectory samples");
  const staged = await mkdtemp(join(tmpdir(), "parc-world-replay-static-"));
  try {
    assert.equal(await syncWorldReplays(process.env.PARC_WORLD_REPLAY_DIR, staged), catalog.runs.length);
    assert.deepEqual(JSON.parse(await readFile(join(staged, catalog.runs[0].replay_id + ".json"), "utf8")), realRaw);
  } finally {
    await rm(staged, { recursive: true, force: true });
  }
  console.log(`Loaded genuine World run ${real.bundle.session.source_run_id}: ${real.frames.length} frames, ${real.bundle.session.lap_time_s.toFixed(3)} s.`);
}

  console.log("Verified replay contract, SI mapping, telemetry interpolation, static lookup and bundle checksum rejection.");
}

void main().catch((error: unknown) => {
  console.error(error);
  process.exitCode = 1;
});
