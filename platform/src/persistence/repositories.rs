//! Queries and inserts. Values are bound with $n placeholders; JSON and timestamps are TEXT.
use serde_json::Value;
use sqlx::sqlite::{SqliteConnection, SqlitePool};
use thiserror::Error;

use crate::domain::runs::RunManifest;

#[derive(Debug, Error)]
pub enum StoreError {
    #[error("database error: {0}")]
    Database(#[from] sqlx::Error),
    #[error("stored record is not valid: {0}")]
    Corrupt(String),
}

#[derive(Clone)]
pub struct Store {
    pool: SqlitePool,
}

fn parse_json(text: &str) -> Result<Value, StoreError> {
    serde_json::from_str(text).map_err(|err| StoreError::Corrupt(err.to_string()))
}

impl Store {
    pub fn new(pool: SqlitePool) -> Self {
        Self { pool }
    }

    pub fn pool(&self) -> &SqlitePool {
        &self.pool
    }

    pub async fn ping(&self) -> Result<(), StoreError> {
        sqlx::query("SELECT 1").execute(&self.pool).await?;
        Ok(())
    }

    /// The stored manifest exactly as it was seeded.
    pub async fn get_run(&self, run_id: &str) -> Result<Option<Value>, StoreError> {
        let body = sqlx::query_scalar::<_, String>("SELECT body_json FROM runs WHERE run_id = $1")
            .bind(run_id)
            .fetch_optional(&self.pool)
            .await?;
        body.map(|text| parse_json(&text)).transpose()
    }

    pub async fn get_job(&self, job_id: &str) -> Result<Option<Value>, StoreError> {
        let body =
            sqlx::query_scalar::<_, String>("SELECT body_json FROM compute_jobs WHERE job_id = $1")
                .bind(job_id)
                .fetch_optional(&self.pool)
                .await?;
        body.map(|text| parse_json(&text)).transpose()
    }

    pub async fn get_artifact(&self, artifact_id: &str) -> Result<Option<Value>, StoreError> {
        let body = sqlx::query_scalar::<_, String>(
            "SELECT body_json FROM run_artifacts WHERE artifact_id = $1",
        )
        .bind(artifact_id)
        .fetch_optional(&self.pool)
        .await?;
        body.map(|text| parse_json(&text)).transpose()
    }

    pub async fn list_run_artifacts(&self, run_id: &str) -> Result<Vec<Value>, StoreError> {
        let bodies = sqlx::query_scalar::<_, String>(
            "SELECT body_json FROM run_artifacts WHERE run_id = $1 ORDER BY relpath",
        )
        .bind(run_id)
        .fetch_all(&self.pool)
        .await?;
        bodies.iter().map(|text| parse_json(text)).collect()
    }

    /// Most recent runs first (ULID order is time order).
    pub async fn list_runs(&self, limit: i64) -> Result<Vec<RunManifest>, StoreError> {
        let bodies = sqlx::query_scalar::<_, String>(
            "SELECT body_json FROM runs ORDER BY run_id DESC LIMIT $1",
        )
        .bind(limit)
        .fetch_all(&self.pool)
        .await?;
        bodies
            .iter()
            .map(|text| {
                serde_json::from_str::<RunManifest>(text)
                    .map_err(|err| StoreError::Corrupt(format!("run manifest: {err}")))
            })
            .collect()
    }

    async fn count(&self, sql: &'static str) -> Result<i64, StoreError> {
        Ok(sqlx::query_scalar::<_, i64>(sql)
            .fetch_one(&self.pool)
            .await?)
    }

    pub async fn count_runs(&self) -> Result<i64, StoreError> {
        self.count("SELECT COUNT(*) FROM runs").await
    }

    pub async fn count_sessions(&self) -> Result<i64, StoreError> {
        self.count("SELECT COUNT(*) FROM sessions").await
    }

    pub async fn count_active_jobs(&self) -> Result<i64, StoreError> {
        self.count("SELECT COUNT(*) FROM compute_jobs WHERE state IN ('QUEUED', 'RUNNING')")
            .await
    }

    /// The sha256 recorded for a seeded fixture record, if it has been seeded.
    pub async fn ledger_sha(&self, record_id: &str) -> Result<Option<String>, StoreError> {
        Ok(sqlx::query_scalar::<_, String>(
            "SELECT source_sha256 FROM fixture_seed_ledger WHERE record_id = $1",
        )
        .bind(record_id)
        .fetch_optional(&self.pool)
        .await?)
    }
}

pub struct NewRun<'a> {
    pub run_id: &'a str,
    pub kind: &'a str,
    pub mode: &'a str,
    pub execution: &'a str,
    pub assessment: &'a str,
    pub verdict: &'a str,
    pub evidence_classes: &'a str,
    pub request_id: Option<&'a str>,
    pub created_at_utc: Option<&'a str>,
    pub body_json: &'a str,
    pub registered_at_utc: &'a str,
}

pub async fn insert_run_request(
    conn: &mut SqliteConnection,
    request_id: &str,
    body_json: &str,
    registered_at_utc: &str,
) -> Result<(), sqlx::Error> {
    sqlx::query(
        "INSERT INTO run_requests (request_id, body_json, registered_at_utc) VALUES ($1, $2, $3) \
         ON CONFLICT (request_id) DO NOTHING",
    )
    .bind(request_id)
    .bind(body_json)
    .bind(registered_at_utc)
    .execute(conn)
    .await?;
    Ok(())
}

pub async fn insert_session(
    conn: &mut SqliteConnection,
    session_id: &str,
    name: &str,
    year: i64,
    body_json: &str,
    registered_at_utc: &str,
) -> Result<(), sqlx::Error> {
    sqlx::query(
        "INSERT INTO sessions (session_id, name, year, body_json, registered_at_utc) \
         VALUES ($1, $2, $3, $4, $5) ON CONFLICT (session_id) DO NOTHING",
    )
    .bind(session_id)
    .bind(name)
    .bind(year)
    .bind(body_json)
    .bind(registered_at_utc)
    .execute(conn)
    .await?;
    Ok(())
}

pub async fn insert_run(conn: &mut SqliteConnection, run: &NewRun<'_>) -> Result<(), sqlx::Error> {
    sqlx::query(
        "INSERT INTO runs (run_id, kind, mode, execution_status, assessment, verdict, evidence_classes, \
         request_id, created_at_utc, body_json, registered_at_utc) \
         VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11) ON CONFLICT (run_id) DO NOTHING",
    )
    .bind(run.run_id)
    .bind(run.kind)
    .bind(run.mode)
    .bind(run.execution)
    .bind(run.assessment)
    .bind(run.verdict)
    .bind(run.evidence_classes)
    .bind(run.request_id)
    .bind(run.created_at_utc)
    .bind(run.body_json)
    .bind(run.registered_at_utc)
    .execute(conn)
    .await?;
    Ok(())
}

pub async fn insert_ledger(
    conn: &mut SqliteConnection,
    record_id: &str,
    record_kind: &str,
    source_file: &str,
    source_sha256: &str,
    seeded_at_utc: &str,
) -> Result<(), sqlx::Error> {
    sqlx::query(
        "INSERT INTO fixture_seed_ledger (record_id, record_kind, source_file, source_sha256, seeded_at_utc) \
         VALUES ($1, $2, $3, $4, $5) ON CONFLICT (record_id) DO NOTHING",
    )
    .bind(record_id)
    .bind(record_kind)
    .bind(source_file)
    .bind(source_sha256)
    .bind(seeded_at_utc)
    .execute(conn)
    .await?;
    Ok(())
}
