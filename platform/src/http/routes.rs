//! Read-only v1 routes. Handlers are thin: validate the input, call the application layer, return DTOs.
use std::sync::Arc;

use axum::{
    extract::{rejection::QueryRejection, Path, Query, State},
    http::StatusCode,
    middleware,
    routing::get,
    Json, Router,
};
use serde::Deserialize;
use serde_json::{json, Value};

use super::errors::ApiError;
use super::middleware::request_id;
use crate::adapters::{self, SystemAdapter};
use crate::application::portal_overview::{self, PortalOverview};
use crate::domain::ids;
use crate::domain::provenance::{probe_provenance, Attributed};
use crate::domain::runs::RunSummary;
use crate::domain::time::now_utc_rfc3339;
use crate::persistence::repositories::Store;

const DEFAULT_LIMIT: i64 = 20;
const MAX_LIMIT: i64 = 100;

#[derive(Clone)]
pub struct AppState {
    pub store: Store,
    pub adapters: Arc<Vec<Box<dyn SystemAdapter>>>,
}

pub fn build_router(store: Store, adapters: Vec<Box<dyn SystemAdapter>>) -> Router {
    let state = AppState { store, adapters: Arc::new(adapters) };
    Router::new()
        .route("/api/v1/health", get(health))
        .route("/api/v1/systems", get(systems))
        .route("/api/v1/portal/overview", get(overview))
        .route("/api/v1/runs", get(list_runs))
        .route("/api/v1/runs/{run_id}", get(get_run))
        .route("/api/v1/jobs/{job_id}", get(get_job))
        .fallback(route_not_found)
        .method_not_allowed_fallback(method_not_allowed)
        .layer(middleware::from_fn(request_id))
        .with_state(state)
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
    let Query(query) = query.map_err(|_| ApiError::bad_request("INVALID_QUERY", "query parameters are not valid"))?;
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
        return Err(ApiError::bad_request("INVALID_RUN_ID", "run_id is not a run identifier"));
    }
    match state.store.get_run(&run_id).await? {
        Some(manifest) => Ok(Json(manifest)),
        None => Err(ApiError::not_found("RUN_NOT_FOUND", format!("no run with run_id {run_id}"))),
    }
}

async fn get_job(
    State(state): State<AppState>,
    Path(job_id): Path<String>,
) -> Result<Json<Value>, ApiError> {
    if !ids::is_valid_id(&job_id, "job") {
        return Err(ApiError::bad_request("INVALID_JOB_ID", "job_id is not a job identifier"));
    }
    match state.store.get_job(&job_id).await? {
        Some(job) => Ok(Json(job)),
        None => Err(ApiError::not_found("JOB_NOT_FOUND", format!("no job with job_id {job_id}"))),
    }
}

async fn method_not_allowed() -> ApiError {
    ApiError::new(StatusCode::METHOD_NOT_ALLOWED, "METHOD_NOT_ALLOWED", "this route does not accept that method")
}

async fn route_not_found() -> ApiError {
    ApiError::not_found("ROUTE_NOT_FOUND", "no such route under /api/v1")
}
