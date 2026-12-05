//! Read-only v1 routes. Handlers are thin: validate the input, call the application layer, return DTOs.
use std::path::Path as FsPath;
use std::sync::Arc;

use axum::{
    extract::{rejection::QueryRejection, DefaultBodyLimit, Path, Query, State},
    http::StatusCode,
    middleware,
    routing::get,
    Json, Router,
};
use serde::Deserialize;
use serde_json::{json, Value};
use sha2::Digest;

use super::errors::ApiError;
use super::middleware::request_id;
use crate::adapters::{self, SystemAdapter};
use crate::application::lab_workspace::{self, CatalogError, CatalogQuery, LabWorkspaceConfig};
use crate::application::portal_overview::{self, PortalOverview};
use crate::application::submissions::{self, SubmissionConfig, SubmitError};
use crate::domain::ids;
use crate::domain::provenance::{probe_provenance, Attributed};
use crate::domain::runs::RunSummary;
use crate::domain::time::now_utc_rfc3339;
use crate::persistence::repositories::Store;

const DEFAULT_LIMIT: i64 = 20;
const MAX_LIMIT: i64 = 100;
const MAX_ARTIFACT_BYTES: u64 = 32 * 1024 * 1024;

#[derive(Clone)]
pub struct AppState {
    pub store: Store,
    pub adapters: Arc<Vec<Box<dyn SystemAdapter>>>,
    pub submissions: SubmissionConfig,
    pub lab_workspace: LabWorkspaceConfig,
}

pub fn build_router(store: Store, adapters: Vec<Box<dyn SystemAdapter>>) -> Router {
    build_router_with_submissions(store, adapters, SubmissionConfig::from_env())
}

pub fn build_router_with_submissions(
    store: Store,
    adapters: Vec<Box<dyn SystemAdapter>>,
    submissions: SubmissionConfig,
) -> Router {
    build_router_with_configs(store, adapters, submissions, LabWorkspaceConfig::from_env())
}

pub fn build_router_with_configs(
    store: Store,
    adapters: Vec<Box<dyn SystemAdapter>>,
    submissions: SubmissionConfig,
    lab_workspace: LabWorkspaceConfig,
) -> Router {
    let state = AppState {
        store,
        adapters: Arc::new(adapters),
        submissions,
        lab_workspace,
    };
    Router::new()
        .route("/api/v1/health", get(health))
        .route("/api/v1/systems", get(systems))
        .route("/api/v1/portal/overview", get(overview))
        .route("/api/v1/lab/catalog", get(lab_catalog))
        .route("/api/v1/lab/graphs", get(lab_graphs))
        .route("/api/v1/runs", get(list_runs).post(submit_run))
        .route("/api/v1/runs/{run_id}", get(get_run))
        .route("/api/v1/runs/{run_id}/artifacts", get(get_artifacts))
        .route("/api/v1/artifacts/{artifact_id}", get(get_artifact))
        .route("/api/v1/jobs/{job_id}", get(get_job))
        .fallback(route_not_found)
        .method_not_allowed_fallback(method_not_allowed)
        .layer(DefaultBodyLimit::max(1024 * 1024))
        .layer(middleware::from_fn(request_id))
        .with_state(state)
}

async fn lab_graphs(State(state): State<AppState>) -> Result<Json<Value>, ApiError> {
    let repo_dir = state.submissions.repo_dir;
    let result = tokio::task::spawn_blocking(move || lab_workspace::graph_catalog(&repo_dir))
        .await
        .map_err(|err| ApiError::internal(err.to_string()))?;
    match result {
        Ok(body) => Ok(Json(body)),
        Err(CatalogError::Unavailable(message)) => Err(ApiError::new(
            StatusCode::SERVICE_UNAVAILABLE,
            "LAB_GRAPH_CATALOG_UNAVAILABLE",
            message,
        )),
        Err(CatalogError::Corrupt(message)) => Err(ApiError::new(
            StatusCode::SERVICE_UNAVAILABLE,
            "LAB_GRAPH_CATALOG_INVALID",
            message,
        )),
        Err(CatalogError::Invalid(message)) => {
            Err(ApiError::bad_request("LAB_GRAPH_CATALOG_INVALID", message))
        }
    }
}

async fn lab_catalog(
    State(state): State<AppState>,
    query: Result<Query<CatalogQuery>, QueryRejection>,
) -> Result<Json<Value>, ApiError> {
    let Query(query) = query.map_err(|_| {
        ApiError::bad_request("INVALID_QUERY", "catalog query parameters are not valid")
    })?;
    let path = state.lab_workspace.catalog_json;
    let result = tokio::task::spawn_blocking(move || lab_workspace::catalog_page(&path, &query))
        .await
        .map_err(|err| ApiError::internal(err.to_string()))?;
    match result {
        Ok(body) => Ok(Json(body)),
        Err(CatalogError::Invalid(message)) => {
            Err(ApiError::bad_request("INVALID_CATALOG_QUERY", message))
        }
        Err(CatalogError::Unavailable(message)) => Err(ApiError::new(
            StatusCode::SERVICE_UNAVAILABLE,
            "LAB_CATALOG_UNAVAILABLE",
            format!("generated results catalog is unavailable: {message}"),
        )),
        Err(CatalogError::Corrupt(message)) => Err(ApiError::new(
            StatusCode::SERVICE_UNAVAILABLE,
            "LAB_CATALOG_INVALID",
            format!("generated results catalog is invalid: {message}"),
        )),
    }
}

#[derive(Debug, Deserialize)]
struct ListQuery {
    limit: Option<i64>,
}

async fn health(State(state): State<AppState>) -> Result<Json<Value>, ApiError> {
    state.store.ping().await.map_err(|err| {
        tracing::error!(error = %err, "health probe failed");
        ApiError::new(
            StatusCode::SERVICE_UNAVAILABLE,
            "DATABASE_UNAVAILABLE",
            "the platform database is not reachable",
        )
    })?;
    Ok(Json(json!({
        "status": "ok",
        "service": "parc-ferme-platform",
        "version": env!("CARGO_PKG_VERSION"),
        "database": Attributed { value: "ok".to_owned(), provenance: probe_provenance() },
    })))
}

async fn systems(State(state): State<AppState>) -> Json<Value> {
    let statuses = adapters::statuses(&state.adapters).await;
    Json(json!({ "generated_at_utc": now_utc_rfc3339(), "systems": statuses }))
}

async fn overview(State(state): State<AppState>) -> Result<Json<PortalOverview>, ApiError> {
    let body = portal_overview::build(&state.store, &state.adapters).await?;
    Ok(Json(body))
}

async fn list_runs(
    State(state): State<AppState>,
    query: Result<Query<ListQuery>, QueryRejection>,
) -> Result<Json<Value>, ApiError> {
    let Query(query) = query
        .map_err(|_| ApiError::bad_request("INVALID_QUERY", "query parameters are not valid"))?;
    let limit = query.limit.unwrap_or(DEFAULT_LIMIT);
    if !(1..=MAX_LIMIT).contains(&limit) {
        return Err(ApiError::bad_request(
            "INVALID_LIMIT",
            format!("limit must be between 1 and {MAX_LIMIT}"),
        ));
    }
    let manifests = state.store.list_runs(limit).await?;
    let runs: Vec<RunSummary> = manifests.iter().map(RunSummary::from_manifest).collect();
    Ok(Json(json!({ "runs": runs })))
}

async fn get_run(
    State(state): State<AppState>,
    Path(run_id): Path<String>,
) -> Result<Json<Value>, ApiError> {
    if !ids::is_valid_id(&run_id, "run") {
        return Err(ApiError::bad_request(
            "INVALID_RUN_ID",
            "run_id is not a run identifier",
        ));
    }
    match state.store.get_run(&run_id).await? {
        Some(manifest) => Ok(Json(manifest)),
        None => Err(ApiError::not_found(
            "RUN_NOT_FOUND",
            format!("no run with run_id {run_id}"),
        )),
    }
}

async fn get_artifacts(
    State(state): State<AppState>,
    Path(run_id): Path<String>,
) -> Result<Json<Value>, ApiError> {
    if !ids::is_valid_id(&run_id, "run") {
        return Err(ApiError::bad_request(
            "INVALID_RUN_ID",
            "run_id is not a run identifier",
        ));
    }
    let Some(_manifest) = state.store.get_run(&run_id).await? else {
        return Err(ApiError::not_found(
            "RUN_NOT_FOUND",
            format!("no run with run_id {run_id}"),
        ));
    };
    let artifacts = state.store.list_run_artifacts(&run_id).await?;
    Ok(Json(json!({"run_id": run_id, "artifacts": artifacts})))
}

async fn get_artifact(
    State(state): State<AppState>,
    Path(artifact_id): Path<String>,
) -> Result<Json<Value>, ApiError> {
    if !ids::is_valid_id(&artifact_id, "art") {
        return Err(ApiError::bad_request(
            "INVALID_ARTIFACT_ID",
            "artifact_id is not an artifact identifier",
        ));
    }
    let Some(artifact) = state.store.get_artifact(&artifact_id).await? else {
        return Err(ApiError::not_found(
            "ARTIFACT_NOT_FOUND",
            format!("no artifact with artifact_id {artifact_id}"),
        ));
    };
    let outputs_dir = state.submissions.outputs_dir;
    let expected_sha = artifact
        .get("sha256")
        .and_then(Value::as_str)
        .unwrap_or_default()
        .to_owned();
    let relpath = artifact
        .get("relpath")
        .and_then(Value::as_str)
        .unwrap_or_default()
        .to_owned();
    let loaded = tokio::task::spawn_blocking(move || {
        let relative = FsPath::new(&relpath);
        if relative.is_absolute()
            || relative
                .components()
                .any(|part| !matches!(part, std::path::Component::Normal(_)))
        {
            return Err("artifact path is not a safe relative path".to_owned());
        }
        let root = outputs_dir
            .canonicalize()
            .map_err(|err| format!("artifact store unavailable: {err}"))?;
        let path = root
            .join(relative)
            .canonicalize()
            .map_err(|err| format!("artifact file unavailable: {err}"))?;
        if !path.starts_with(&root) {
            return Err("artifact path escapes the configured output store".to_owned());
        }
        let metadata = std::fs::metadata(&path).map_err(|err| err.to_string())?;
        if metadata.len() > MAX_ARTIFACT_BYTES {
            return Err(format!("artifact exceeds {MAX_ARTIFACT_BYTES} bytes"));
        }
        let bytes = std::fs::read(path).map_err(|err| err.to_string())?;
        let actual_sha = format!("sha256:{:x}", sha2::Sha256::digest(&bytes));
        if actual_sha != expected_sha {
            return Err("artifact checksum does not match its registered checksum".to_owned());
        }
        let content = serde_json::from_slice::<Value>(&bytes)
            .map_err(|err| format!("registered JSON artifact is invalid: {err}"))?;
        Ok(content)
    })
    .await
    .map_err(|err| ApiError::internal(err.to_string()))?;
    match loaded {
        Ok(content) => Ok(Json(json!({
            "artifact_id": artifact_id,
            "sha256": artifact["sha256"],
            "media_type": artifact["media_type"],
            "content": content
        }))),
        Err(message) => Err(ApiError::new(
            StatusCode::SERVICE_UNAVAILABLE,
            "ARTIFACT_UNAVAILABLE",
            message,
        )),
    }
}

async fn submit_run(
    State(state): State<AppState>,
    headers: axum::http::HeaderMap,
    Json(envelope): Json<Value>,
) -> Result<(StatusCode, Json<Value>), ApiError> {
    let key = headers
        .get("idempotency-key")
        .and_then(|value| value.to_str().ok())
        .unwrap_or("");
    match submissions::submit(&state.store, state.submissions.clone(), key, &envelope).await {
        Ok(body) => Ok((StatusCode::ACCEPTED, Json(body))),
        Err(SubmitError::Invalid(message)) => {
            Err(ApiError::bad_request("INVALID_RUN_REQUEST", message))
        }
        Err(SubmitError::Conflict(message)) => Err(ApiError::new(
            StatusCode::CONFLICT,
            "IDEMPOTENCY_CONFLICT",
            message,
        )),
        Err(SubmitError::Database(error)) => Err(ApiError::internal(error)),
        Err(SubmitError::Corrupt(error)) => Err(ApiError::internal(error)),
    }
}

async fn get_job(
    State(state): State<AppState>,
    Path(job_id): Path<String>,
) -> Result<Json<Value>, ApiError> {
    if !ids::is_valid_id(&job_id, "job") {
        return Err(ApiError::bad_request(
            "INVALID_JOB_ID",
            "job_id is not a job identifier",
        ));
    }
    match state.store.get_job(&job_id).await? {
        Some(job) => Ok(Json(job)),
        None => Err(ApiError::not_found(
            "JOB_NOT_FOUND",
            format!("no job with job_id {job_id}"),
        )),
    }
}

async fn method_not_allowed() -> ApiError {
    ApiError::new(
        StatusCode::METHOD_NOT_ALLOWED,
        "METHOD_NOT_ALLOWED",
        "this route does not accept that method",
    )
}

async fn route_not_found() -> ApiError {
    ApiError::not_found("ROUTE_NOT_FOUND", "no such route under /api/v1")
}
