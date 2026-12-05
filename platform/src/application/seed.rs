//! Loads the contract fixtures into the database. Dispatches on content keys, not file names.
//! Each record's sha256 goes into the seed ledger; a record whose file has changed is refused.
use std::path::{Path, PathBuf};

use serde_json::Value;
use sha2::{Digest, Sha256};
use thiserror::Error;

use crate::domain::ids;
use crate::domain::runs::RunManifest;
use crate::domain::time::now_utc_rfc3339;
use crate::persistence::repositories::{self, NewRun, Store, StoreError};

#[derive(Debug, Error)]
pub enum SeedError {
    #[error("cannot read fixtures in {path}: {source}")]
    Read {
        path: String,
        source: std::io::Error,
    },
    #[error("{file}: {reason}")]
    Invalid { file: String, reason: String },
    #[error("{file}: {id} was seeded from a file with a different sha256; refusing to change seeded data")]
    Changed { file: String, id: String },
    #[error(transparent)]
    Store(#[from] StoreError),
    #[error("database error: {0}")]
    Database(#[from] sqlx::Error),
}

#[derive(Debug, Default, PartialEq, Eq)]
pub struct SeedReport {
    pub files: usize,
    pub inserted: Vec<String>,
    pub already_present: Vec<String>,
}

enum Record {
    RunRequest {
        request_id: String,
        body_json: String,
    },
    Session {
        session_id: String,
        name: String,
        year: i64,
        body_json: String,
    },
    Run {
        manifest: Box<RunManifest>,
        body_json: String,
    },
}

impl Record {
    fn id(&self) -> &str {
        match self {
            Record::RunRequest { request_id, .. } => request_id.as_str(),
            Record::Session { session_id, .. } => session_id.as_str(),
            Record::Run { manifest, .. } => manifest.run_id.as_str(),
        }
    }

    fn kind(&self) -> &'static str {
        match self {
            Record::RunRequest { .. } => "run_request",
            Record::Session { .. } => "session",
            Record::Run { .. } => "run",
        }
    }

    // Requests first (runs reference them), then sessions, then runs.
    fn rank(&self) -> u8 {
        match self {
            Record::RunRequest { .. } => 0,
            Record::Session { .. } => 1,
            Record::Run { .. } => 2,
        }
    }
}

fn invalid(file: &str, reason: impl Into<String>) -> SeedError {
    SeedError::Invalid {
        file: file.to_owned(),
        reason: reason.into(),
    }
}

fn string_field(value: &Value, key: &str, file: &str) -> Result<String, SeedError> {
    value
        .get(key)
        .and_then(Value::as_str)
        .map(str::to_owned)
        .ok_or_else(|| invalid(file, format!("{key} is missing or not a string")))
}

fn parse_record(file: &str, value: &Value) -> Result<Record, SeedError> {
    let body_json = serde_json::to_string(value).map_err(|err| invalid(file, err.to_string()))?;
    if value.get("output_artifacts").is_some() {
        let manifest: RunManifest = serde_json::from_value(value.clone())
            .map_err(|err| invalid(file, format!("not a valid run manifest: {err}")))?;
        manifest
            .validate()
            .map_err(|reason| invalid(file, reason))?;
        return Ok(Record::Run {
            manifest: Box::new(manifest),
            body_json,
        });
    }
    if value.get("cut").is_some() && value.get("scenario").is_some() {
        let request_id = string_field(value, "request_id", file)?;
        if !ids::is_valid_id(&request_id, "req") {
            return Err(invalid(file, "request_id is not a req_ identifier"));
        }
        return Ok(Record::RunRequest {
            request_id,
            body_json,
        });
    }
    if value.get("session_id").is_some() {
        let session_id = string_field(value, "session_id", file)?;
        if !ids::is_valid_id(&session_id, "ses") {
            return Err(invalid(file, "session_id is not a ses_ identifier"));
        }
        let name = string_field(value, "name", file)?;
        let year = value
            .get("year")
            .and_then(Value::as_i64)
            .ok_or_else(|| invalid(file, "year is missing or not an integer"))?;
        return Ok(Record::Session {
            session_id,
            name,
            year,
            body_json,
        });
    }
    Err(invalid(
        file,
        "unrecognised fixture: no run manifest, run request or session keys",
    ))
}

fn sha256_label(bytes: &[u8]) -> String {
    format!("sha256:{:x}", Sha256::digest(bytes))
}

fn enum_label<T: serde::Serialize>(value: &T) -> String {
    serde_json::to_value(value)
        .ok()
        .and_then(|v| v.as_str().map(str::to_owned))
        .unwrap_or_default()
}

pub async fn seed_fixtures(store: &Store, dir: &Path) -> Result<SeedReport, SeedError> {
    let mut paths: Vec<PathBuf> = std::fs::read_dir(dir)
        .map_err(|source| SeedError::Read {
            path: dir.display().to_string(),
            source,
        })?
        .filter_map(|entry| entry.ok().map(|e| e.path()))
        .filter(|path| path.extension().and_then(|e| e.to_str()) == Some("json"))
        // Dot-prefixed files are transfer temporaries (for example rsync's .!PID! partials); they are skipped.
        .filter(|path| {
            !path
                .file_name()
                .and_then(|n| n.to_str())
                .is_some_and(|n| n.starts_with('.'))
        })
        .collect();
    paths.sort();

    let mut planned: Vec<(String, String, Record)> = Vec::new();
    for path in &paths {
        let file = path
            .file_name()
            .map(|n| n.to_string_lossy().into_owned())
            .unwrap_or_default();
        let bytes = std::fs::read(path).map_err(|source| SeedError::Read {
            path: file.clone(),
            source,
        })?;
        let value: Value = serde_json::from_slice(&bytes)
            .map_err(|err| invalid(&file, format!("not JSON: {err}")))?;
        let record = parse_record(&file, &value)?;
        planned.push((file, sha256_label(&bytes), record));
    }
    planned.sort_by_key(|(_, _, record)| record.rank());

    let mut report = SeedReport {
        files: paths.len(),
        ..Default::default()
    };
    let mut to_insert: Vec<(String, String, Record)> = Vec::new();
    for (file, sha, record) in planned {
        match store.ledger_sha(record.id()).await? {
            Some(seeded) if seeded == sha => report.already_present.push(record.id().to_owned()),
            Some(_) => {
                return Err(SeedError::Changed {
                    file,
                    id: record.id().to_owned(),
                })
            }
            None => to_insert.push((file, sha, record)),
        }
    }

    let registered_at = now_utc_rfc3339();
    let mut tx = store.pool().begin().await?;
    for (file, sha, record) in &to_insert {
        match record {
            Record::RunRequest {
                request_id,
                body_json,
            } => {
                repositories::insert_run_request(&mut *tx, request_id, body_json, &registered_at)
                    .await?;
            }
            Record::Session {
                session_id,
                name,
                year,
                body_json,
            } => {
                repositories::insert_session(
                    &mut *tx,
                    session_id,
                    name,
                    *year,
                    body_json,
                    &registered_at,
                )
                .await?;
            }
            Record::Run {
                manifest,
                body_json,
            } => {
                let kind = enum_label(&manifest.kind);
                let mode = enum_label(&manifest.mode);
                let execution = enum_label(&manifest.status.execution);
                let assessment = enum_label(&manifest.status.assessment);
                let verdict = enum_label(&manifest.status.verdict);
                let evidence = serde_json::to_string(&manifest.provenance.evidence_class)
                    .unwrap_or_else(|_| "[]".to_owned());
                let request_id = manifest.request_id.value.as_deref();
                let created = manifest.created_at_utc.as_deref();
                let new_run = NewRun {
                    run_id: manifest.run_id.as_str(),
                    kind: &kind,
                    mode: &mode,
                    execution: &execution,
                    assessment: &assessment,
                    verdict: &verdict,
                    evidence_classes: &evidence,
                    request_id,
                    created_at_utc: created,
                    body_json,
                    registered_at_utc: &registered_at,
                };
                repositories::insert_run(&mut *tx, &new_run).await?;
            }
        }
        repositories::insert_ledger(
            &mut *tx,
            record.id(),
            record.kind(),
            file,
            sha,
            &registered_at,
        )
        .await?;
        report.inserted.push(record.id().to_owned());
    }
    tx.commit().await?;
    Ok(report)
}
