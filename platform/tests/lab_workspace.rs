mod common;

use parc_ferme_platform::adapters::{self, AdapterConfig};
use parc_ferme_platform::application::lab_workspace::{
    graph_catalog_with_inputs, graph_catalog_with_world_input, LabWorkspaceConfig,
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

    let body = graph_catalog_with_world_input(&repo, Some(relpath.as_path())).unwrap();
    let ggv = &body["input_artifacts"][0];
    assert_eq!(ggv["relpath"], relpath.to_string_lossy().as_ref());
    assert_eq!(ggv["evidence_class"][0], "MODELLED");
    assert_eq!(body["configuration"]["world_ggv"], ggv["sha256"]);

    let outside = PathBuf::from("../outside/ggv_capability.json");
    assert!(graph_catalog_with_world_input(&repo, Some(&outside)).is_err());
    std::fs::remove_dir_all(source.parent().unwrap()).unwrap();
}

fn repo_root() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .parent()
        .unwrap()
        .to_path_buf()
}

/// Stages a synthetic parc.world.qss_inputs/1 set through the Python registration code, using the
/// full-lap synthetic source defined in tests/lab/test_platform_lab_runner.py. Returns the relpath.
pub fn stage_registration(repo: &std::path::Path, set_id: &str) -> PathBuf {
    let script = r#"
import importlib.util, pathlib, shutil, sys, tempfile
repo = pathlib.Path(sys.argv[1]); set_id = sys.argv[2]
spec = importlib.util.spec_from_file_location("platform_runner_tests", repo / "tests/lab/test_platform_lab_runner.py")
module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
import importlib
sys.path.insert(0, str(repo / 'src'))
pinned = importlib.import_module('parc')
pinned.__path__ = [str(repo / 'src' / 'parc')]
from parc.world.qss_inputs import stage_inputs
src = pathlib.Path(tempfile.mkdtemp())
try:
    module._full_lap_source(src)
    stage_inputs(repo, set_id=set_id, ggv=src / "ggv" / "ggv_capability.json", track_pack_dir=src / "pack",
                 world_run_dir=src / "run", driver_code="REF", lap_number=2, ds_m=5.0, curvature_window_m=60.0)
finally:
    shutil.rmtree(src, ignore_errors=True)
"#;
    let status = std::process::Command::new(repo.join(".venv/bin/python"))
        .arg("-c")
        .arg(script)
        .arg(repo)
        .arg(set_id)
        .env("PYTHONPATH", repo.join("src"))
        .current_dir(repo)
        .status()
        .expect("python is available");
    assert!(status.success(), "synthetic registration could not be staged");
    PathBuf::from("outputs/world_inputs").join(set_id).join("qss_inputs.json")
}

#[test]
fn qss_comparison_is_unavailable_without_a_registration_and_the_world_graph_is_unchanged() {
    let body = graph_catalog_with_inputs(&repo_root(), None, None).unwrap();
    assert_eq!(body["graphs"][0]["graph_id"], "world_ggv_to_qss");
    assert!(body["graphs"][0].get("available").is_none());
    assert_eq!(body["graphs"][1]["graph_id"], "world_ggv_qss_vs_world_replay");
    assert_eq!(body["graphs"][1]["available"], false);
    assert!(body["graphs"][1]["unavailable_reason"]
        .as_str()
        .unwrap()
        .contains("PLATFORM_WORLD_QSS_INPUTS_REL_PATH"));
    assert_eq!(body["input_artifacts"].as_array().unwrap().len(), 2);
    assert_eq!(body["configuration"]["graph_catalog"].as_str().unwrap().len(), 71);
}

#[test]
fn qss_registration_outside_world_inputs_or_with_a_bad_shape_is_unavailable() {
    for rel in [
        "outputs/elsewhere/set/qss_inputs.json",
        "outputs/world_inputs/set/../x/qss_inputs.json",
        "/abs/outputs/world_inputs/set/qss_inputs.json",
        "outputs/world_inputs/set/other.json",
    ] {
        let body = graph_catalog_with_inputs(&repo_root(), None, Some(std::path::Path::new(rel))).unwrap();
        assert_eq!(body["graphs"][1]["available"], false, "{rel}");
        assert_eq!(body["graphs"][0]["graph_id"], "world_ggv_to_qss");
    }
}

#[test]
fn qss_registration_with_a_tampered_file_is_unavailable_and_the_world_graph_still_serves() {
    let repo = repo_root();
    let set_id = format!("_rust_test_tamper_{}", std::process::id());
    let relpath = stage_registration(&repo, &set_id);
    let set_dir = repo.join("outputs/world_inputs").join(&set_id);

    let ok = graph_catalog_with_inputs(&repo, None, Some(relpath.as_path())).unwrap();
    assert_eq!(ok["graphs"][1]["available"], true, "{ok}");
    assert_eq!(ok["graphs"][1]["registration"]["track_id"], "synthetic_circle");
    assert_eq!(ok["graphs"][1]["input_artifacts"].as_array().unwrap().len(), 3);

    std::fs::write(set_dir.join("world_run/export/traces/REF.json"), "[]").unwrap();
    let tampered = graph_catalog_with_inputs(&repo, None, Some(relpath.as_path())).unwrap();
    assert_eq!(tampered["graphs"][1]["available"], false);
    assert!(tampered["graphs"][1]["unavailable_reason"]
        .as_str()
        .unwrap()
        .contains("sha256 mismatch"));
    assert_eq!(tampered["graphs"][0]["graph_id"], "world_ggv_to_qss");
    std::fs::remove_dir_all(&set_dir).unwrap();
}
