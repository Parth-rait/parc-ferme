mod common;

use std::path::{Path, PathBuf};
use std::time::Duration;

use axum::http::StatusCode;
use axum::routing::get;
use axum::{Json, Router};
use axum::http::Request;
use axum::body::Body;
use http_body_util::BodyExt;
use parc_ferme_platform::adapters::config::closed_local_port;
use parc_ferme_platform::adapters::hpc::{self, HpcAdapter};
use parc_ferme_platform::adapters::lab::LabAdapter;
use parc_ferme_platform::adapters::pitwall::PitwallAdapter;
use parc_ferme_platform::adapters::world::WorldAdapter;
use parc_ferme_platform::adapters::{AdapterConfig, HealthReport, HealthState, HpcMode, SystemAdapter};
use serde_json::{json, Value};
use tower::ServiceExt;

const TEST_TIMEOUT: Duration = Duration::from_millis(400);

async fn serve(router: Router) -> String {
    let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.expect("bind");
    let addr = listener.local_addr().expect("addr");
    tokio::spawn(async move { axum::serve(listener, router).await.expect("serve") });
    format!("http://{addr}")
}

fn races_ok() -> Router {
    Router::new()
        .route("/health", get(|| async { Json(json!({"status": "ok"})) }))
        .route(
            "/api/races",
            get(|| async { Json(json!([{"race_id": "2024_monza"}, {"race_id": "2023_spa"}])) }),
        )
}

async fn check(adapter: &PitwallAdapter) -> HealthReport {
    adapter.health().await
}

fn write(path: &Path, contents: &str) {
    std::fs::create_dir_all(path.parent().expect("parent")).expect("mkdir");
    std::fs::write(path, contents).expect("write");
}

#[tokio::test]
async fn pitwall_ok_is_connected_and_counts_the_race_list() {
    let base = serve(races_ok()).await;
    let report = check(&PitwallAdapter::new(&base, TEST_TIMEOUT).unwrap()).await;
    assert_eq!(report.state, HealthState::Connected, "{}", report.reason);
    assert_eq!(report.details["races_listed"], 2);
}

#[tokio::test]
async fn pitwall_refused_is_offline_and_never_zero_races() {
    let base = format!("http://127.0.0.1:{}", closed_local_port());
    let report = check(&PitwallAdapter::new(&base, TEST_TIMEOUT).unwrap()).await;
    assert_eq!(report.state, HealthState::Offline);
    assert!(report.reason.contains("no response"), "{}", report.reason);
    assert_eq!(report.details, Value::Null);
}

#[tokio::test]
async fn pitwall_timeout_is_offline() {
    let slow = Router::new().route(
        "/health",
        get(|| async {
            tokio::time::sleep(Duration::from_secs(10)).await;
            Json(json!({"status": "ok"}))
        }),
    );
    let base = serve(slow).await;
    let report = check(&PitwallAdapter::new(&base, TEST_TIMEOUT).unwrap()).await;
    assert_eq!(report.state, HealthState::Offline);
    assert!(report.reason.contains("timed out"), "{}", report.reason);
}

#[tokio::test]
async fn pitwall_http_500_is_degraded() {
    let broken = Router::new().route("/health", get(|| async { StatusCode::INTERNAL_SERVER_ERROR }));
    let base = serve(broken).await;
    let report = check(&PitwallAdapter::new(&base, TEST_TIMEOUT).unwrap()).await;
    assert_eq!(report.state, HealthState::Degraded);
    assert!(report.reason.contains("500"), "{}", report.reason);
}

#[tokio::test]
async fn pitwall_malformed_health_json_is_degraded() {
    let malformed = Router::new().route("/health", get(|| async { "not json at all" }));
    let base = serve(malformed).await;
    let report = check(&PitwallAdapter::new(&base, TEST_TIMEOUT).unwrap()).await;
    assert_eq!(report.state, HealthState::Degraded);
    assert!(report.reason.contains("not JSON"), "{}", report.reason);
}

#[tokio::test]
async fn pitwall_health_ok_but_race_list_failing_is_degraded_not_connected() {
    let partial = Router::new()
        .route("/health", get(|| async { Json(json!({"status": "ok"})) }))
        .route("/api/races", get(|| async { StatusCode::INTERNAL_SERVER_ERROR }));
    let base = serve(partial).await;
    let report = check(&PitwallAdapter::new(&base, TEST_TIMEOUT).unwrap()).await;
    assert_eq!(report.state, HealthState::Degraded);
    assert!(report.reason.contains("/api/races"), "{}", report.reason);
}

#[tokio::test]
async fn pitwall_race_list_that_is_not_a_list_is_degraded() {
    let wrong = Router::new()
        .route("/health", get(|| async { Json(json!({"status": "ok"})) }))
        .route("/api/races", get(|| async { Json(json!({"races": 2})) }));
    let base = serve(wrong).await;
    let report = check(&PitwallAdapter::new(&base, TEST_TIMEOUT).unwrap()).await;
    assert_eq!(report.state, HealthState::Degraded);
}

#[test]
fn pitwall_rejects_a_url_without_http_scheme() {
    assert!(PitwallAdapter::new("127.0.0.1:8000", TEST_TIMEOUT).is_err());
}

fn lab_fixture(root: &Path) {
    write(&root.join("w6/pilot/r1/w6_run.json"), "{}");
    write(&root.join("w6/pilot/r2/w6_run.json"), "{}");
    write(&root.join("w6/pilot/r3/notes.txt"), "no run file here");
    write(&root.join("learn/a/summary.json"), "{}");
    write(&root.join("w5/study/x.json"), "{}");
    write(&root.join("w5/deep/er/y.json"), "{}");
    write(&root.join("w5/readme.txt"), "not counted");
}

#[tokio::test]
async fn lab_counts_each_kind_with_its_source_path() {
    let root = common::temp_dir("lab");
    lab_fixture(&root);
    let report = LabAdapter::new(root.clone(), None).unwrap().health().await;
    assert_eq!(report.state, HealthState::Connected, "{}", report.reason);
    let kinds = report.details["kinds"].as_array().unwrap();
    let count = |name: &str| kinds.iter().find(|k| k["kind"] == name).unwrap()["count"].as_u64().unwrap();
    assert_eq!(count("w6_corpus"), 2);
    assert_eq!(count("rl_lab"), 1);
    assert_eq!(count("w5_study"), 2);
    let w6 = kinds.iter().find(|k| k["kind"] == "w6_corpus").unwrap();
    assert!(w6["source"].as_str().unwrap().ends_with("w6/pilot"), "{}", w6["source"]);
    assert_eq!(report.details["capped"], false);
}

#[tokio::test]
async fn lab_missing_outputs_is_offline() {
    let missing = std::env::temp_dir().join("parc-platform-no-such-outputs-dir");
    let report = LabAdapter::new(missing, None).unwrap().health().await;
    assert_eq!(report.state, HealthState::Offline);
}

#[tokio::test]
async fn lab_empty_outputs_is_degraded_not_connected() {
    let root = common::temp_dir("lab-empty");
    let report = LabAdapter::new(root, None).unwrap().health().await;
    assert_eq!(report.state, HealthState::Degraded);
    assert!(report.reason.contains("no run outputs"), "{}", report.reason);
}

#[tokio::test]
async fn lab_runs_api_total_is_used_when_files_are_missing() {
    let api = Router::new()
        .route("/health", get(|| async { Json(json!({"status": "ok"})) }))
        .route("/runs", get(|| async { Json(json!({"total": 7, "runs": []})) }));
    let base = serve(api).await;
    let missing = std::env::temp_dir().join("parc-platform-no-such-outputs-dir-2");
    let report = LabAdapter::new(missing, Some(base)).unwrap().health().await;
    assert_eq!(report.state, HealthState::Connected, "{}", report.reason);
    assert_eq!(report.details["runs_api"]["total"], 7);
}

#[tokio::test]
async fn lab_runs_api_malformed_and_no_files_is_offline_with_reason() {
    let api = Router::new().route("/health", get(|| async { "garbage" }));
    let base = serve(api).await;
    let missing = std::env::temp_dir().join("parc-platform-no-such-outputs-dir-3");
    let report = LabAdapter::new(missing, Some(base)).unwrap().health().await;
    assert_eq!(report.state, HealthState::Offline);
    assert!(report.reason.contains("runs API"), "{}", report.reason);
}

fn world_tree(root: &Path, origin: &str) -> (PathBuf, PathBuf, PathBuf) {
    let world = root.join("world");
    write(&world.join("scripts/parc/race-export.ts"), "// stub for a file-presence check");
    let node = root.join("bin/node");
    write(&node, "");
    let outputs = root.join("outputs");
    let export = outputs.join("w6/corpus/runs/w6-1/export");
    write(&export.join("manifest.json"), &json!({
        "world_commit": "70b4bf7fb42e410c91782687f49af1bb3ae0161b",
        "provenance": {"origin": origin}
    }).to_string());
    write(&export.join("race.json"), "{}");
    (world, outputs, node)
}

#[tokio::test]
async fn world_is_connected_with_a_recent_world_manifest_and_runs_nothing() {
    let root = common::temp_dir("world");
    let (world, outputs, node) = world_tree(&root, "world");
    let adapter = WorldAdapter::new(world, outputs, node.display().to_string(), 14);
    let report = adapter.health().await;
    assert_eq!(report.state, HealthState::Connected, "{}", report.reason);
    assert_eq!(report.details["recent_manifests"], 1);
}

#[tokio::test]
async fn world_missing_race_export_script_is_offline() {
    let root = common::temp_dir("world-noscript");
    let (_, outputs, node) = world_tree(&root, "world");
    let adapter = WorldAdapter::new(root.join("no-world"), outputs, node.display().to_string(), 14);
    let report = adapter.health().await;
    assert_eq!(report.state, HealthState::Offline);
    assert!(report.reason.contains("race-export.ts"), "{}", report.reason);
}

#[tokio::test]
async fn world_missing_node_is_offline() {
    let root = common::temp_dir("world-nonode");
    let (world, outputs, _) = world_tree(&root, "world");
    let adapter = WorldAdapter::new(world, outputs, "parc-no-such-node-binary".to_owned(), 14);
    let report = adapter.health().await;
    assert_eq!(report.state, HealthState::Offline);
    assert!(report.reason.contains("node"), "{}", report.reason);
}

#[tokio::test]
async fn world_without_recent_world_manifests_is_degraded() {
    let root = common::temp_dir("world-lab-only");
    let (world, outputs, node) = world_tree(&root, "lab");
    let adapter = WorldAdapter::new(world, outputs, node.display().to_string(), 14);
    let report = adapter.health().await;
    assert_eq!(report.state, HealthState::Degraded, "{}", report.reason);
    assert_eq!(report.details["recent_manifests"], 0);
}

#[test]
fn squeue_sample_parses_states_and_keeps_pipes_in_names() {
    let sample = "20277|RUNNING|platform-test\n20278|PENDING|parc|w6\n18498_[0-3]|PENDING|parc-w6c\n";
    let rows = hpc::parse_squeue(sample).expect("parses");
    assert_eq!(rows.len(), 3);
    assert_eq!(rows[0].job_id, "20277");
    assert_eq!(rows[0].state, "RUNNING");
    assert_eq!(rows[1].name, "parc|w6");
    assert_eq!(rows[2].job_id, "18498_[0-3]");
}

#[test]
fn squeue_empty_output_is_zero_jobs_and_malformed_lines_fail() {
    assert!(hpc::parse_squeue("").unwrap().is_empty());
    assert!(hpc::parse_squeue("20277|RUNNING").is_err());
    assert!(hpc::parse_squeue("20277|running|x").is_err());
    assert!(hpc::parse_squeue("not-a-job|RUNNING|x").is_err());
}

#[tokio::test]
async fn hpc_off_the_cluster_is_unknown_not_on_hpc() {
    let report = HpcAdapter::new(HpcMode::Off, Some("parth.rait.pg26".to_owned())).health().await;
    assert_eq!(report.state, HealthState::Unknown);
    assert_eq!(report.reason, "not on HPC");
}

#[tokio::test]
async fn hpc_local_without_a_user_or_with_a_bad_user_is_unknown() {
    let none = HpcAdapter::new(HpcMode::Local, None).health().await;
    assert_eq!(none.state, HealthState::Unknown);
    let bad = HpcAdapter::new(HpcMode::Local, Some("a;rm".to_owned())).health().await;
    assert_eq!(bad.state, HealthState::Unknown);
    assert!(bad.reason.contains("characters"), "{}", bad.reason);
}

#[tokio::test]
async fn portal_overview_renders_every_system_when_one_is_offline() {
    let root = common::temp_dir("portal");
    let outputs = root.join("outputs");
    lab_fixture(&outputs);
    let (world, _outputs, node) = world_tree(&root, "world");
    let mut config = AdapterConfig::unreachable();
    config.outputs_dir = outputs;
    config.world_dir = world;
    config.node_bin = node.display().to_string();
    let store = common::open_store(&common::temp_database()).await;
    let app = common::router_with(store, &config);
    let (status, _, body) = common::get_json(app, "/api/v1/portal/overview", None).await;
    assert_eq!(status, StatusCode::OK);
    let systems = body["systems"].as_array().unwrap();
    assert_eq!(systems.len(), 4);
    let state = |id: &str| systems.iter().find(|s| s["id"] == id).unwrap()["state"].clone();
    assert_eq!(state("lab"), "CONNECTED");
    assert_eq!(state("world"), "CONNECTED");
    assert_eq!(state("pitwall"), "OFFLINE");
    assert_eq!(state("hpc"), "UNKNOWN");
    assert!(systems.iter().all(|s| !s["last_checked"].as_str().unwrap().is_empty()));
    let warnings: Vec<&str> = body["warnings"].as_array().unwrap().iter().map(|w| w.as_str().unwrap()).collect();
    assert!(warnings.iter().any(|w| w.starts_with("pitwall")));
    assert!(warnings.iter().all(|w| !w.starts_with("lab")));
    assert!(body["counts"]["runs"]["value"].is_number());
}

#[tokio::test]
async fn systems_endpoint_carries_last_checked_and_reason_per_system() {
    let config = AdapterConfig::unreachable();
    let store = common::open_store(&common::temp_database()).await;
    let app = common::router_with(store, &config);
    let response = app
        .oneshot(Request::builder().uri("/api/v1/systems").body(Body::empty()).unwrap())
        .await
        .unwrap();
    assert_eq!(response.status(), StatusCode::OK);
    let bytes = response.into_body().collect().await.unwrap().to_bytes();
    let body: Value = serde_json::from_slice(&bytes).unwrap();
    for system in body["systems"].as_array().unwrap() {
        assert!(system["reason"].is_string());
        assert!(system["last_checked"].is_string());
    }
}
