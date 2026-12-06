mod common;

use std::path::{Path, PathBuf};

use axum::{
    body::Body,
    http::{Request, StatusCode},
    Router,
};
use http_body_util::BodyExt;
use parc_ferme_platform::adapters::{self, AdapterConfig};
use parc_ferme_platform::application::lab_workspace::QSS_WORLD_ENV;
use parc_ferme_platform::application::submissions::SubmissionConfig;
use parc_ferme_platform::http::routes::build_router_with_submissions;
use serde_json::{json, Value};
use tower::ServiceExt;

fn request() -> Value {
    json!({
        "target_system":"lab",
        "run_request":{
            "schema_version":"1.0",
            "request_id":"req_01M92FPNH0GGZZV6JFWK115DQK",
            "run_id":{"value":null,"reason":"Minted by platform"},
            "external_refs":{},
            "kind":"lab_strategy_search",
            "engine":{"name":"synthetic_demo","version":null},
            "fidelity":null,
            "mode":"NOT_APPLICABLE",
            "cut":{"mode":"NOT_APPLICABLE","event_id":null,"session_id":null,"lap_number":null},
            "scenario":{"track_id":null,"laps":null,"cars":null,"track_length_m":null,"native_argv":[],"native_request":{"program":"synthetic_demo"}},
            "configuration":{"demo":"sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"},
            "inputs":[],
            "execution":{"seed":20261125,"replicate_count":1,"max_runtime_s":null,"resource_profile":null,"output_profile":null},
            "solver":{"name":null,"version":null,"options":{}},
            "world_commit":{"value":null,"reason":"World is not used"},
            "parent_run_id":{"value":null,"reason":"No parent run"},
            "created_at_utc":null,
            "notes":"Standalone synthetic Lab run"
        }
    })
}

fn graph_request(catalog: &Value) -> Value {
    let inputs: Vec<Value> = catalog["input_artifacts"]
        .as_array()
        .unwrap()
        .iter()
        .map(|input| {
            json!({
                "relpath":input["relpath"],
                "sha256":input["sha256"],
                "size_bytes":input["size_bytes"],
                "media_type":input["media_type"]
            })
        })
        .collect();
    json!({
        "target_system":"lab",
        "run_request":{
            "schema_version":"1.0",
            "request_id":"req_01M92FPNH0GGZZV6JFWK115DQK",
            "run_id":{"value":null,"reason":"Minted by platform"},
            "external_refs":{},
            "kind":"lab_qss",
            "engine":{"name":"lab_graph","version":"1"},
            "fidelity":"reduced_optimisation",
            "mode":"NOT_APPLICABLE",
            "cut":{"mode":"NOT_APPLICABLE","event_id":null,"session_id":null,"lap_number":null},
            "scenario":{
                "track_id":null,"laps":null,"cars":null,"track_length_m":1200.0,"native_argv":[],
                "native_request":{
                    "program":"world_ggv_to_qss","graph_id":"world_ggv_to_qss","graph_version":"1",
                    "parameters":{"top_knot_policy":"cap_at_last_valid","integrator":"implicit_trapezoid"}
                }
            },
            "configuration":catalog["configuration"],
            "inputs":inputs,
            "execution":{"seed":0,"replicate_count":1,"max_runtime_s":120.0,"resource_profile":"local-small","output_profile":"summary"},
            "solver":{"name":"qss","version":"1","options":{"integrator":"implicit_trapezoid"}},
            "world_commit":{"value":null,"reason":"Pinned source commit is carried by the World capability input."},
            "parent_run_id":{"value":null,"reason":"No parent run"},
            "created_at_utc":null,"notes":"Run registered World GGV capability through Lab QSS."
        }
    })
}

async fn post_run(app: Router, key: &str, request: Value) -> (StatusCode, Value) {
    let response = app
        .oneshot(
            Request::builder()
                .method("POST")
                .uri("/api/v1/runs")
                .header("content-type", "application/json")
                .header("idempotency-key", key)
                .body(Body::from(request.to_string()))
                .unwrap(),
        )
        .await
        .unwrap();
    let status = response.status();
    let bytes = response.into_body().collect().await.unwrap().to_bytes();
    (status, serde_json::from_slice(&bytes).unwrap())
}

#[tokio::test]
async fn synthetic_lab_submission_is_idempotent_and_registers_hashed_output() {
    let store = common::open_store(&common::temp_database()).await;
    let repo = Path::new(env!("CARGO_MANIFEST_DIR"))
        .parent()
        .unwrap()
        .to_path_buf();
    let python = repo.join(".venv/bin/python");
    let output_root = common::temp_dir("submission").join("outputs");
    let config = SubmissionConfig {
        repo_dir: repo,
        outputs_dir: output_root,
        python: python.display().to_string(),
    };
    let app = build_router_with_submissions(
        store.clone(),
        adapters::registry(&AdapterConfig::unreachable()).unwrap(),
        config,
    );
    let (status, first) = post_run(app.clone(), "same-request", request()).await;
    assert_eq!(status, StatusCode::ACCEPTED);
    let (status, second) = post_run(app.clone(), "same-request", request()).await;
    assert_eq!(status, StatusCode::ACCEPTED);
    assert_eq!(first["run_id"], second["run_id"]);
    assert_eq!(first["job_id"], second["job_id"]);
    let (status, same_body_new_key) = post_run(app.clone(), "retry-key", request()).await;
    assert_eq!(status, StatusCode::ACCEPTED);
    assert_eq!(first["run_id"], same_body_new_key["run_id"]);
    let mut changed = request();
    changed["run_request"]["notes"] = json!("different body");
    let (status, conflict) = post_run(app.clone(), "same-request", changed).await;
    assert_eq!(status, StatusCode::CONFLICT);
    assert_eq!(conflict["code"], "IDEMPOTENCY_CONFLICT");

    let run_id = first["run_id"].as_str().unwrap();
    let mut completed = None;
    for _ in 0..200 {
        let run = store.get_run(run_id).await.unwrap().unwrap();
        if run["status"]["execution"] == "SUCCEEDED" {
            completed = Some(run);
            break;
        }
        if run["status"]["execution"] == "FAILED" {
            panic!("synthetic execution failed: {run}");
        }
        tokio::time::sleep(std::time::Duration::from_millis(50)).await;
    }
    let run = completed.expect("background run reached SUCCEEDED");
    assert_eq!(
        run["provenance"]["evidence_class"],
        json!(["SYNTHETIC", "MODELLED"])
    );
    assert_eq!(run["external_refs"], json!({}));
    assert_eq!(run["checks"][0]["name"], "allow_list_program");
    assert!(run["provenance"]["native_labels"][0]
        .as_str()
        .unwrap()
        .contains("no external race data"));
    assert_eq!(run["status"]["assessment"], "UNKNOWN");
    assert_eq!(run["status"]["verdict"], "NOT_REVIEWED");
    assert_eq!(run["output_artifacts"].as_array().unwrap().len(), 1);
    let job = store
        .get_job(first["job_id"].as_str().unwrap())
        .await
        .unwrap()
        .unwrap();
    assert_eq!(job["state"], "SUCCEEDED");
    let (_, _, job_response) = common::get_json(
        app.clone(),
        &format!("/api/v1/jobs/{}", first["job_id"].as_str().unwrap()),
        None,
    )
    .await;
    assert_eq!(job_response["state"], "SUCCEEDED");
    let artifacts: i64 = sqlx::query_scalar("SELECT COUNT(*) FROM run_artifacts WHERE run_id = $1")
        .bind(run_id)
        .fetch_one(store.pool())
        .await
        .unwrap();
    assert_eq!(artifacts, 1);
    let manifests: i64 =
        sqlx::query_scalar("SELECT COUNT(*) FROM artifact_manifests WHERE run_id = $1")
            .bind(run_id)
            .fetch_one(store.pool())
            .await
            .unwrap();
    assert_eq!(manifests, 1);
    let (_, _, artifact_response) =
        common::get_json(app, &format!("/api/v1/runs/{run_id}/artifacts"), None).await;
    assert_eq!(artifact_response["artifacts"].as_array().unwrap().len(), 1);
}

#[tokio::test]
async fn registered_world_ggv_qss_graph_runs_through_platform_and_artifact_is_retrievable() {
    let store = common::open_store(&common::temp_database()).await;
    let repo = Path::new(env!("CARGO_MANIFEST_DIR"))
        .parent()
        .unwrap()
        .to_path_buf();
    let output_root = common::temp_dir("lab-graph-e2e").join("outputs");
    let app = build_router_with_submissions(
        store.clone(),
        adapters::registry(&AdapterConfig::unreachable()).unwrap(),
        SubmissionConfig {
            repo_dir: repo.clone(),
            outputs_dir: output_root,
            python: repo.join(".venv/bin/python").display().to_string(),
        },
    );

    let (_, _, graph_catalog) = common::get_json(app.clone(), "/api/v1/lab/graphs", None).await;
    assert_eq!(graph_catalog["graphs"][0]["graph_id"], "world_ggv_to_qss");
    let (status, accepted) =
        post_run(app.clone(), "lab-graph-e2e", graph_request(&graph_catalog)).await;
    assert_eq!(status, StatusCode::ACCEPTED, "{accepted}");

    let run_id = accepted["run_id"].as_str().unwrap();
    let mut run = None;
    for _ in 0..200 {
        let value = store.get_run(run_id).await.unwrap().unwrap();
        match value["status"]["execution"].as_str() {
            Some("SUCCEEDED") => {
                run = Some(value);
                break;
            }
            Some("FAILED") => panic!("graph execution failed: {value}"),
            _ => tokio::time::sleep(std::time::Duration::from_millis(50)).await,
        }
    }
    let run = run.expect("registered graph run should complete");
    assert_eq!(run["kind"], "lab_qss");
    assert_eq!(run["status"]["assessment"], "UNKNOWN");
    assert_eq!(run["status"]["verdict"], "NOT_REVIEWED");
    assert_eq!(run["inputs"].as_array().unwrap().len(), 2);
    assert_eq!(run["provenance"]["evidence_class"], json!(["MODELLED", "ASSUMED", "SYNTHETIC"]));
    assert!(run["provenance"]["native_labels"][0]
        .as_str().unwrap().contains("checksum-pinned World simulator export"));
    let registered_inputs = run["inputs"].as_array().unwrap();
    for expected in graph_catalog["input_artifacts"].as_array().unwrap() {
        assert!(registered_inputs.iter().any(|actual| {
            actual["relpath"] == expected["relpath"] && actual["sha256"] == expected["sha256"]
        }), "run must retain the catalogued input path and checksum: {expected}");
    }
    assert!(run["output_artifacts"][0]["sha256"]
        .as_str()
        .unwrap()
        .starts_with("sha256:"));

    let (_, _, artifacts) = common::get_json(
        app.clone(),
        &format!("/api/v1/runs/{run_id}/artifacts"),
        None,
    )
    .await;
    let artifact_id = artifacts["artifacts"][0]["artifact_id"].as_str().unwrap();
    let (status, _, result) = common::get_json(
        app.clone(),
        &format!("/api/v1/artifacts/{artifact_id}"),
        None,
    )
    .await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(result["content"]["graph_id"], "world_ggv_to_qss");
    assert!(result["content"]["outputs"]["lap_time_s"].as_f64().unwrap() > 0.0);

    let mut reproduction = graph_request(&graph_catalog);
    reproduction["run_request"]["request_id"] =
        json!(parc_ferme_platform::domain::ids::mint("req"));
    let (status, reproduced) =
        post_run(app.clone(), "lab-graph-independent-reproduction", reproduction).await;
    assert_eq!(status, StatusCode::ACCEPTED, "{reproduced}");
    let reproduction_run_id = reproduced["run_id"].as_str().unwrap();
    let mut reproduction_run = None;
    for _ in 0..200 {
        let value = store.get_run(reproduction_run_id).await.unwrap().unwrap();
        match value["status"]["execution"].as_str() {
            Some("SUCCEEDED") => {
                reproduction_run = Some(value);
                break;
            }
            Some("FAILED") => panic!("reproduced graph execution failed: {value}"),
            _ => tokio::time::sleep(std::time::Duration::from_millis(50)).await,
        }
    }
    assert!(
        reproduction_run.is_some(),
        "saved graph configuration did not complete a second run"
    );
    let (_, _, reproduced_artifacts) = common::get_json(
        app,
        &format!("/api/v1/runs/{reproduction_run_id}/artifacts"),
        None,
    )
    .await;
    assert_eq!(
        reproduced_artifacts["artifacts"][0]["sha256"],
        artifacts["artifacts"][0]["sha256"],
        "independent run of the saved graph configuration must reproduce identical artifact bytes"
    );
}

#[tokio::test]
async fn failed_registered_graph_execution_cannot_register_a_successful_run_or_artifact() {
    let store = common::open_store(&common::temp_database()).await;
    let repo = Path::new(env!("CARGO_MANIFEST_DIR"))
        .parent()
        .unwrap()
        .to_path_buf();
    let app = build_router_with_submissions(
        store.clone(),
        adapters::registry(&AdapterConfig::unreachable()).unwrap(),
        SubmissionConfig {
            repo_dir: repo.clone(),
            outputs_dir: common::temp_dir("lab-graph-failure").join("outputs"),
            python: "/missing/parc-python-runtime".into(),
        },
    );
    let (_, _, catalog) = common::get_json(app.clone(), "/api/v1/lab/graphs", None).await;
    let (status, accepted) = post_run(
        app.clone(),
        "lab-graph-runtime-failure",
        graph_request(&catalog),
    )
    .await;
    assert_eq!(status, StatusCode::ACCEPTED, "{accepted}");
    let run_id = accepted["run_id"].as_str().unwrap();
    let job_id = accepted["job_id"].as_str().unwrap();

    let mut failed = None;
    for _ in 0..200 {
        let value = store.get_run(run_id).await.unwrap().unwrap();
        if value["status"]["execution"] == "FAILED" {
            failed = Some(value);
            break;
        }
        tokio::time::sleep(std::time::Duration::from_millis(50)).await;
    }
    let run = failed.expect("runtime launch failure should reach FAILED");
    assert_eq!(run["status"]["assessment"], "UNKNOWN");
    assert_eq!(run["status"]["verdict"], "NOT_REVIEWED");
    assert!(run["output_artifacts"].as_array().unwrap().is_empty());

    let job = store.get_job(job_id).await.unwrap().unwrap();
    assert_eq!(job["state"], "FAILED");
    let (_, _, artifacts) =
        common::get_json(app, &format!("/api/v1/runs/{run_id}/artifacts"), None).await;
    assert!(artifacts["artifacts"].as_array().unwrap().is_empty());
}

/// Stages a synthetic parc.world.qss_inputs/1 set through the Python registration code, using the
/// full-lap synthetic source defined in tests/lab/test_platform_lab_runner.py. Returns the relpath.
fn stage_registration(repo: &std::path::Path, set_id: &str) -> PathBuf {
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

fn qss_request(catalog: &Value) -> Value {
    let graph = &catalog["graphs"][1];
    let inputs: Vec<Value> = graph["input_artifacts"]
        .as_array()
        .unwrap()
        .iter()
        .map(|input| {
            json!({
                "relpath":input["relpath"],
                "sha256":input["sha256"],
                "size_bytes":input["size_bytes"],
                "media_type":input["media_type"]
            })
        })
        .collect();
    json!({
        "target_system":"lab",
        "run_request":{
            "schema_version":"1.0",
            "request_id":parc_ferme_platform::domain::ids::mint("req"),
            "run_id":{"value":null,"reason":"Minted by platform"},
            "external_refs":{},
            "kind":"lab_qss",
            "engine":{"name":"lab_graph","version":"1"},
            "fidelity":"reduced_optimisation",
            "mode":"NOT_APPLICABLE",
            "cut":{"mode":"NOT_APPLICABLE","event_id":null,"session_id":null,"lap_number":null},
            "scenario":{
                "track_id":graph["registration"]["track_id"],"laps":null,"cars":null,"track_length_m":null,"native_argv":[],
                "native_request":{
                    "program":"world_qss_vs_replay","graph_id":"world_ggv_qss_vs_world_replay","graph_version":"1",
                    "parameters":{"top_knot_policy":"cap_at_last_valid","integrator":"implicit_trapezoid"}
                }
            },
            "configuration":graph["configuration"],
            "inputs":inputs,
            "execution":{"seed":0,"replicate_count":1,"max_runtime_s":120.0,"resource_profile":"local-small","output_profile":"summary"},
            "solver":{"name":"qss","version":"1","options":{"integrator":"implicit_trapezoid"}},
            "world_commit":{"value":null,"reason":"Pinned source commit is carried by the World GGV input."},
            "parent_run_id":{"value":null,"reason":"No parent run"},
            "created_at_utc":null,"notes":"Registered World GGV and replay compared with QSS."
        }
    })
}

async fn wait_for_terminal(store: &parc_ferme_platform::persistence::repositories::Store, run_id: &str) -> Value {
    for _ in 0..400 {
        let value = store.get_run(run_id).await.unwrap().unwrap();
        match value["status"]["execution"].as_str() {
            Some("SUCCEEDED") | Some("FAILED") => return value,
            _ => tokio::time::sleep(std::time::Duration::from_millis(50)).await,
        }
    }
    panic!("run {run_id} did not finish");
}

#[tokio::test]
async fn registered_world_qss_comparison_runs_through_platform_and_is_reproducible() {
    let repo = Path::new(env!("CARGO_MANIFEST_DIR")).parent().unwrap().to_path_buf();
    let set_id = format!("_rust_test_{}", std::process::id());
    let relpath = stage_registration(&repo, &set_id);
    let set_dir = repo.join("outputs/world_inputs").join(&set_id);
    let store = common::open_store(&common::temp_database()).await;
    let app = build_router_with_submissions(
        store.clone(),
        adapters::registry(&AdapterConfig::unreachable()).unwrap(),
        SubmissionConfig {
            repo_dir: repo.clone(),
            outputs_dir: common::temp_dir("qss-e2e").join("outputs"),
            python: repo.join(".venv/bin/python").display().to_string(),
        },
    );

    std::env::set_var(QSS_WORLD_ENV, &relpath);
    let (_, _, catalog) = common::get_json(app.clone(), "/api/v1/lab/graphs", None).await;
    assert_eq!(catalog["graphs"][1]["available"], true, "{catalog}");

    // A registration outside outputs/world_inputs makes the graph unavailable, so a well-formed
    // request for it is refused at submission and never executed.
    std::env::set_var(QSS_WORLD_ENV, "outputs/elsewhere/set/qss_inputs.json");
    let (_, _, unavailable) = common::get_json(app.clone(), "/api/v1/lab/graphs", None).await;
    assert_eq!(unavailable["graphs"][1]["available"], false);
    let (status, body) = post_run(app.clone(), "qss-outside", qss_request(&catalog)).await;
    assert_eq!(status, StatusCode::BAD_REQUEST, "{body}");
    std::env::set_var(QSS_WORLD_ENV, &relpath);

    // The request must name the registered track; another track is refused.
    let mut wrong = qss_request(&catalog);
    wrong["run_request"]["scenario"]["track_id"] = json!("not_the_registered_track");
    let (status, body) = post_run(app.clone(), "qss-wrong-track", wrong).await;
    assert_eq!(status, StatusCode::BAD_REQUEST, "{body}");

    let (status, accepted) = post_run(app.clone(), "qss-e2e", qss_request(&catalog)).await;
    assert_eq!(status, StatusCode::ACCEPTED, "{accepted}");
    let run = wait_for_terminal(&store, accepted["run_id"].as_str().unwrap()).await;
    assert_eq!(run["status"]["execution"], "SUCCEEDED", "{run}");
    assert_eq!(run["kind"], "lab_qss");
    assert_eq!(run["status"]["verdict"], "NOT_REVIEWED");
    assert_eq!(run["provenance"]["evidence_class"], json!(["MODELLED", "ASSUMED"]));
    assert_eq!(run["inputs"].as_array().unwrap().len(), 3);
    let run_id = accepted["run_id"].as_str().unwrap();
    let (_, _, artifacts) =
        common::get_json(app.clone(), &format!("/api/v1/runs/{run_id}/artifacts"), None).await;
    let artifact_id = artifacts["artifacts"][0]["artifact_id"].as_str().unwrap();
    let (status, _, result) =
        common::get_json(app.clone(), &format!("/api/v1/artifacts/{artifact_id}"), None).await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(result["content"]["schema"], "parc.lab.qss_world_comparison/1");
    assert_eq!(result["content"]["verdict"], "NOT_REVIEWED");
    assert!(result["content"]["outputs"]["qss"]["lap_time_s"].as_f64().unwrap() > 0.0);

    let (status, reproduced) = post_run(app.clone(), "qss-reproduction", qss_request(&catalog)).await;
    assert_eq!(status, StatusCode::ACCEPTED, "{reproduced}");
    let reproduced_run = wait_for_terminal(&store, reproduced["run_id"].as_str().unwrap()).await;
    assert_eq!(reproduced_run["status"]["execution"], "SUCCEEDED", "{reproduced_run}");
    let (_, _, reproduced_artifacts) = common::get_json(
        app,
        &format!("/api/v1/runs/{}/artifacts", reproduced["run_id"].as_str().unwrap()),
        None,
    )
    .await;
    assert_eq!(
        reproduced_artifacts["artifacts"][0]["sha256"],
        artifacts["artifacts"][0]["sha256"],
        "an independent run must reproduce identical artifact bytes"
    );
    std::env::remove_var(QSS_WORLD_ENV);
    std::fs::remove_dir_all(&set_dir).unwrap();
}

#[tokio::test]
#[ignore = "needs an operator-registered real set; run with PLATFORM_WORLD_QSS_INPUTS_REL_PATH set and --ignored"]
async fn operator_registered_real_qss_set_runs_through_platform() {
    let relpath = std::env::var(QSS_WORLD_ENV).unwrap_or_else(|_| {
        panic!(
            "{} must name the operator-registered qss_inputs.json before this test runs",
            QSS_WORLD_ENV
        )
    });
    let repo = Path::new(env!("CARGO_MANIFEST_DIR")).parent().unwrap().to_path_buf();
    let store = common::open_store(&common::temp_database()).await;
    let app = build_router_with_submissions(
        store.clone(),
        adapters::registry(&AdapterConfig::unreachable()).unwrap(),
        SubmissionConfig {
            repo_dir: repo.clone(),
            outputs_dir: common::temp_dir("qss-real").join("outputs"),
            python: repo.join(".venv/bin/python").display().to_string(),
        },
    );

    // The set is operator-owned: this test reads it in place and never stages or deletes it.
    let (_, _, catalog) = common::get_json(app.clone(), "/api/v1/lab/graphs", None).await;
    assert_eq!(catalog["graphs"][1]["available"], true, "{catalog}");

    let (status, accepted) = post_run(app.clone(), "qss-real-set", qss_request(&catalog)).await;
    assert_eq!(status, StatusCode::ACCEPTED, "{accepted}");
    let run_id = accepted["run_id"].as_str().unwrap();
    let run = wait_for_terminal(&store, run_id).await;
    assert_eq!(run["status"]["execution"], "SUCCEEDED", "{run}");
    assert_eq!(run["kind"], "lab_qss");
    assert_eq!(run["status"]["verdict"], "NOT_REVIEWED");
    assert_eq!(run["provenance"]["evidence_class"], json!(["MODELLED", "ASSUMED"]));
    assert_eq!(run["inputs"].as_array().unwrap().len(), 3);

    let (_, _, artifacts) =
        common::get_json(app.clone(), &format!("/api/v1/runs/{run_id}/artifacts"), None).await;
    let artifact_id = artifacts["artifacts"][0]["artifact_id"].as_str().unwrap();
    let artifact_sha = artifacts["artifacts"][0]["sha256"].clone();
    let (status, _, result) =
        common::get_json(app.clone(), &format!("/api/v1/artifacts/{artifact_id}"), None).await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(result["content"]["schema"], "parc.lab.qss_world_comparison/1");
    assert_eq!(result["content"]["verdict"], "NOT_REVIEWED");
    assert!(!result["content"]["provenance"].to_string().contains("MEASURED"));

    println!("registered set: {relpath}");
    println!("artifact sha256: {artifact_sha}");
    println!("qss lap_time_s: {}", result["content"]["outputs"]["qss"]["lap_time_s"]);
    let metrics = result["content"].get("metrics").cloned().unwrap_or(Value::Null);
    println!("metrics: {metrics}");

    let (status, reproduced) =
        post_run(app.clone(), "qss-real-reproduction", qss_request(&catalog)).await;
    assert_eq!(status, StatusCode::ACCEPTED, "{reproduced}");
    let reproduced_run = wait_for_terminal(&store, reproduced["run_id"].as_str().unwrap()).await;
    assert_eq!(reproduced_run["status"]["execution"], "SUCCEEDED", "{reproduced_run}");
    let (_, _, reproduced_artifacts) = common::get_json(
        app,
        &format!("/api/v1/runs/{}/artifacts", reproduced["run_id"].as_str().unwrap()),
        None,
    )
    .await;
    assert_eq!(
        reproduced_artifacts["artifacts"][0]["sha256"], artifact_sha,
        "an independent run must reproduce identical artifact bytes"
    );
}
