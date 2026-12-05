-- Platform schema v1 (SQLite now, PostgreSQL later).
-- Portable SQL: $n placeholders, TEXT for JSON and timestamps (RFC 3339 UTC, generated in Rust),
-- no AUTOINCREMENT, no database-side clocks. Statuses are kept as three separate columns.

CREATE TABLE IF NOT EXISTS run_requests (
    request_id TEXT PRIMARY KEY NOT NULL,
    body_json TEXT NOT NULL,
    registered_at_utc TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    session_id TEXT PRIMARY KEY NOT NULL,
    name TEXT NOT NULL,
    year INTEGER NOT NULL,
    body_json TEXT NOT NULL,
    registered_at_utc TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY NOT NULL,
    kind TEXT NOT NULL,
    mode TEXT NOT NULL,
    execution_status TEXT NOT NULL,
    assessment TEXT NOT NULL,
    verdict TEXT NOT NULL,
    evidence_classes TEXT NOT NULL,
    request_id TEXT REFERENCES run_requests (request_id),
    created_at_utc TEXT,
    body_json TEXT NOT NULL,
    registered_at_utc TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS compute_jobs (
    job_id TEXT PRIMARY KEY NOT NULL,
    run_id TEXT NOT NULL REFERENCES runs (run_id),
    backend TEXT NOT NULL,
    state TEXT NOT NULL,
    scheduler_job_id TEXT,
    body_json TEXT NOT NULL,
    registered_at_utc TEXT NOT NULL
);

-- SI values are the canonical columns. The original value and unit are kept beside them, so MJ and degC are not lost.
CREATE TABLE IF NOT EXISTS variable_values (
    variable_value_id TEXT PRIMARY KEY NOT NULL,
    variable_id TEXT NOT NULL,
    si_value REAL,
    si_unit TEXT,
    native_value REAL,
    native_unit TEXT,
    mode TEXT NOT NULL,
    evidence_classes TEXT NOT NULL,
    source_ref TEXT NOT NULL,
    body_json TEXT NOT NULL,
    registered_at_utc TEXT NOT NULL
);

-- Ready for later POST endpoints: one row per (scope, key). Scope is the method and route.
CREATE TABLE IF NOT EXISTS idempotency_keys (
    scope TEXT NOT NULL,
    idempotency_key TEXT NOT NULL,
    request_sha256 TEXT NOT NULL,
    resource_id TEXT,
    response_status INTEGER,
    response_body_json TEXT,
    created_at_utc TEXT NOT NULL,
    PRIMARY KEY (scope, idempotency_key)
);

-- One row per seeded fixture record, with the sha256 of the file it came from.
CREATE TABLE IF NOT EXISTS fixture_seed_ledger (
    record_id TEXT PRIMARY KEY NOT NULL,
    record_kind TEXT NOT NULL,
    source_file TEXT NOT NULL,
    source_sha256 TEXT NOT NULL,
    seeded_at_utc TEXT NOT NULL
);
