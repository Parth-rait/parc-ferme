// Pure readers for the Lab and World artifacts Halo Spark displays. They compute no new figures:
// every number they return is copied from an artifact field, and every summary keeps its
// evidence labels. Shared by the page (via evidence.d.mts) and node --test.

/** SHA-256 pins of the checked-in data files. A file whose bytes differ is refused. */
export const PINS = Object.freeze({
  comparison: "3e79095504c0f33221e1d918e16909ac47835cf55db5edfa30d1995866c19790",
  laps: "2c8d39f0af0d5b8e4e25e10bba54bcf2a3a7e4114ed6c9531cd23d620574eb3c",
  ggv: "26c66ce319bceffceff4ac7c8d0c46799b28e4df40c6dc9707ceb043eb3f3347",
  riseOutline: "3003ec5a1a3e661d11ffcce993f7dc40354cdc142034f0359296f26f0f6af17c",
  carApp: "38401eeac0d0d99077cec81b2127f2a85e53c654d3973aadb8d534e519584f95",
  ersApp: "b9e2969f20573630e98bc04a51f670f3b412139069514eb6756125cf69e4d696",
});

export const OUTLINE_SCHEMA = "halo.track_outline/1";

export const COMPARISON_SCHEMA = "parc.lab.qss_world_comparison/1";
export const COMPARISON_GRAPH = "world_ggv_qss_vs_world_replay";

/** Hex SHA-256 of a string's UTF-8 bytes, using Web Crypto (browser and Node 20+). */
export async function sha256Hex(text) {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, "0")).join("");
}

/** Refuse an artifact that is not the registered comparison or that claims measured evidence. */
export function assertComparison(artifact) {
  if (!artifact || artifact.schema !== COMPARISON_SCHEMA) throw new Error(`not a ${COMPARISON_SCHEMA} artifact`);
  const evidence = artifact.provenance?.evidence_class;
  if (!Array.isArray(evidence) || !evidence.includes("MODELLED")) throw new Error("comparison artifact is not labelled MODELLED");
  if (evidence.includes("MEASURED")) throw new Error("a simulated comparison can never be MEASURED");
  return artifact;
}

/** Field-for-field summary of a comparison artifact. Nothing is recomputed. */
export function summarizeComparison(artifact) {
  assertComparison(artifact);
  const c = artifact.outputs.comparison;
  const w = artifact.outputs.world;
  const p = artifact.parameters ?? {};
  const assumed = Object.keys(p)
    .filter((key) => p[`${key}_label`] === "ASSUMED")
    .map((key) => ({ name: key, value: p[key], label: "ASSUMED" }));
  const differences = Object.entries(artifact.compatibility ?? {}).map(([name, entry]) => ({
    name,
    ggv: entry.ggv ?? null,
    world: entry.world ?? null,
    status: entry.status,
  }));
  return {
    schema: artifact.schema,
    graphId: artifact.graph_id,
    graphVersion: artifact.graph_version,
    evidence: [...artifact.provenance.evidence_class],
    caveats: { ...artifact.provenance.caveats },
    verdict: artifact.verdict,
    qssLapS: c.qss_lap_time_s,
    worldLapS: c.world_lap_time_s,
    deltaS: c.delta_s,
    deltaPct: c.delta_pct,
    maeMps: c.speed_mae_mps,
    rmseMps: c.speed_rmse_mps,
    maxAbsMps: c.speed_max_abs_mps,
    weighting: c.weighting,
    worldSamples: c.n_world_samples,
    dropped: c.n_dropped,
    qssConverged: artifact.outputs.qss.converged,
    profile: {
      distanceM: c.profile.distance_m,
      qssMps: c.profile.qss_speed_mps,
      worldMps: c.profile.world_speed_mps,
    },
    world: {
      sourceRunId: w.source_run_id,
      replayId: w.replay_id,
      lapNumber: w.lap_number,
      trackId: w.track_id,
      vehicleId: w.vehicle_id,
      worldCommit: w.world_commit,
      raceId: w.race_id,
    },
    parameters: { integrator: p.integrator, topKnotPolicy: p.top_knot_policy },
    assumed,
    differences,
    limitations: [...(artifact.limitations ?? [])],
    functions: (artifact.functions ?? []).map((f) => `${f.function_id}@${f.version}`),
    inputs: Object.entries(artifact.inputs ?? {}).map(([name, v]) => ({ name, relpath: v.relpath, sha256: v.sha256 })),
    sourceFiles: { ...(artifact.source_files ?? {}) },
    runtime: { ...(artifact.runtime ?? {}) },
  };
}

/**
 * World laps as recorded, each with the notes a reader needs to compare it fairly.
 * Only the lap the comparison used is marked comparable; the others keep their reason.
 */
export function classifyLaps(laps, comparisonLap) {
  return laps.map((lap) => {
    const notes = [];
    if (lap.lap_number === 1) notes.push("standing start");
    if (lap.pit_in) notes.push("pit in");
    if (lap.pit_out) notes.push("pit out");
    if (lap.track_state && lap.track_state !== "green") notes.push(lap.track_state);
    return {
      lap: lap.lap_number,
      timeS: lap.lap_time_s,
      driverId: lap.driver_id,
      compound: lap.compound_id,
      fuelKg: lap.fuel_mass_kg,
      notes,
      comparable: lap.lap_number === comparisonLap,
    };
  });
}

/** The three GGV curves, with the World's "no steady point" gaps kept as null. */
export function ggvSeries(ggv) {
  const e = ggv.envelope;
  const pick = (values) => e.speed_mps.map((speed, i) => ({ speed, value: values?.[i] ?? null }));
  return {
    provenance: ggv.manifest?.provenance ?? null,
    contextHash: ggv.context_hash,
    series: [
      { id: "lateral", name: "Lateral limit", points: pick(e.lateral_max_mps2) },
      { id: "drive", name: "Straight-line drive", points: pick(e.straight_drive_ax_mps2) },
      { id: "brake", name: "Straight-line braking", points: pick(e.straight_brake_ax_mps2) },
    ],
  };
}

/** QSS and World speed along the lap as two separate bands, copied from the profile. Nothing is subtracted. */
export function speedBands(summary) {
  const { distanceM, qssMps, worldMps } = summary.profile;
  return [
    { id: "qss", name: "Lab QSS", distanceM, values: qssMps },
    { id: "world", name: `World lap ${summary.world.lapNumber}`, distanceM, values: worldMps },
  ];
}

/** A circuit's plan-view outline with its credit; each corner is placed on its own centreline sample. */
export function trackOutline(outline) {
  if (!outline || outline.schema !== OUTLINE_SCHEMA) throw new Error(`not a ${OUTLINE_SCHEMA} outline`);
  return {
    name: outline.name,
    lengthM: outline.length_m,
    direction: outline.direction,
    credit: outline.source.credit,
    licence: outline.source.licence,
    licenceUrl: outline.source.licence_url,
    changes: outline.source.changes,
    sourceSha256: outline.source.sha256,
    points: outline.points,
    turns: outline.turns.map((t) => ({ number: t.number, name: t.name, sample: t.sample, x: outline.points[t.sample][0], z: outline.points[t.sample][1] })),
  };
}
