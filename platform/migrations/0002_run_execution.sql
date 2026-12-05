-- Platform schema v2: artifact registration for run outputs. Additive only; 0001 is not changed (sqlx checksums it).

-- One row per registered output file. relpath is relative to the outputs root; sha256 is of the file as written.
CREATE TABLE IF NOT EXISTS run_artifacts (
    artifact_id TEXT PRIMARY KEY NOT NULL,
    run_id TEXT NOT NULL REFERENCES runs (run_id),
    relpath TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    size_bytes INTEGER NOT NULL,
    media_type TEXT NOT NULL,
    body_json TEXT NOT NULL,
    registered_at_utc TEXT NOT NULL,
    UNIQUE (run_id, relpath)
);

-- One artifact_manifest per terminal run (contracts/platform/v1/artifact_manifest.schema.json), possibly empty.
CREATE TABLE IF NOT EXISTS artifact_manifests (
    artifact_manifest_id TEXT PRIMARY KEY NOT NULL,
    run_id TEXT NOT NULL UNIQUE REFERENCES runs (run_id),
    body_json TEXT NOT NULL,
    registered_at_utc TEXT NOT NULL
);
