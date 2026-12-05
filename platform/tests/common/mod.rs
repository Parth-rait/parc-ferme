#![allow(dead_code)]
use std::path::{Path, PathBuf};

use axum::body::Body;
use axum::http::{HeaderMap, Request, StatusCode};
use axum::Router;
use http_body_util::BodyExt;
use parc_ferme_platform::adapters::{self, AdapterConfig};
use parc_ferme_platform::application::seed::{self, SeedReport};
use parc_ferme_platform::http::routes::build_router;
use parc_ferme_platform::persistence::{repositories::Store, sqlite};
use serde_json::Value;
use tower::ServiceExt;
use ulid::Ulid;

pub fn fixtures_dir() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR")).join("../contracts/platform/v1/fixtures")
}

pub fn read_fixture(name: &str) -> Value {
    let bytes = std::fs::read(fixtures_dir().join(name)).expect("fixture readable");
    serde_json::from_slice(&bytes).expect("fixture is JSON")
}

pub fn temp_database() -> PathBuf {
    std::env::temp_dir().join(format!("parc-platform-test-{}.sqlite", Ulid::new()))
}

pub async fn open_store(path: &Path) -> Store {
    Store::new(sqlite::open(path).await.expect("open and migrate"))
}

pub async fn seeded_store() -> (Store, SeedReport) {
    let store = open_store(&temp_database()).await;
    let report = seed::seed_fixtures(&store, &fixtures_dir())
        .await
        .expect("seed fixtures");
    (store, report)
}

pub fn router(store: Store) -> Router {
    router_with(store, &AdapterConfig::unreachable())
}

pub fn router_with(store: Store, config: &AdapterConfig) -> Router {
    build_router(store, adapters::registry(config).expect("adapter registry"))
}

/// A fresh directory under the system temp dir. It is never removed; names are unique per call.
pub fn temp_dir(prefix: &str) -> PathBuf {
    let dir = std::env::temp_dir().join(format!("parc-platform-{prefix}-{}", Ulid::new()));
    std::fs::create_dir_all(&dir).expect("create temp dir");
    dir
}

pub async fn get_json(
    app: Router,
    uri: &str,
    request_id: Option<&str>,
) -> (StatusCode, HeaderMap, Value) {
    let mut builder = Request::builder().method("GET").uri(uri);
    if let Some(id) = request_id {
        builder = builder.header("x-request-id", id);
    }
    let request = builder.body(Body::empty()).expect("request builds");
    let response = app.oneshot(request).await.expect("service is infallible");
    let status = response.status();
    let headers = response.headers().clone();
    let bytes = response
        .into_body()
        .collect()
        .await
        .expect("body")
        .to_bytes();
    let value = if bytes.is_empty() {
        Value::Null
    } else {
        serde_json::from_slice(&bytes).expect("JSON body")
    };
    (status, headers, value)
}
