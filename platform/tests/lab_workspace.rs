mod common;

use parc_ferme_platform::adapters::{self, AdapterConfig};
use parc_ferme_platform::application::lab_workspace::{
    graph_catalog_with_world_input, LabWorkspaceConfig,
};
use parc_ferme_platform::application::submissions::SubmissionConfig;
use parc_ferme_platform::http::routes::build_router_with_configs;
use serde_json::json;
use std::path::PathBuf;

async fn build(catalog_json: PathBuf) -> axum::Router {
    let repo = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .parent()
        .unwrap()
        .to_path_buf();
    build_router_with_configs(
        common::open_store(&common::temp_database()).await,
        adapters::registry(&AdapterConfig::unreachable()).unwrap(),
        SubmissionConfig {
            repo_dir: repo.clone(),
            outputs_dir: repo.join("outputs"),
            python: "python3".into(),
        },
        LabWorkspaceConfig { catalog_json },
    )
}

#[tokio::test]
async fn catalog_endpoint_filters_and_pages_source_entries() {
    let dir = common::temp_dir("catalog-api");
    let path = dir.join("catalog.json");
    std::fs::write(&path, serde_json::to_vec(&json!({"milestones":{"W8_runs_api":{"entries":0,"by_kind":{}}},"entries":[
        {"id":"world-1","milestone":"W6","kind":"race","labels":["MODELLED"],"sources":["outputs/w6/world-1"]},
        {"id":"world-2","milestone":"W6","kind":"race","labels":["MODELLED"],"sources":["outputs/w6/world-2"]},
        {"id":"rl-1","milestone":"RL_strategy","kind":"training_run","labels":["MODELLED"],"sources":["outputs/learn/rl-1"]}
    ]})).unwrap()).unwrap();
    let app = build(path).await;
    let (status, _, body) = common::get_json(
        app,
        "/api/v1/lab/catalog?milestone=W6&kind=race&limit=1&offset=1",
        None,
    )
    .await;
    assert_eq!(status, axum::http::StatusCode::OK, "{body}");
    assert_eq!(body["total"], 2);
    assert_eq!(body["entries"].as_array().unwrap().len(), 1);
    assert_eq!(body["entries"][0]["id"], "world-2");
    assert_eq!(body["milestones"]["W6"]["by_kind"]["race"], 2);
    assert_eq!(body["milestones"]["W8_runs_api"]["entries"], 0);
}

#[tokio::test]
async fn missing_catalog_is_reported_as_unavailable_not_an_empty_success() {
    let dir = common::temp_dir("missing-catalog");
    let app = build(dir.join("not-generated.json")).await;
    let (status, _, body) = common::get_json(app, "/api/v1/lab/catalog", None).await;
    assert_eq!(status, axum::http::StatusCode::SERVICE_UNAVAILABLE);
    assert_eq!(body["code"], "LAB_CATALOG_UNAVAILABLE");
}

#[tokio::test]
async fn graph_catalog_publishes_registered_graph_and_pinned_input_hashes() {
    let app = build(common::temp_dir("graph-catalog").join("not-used.json")).await;
    let (status, _, body) = common::get_json(app, "/api/v1/lab/graphs", None).await;
    assert_eq!(status, axum::http::StatusCode::OK, "{body}");
    assert_eq!(body["schema"], "parc.lab.graph_catalog/1");
    assert_eq!(body["graphs"][0]["graph_id"], "world_ggv_to_qss");
    assert_eq!(body["graphs"][0]["version"], "1");
    assert_eq!(
        body["graphs"][0]["parameters"]["integrator"]["choices"][0],
        "implicit_trapezoid"
    );
    assert_eq!(
        body["configuration"]["graph_catalog"]
            .as_str()
            .unwrap()
            .len(),
        71
    );
    assert_eq!(body["input_artifacts"].as_array().unwrap().len(), 2);
    for input in body["input_artifacts"].as_array().unwrap() {
        assert!(input["sha256"].as_str().unwrap().starts_with("sha256:"));
        assert!(input["size_bytes"].as_u64().unwrap() > 0);
    }
}

#[test]
fn graph_catalog_registers_only_a_world_modelled_ggv_artifact_below_outputs() {
    let repo = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .parent()
        .unwrap()
        .to_path_buf();
    let suffix = ulid::Ulid::new().to_string();
    let relpath = PathBuf::from("outputs/world_inputs")
        .join(&suffix)
        .join("ggv_capability.json");
    let source = repo.join(&relpath);
    std::fs::create_dir_all(source.parent().unwrap()).unwrap();
    std::fs::copy(
        repo.join("contracts/lab/v1/fixtures/world_ggv_capability_v1.json"),
        &source,
    )
    .unwrap();

    let body = graph_catalog_with_world_input(&repo, Some(&relpath)).unwrap();
    let ggv = &body["input_artifacts"][0];
    assert_eq!(ggv["relpath"], relpath.to_string_lossy().as_ref());
    assert_eq!(ggv["evidence_class"][0], "MODELLED");
    assert_eq!(body["configuration"]["world_ggv"], ggv["sha256"]);

    let outside = PathBuf::from("../outside/ggv_capability.json");
    assert!(graph_catalog_with_world_input(&repo, Some(&outside)).is_err());
    std::fs::remove_dir_all(source.parent().unwrap()).unwrap();
}
