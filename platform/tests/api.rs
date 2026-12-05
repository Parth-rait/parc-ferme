mod common;

use axum::http::StatusCode;
use serde_json::json;

const W5_RUN: &str = "run_01M92FPNH0GGZZV6JFWK115DQK";

#[tokio::test]
async fn get_w5_run_returns_fixture_with_statuses_separate() {
    let (store, _) = common::seeded_store().await;
    let (status, _, body) = common::get_json(
        common::router(store),
        &format!("/api/v1/runs/{W5_RUN}"),
        None,
    )
    .await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(
        body["status"],
        json!({"execution": "SUCCEEDED", "assessment": "INFEASIBLE", "verdict": "NOT_REVIEWED"})
    );
    assert_eq!(
        body["provenance"]["evidence_class"],
        json!(["MODELLED", "ASSUMED"])
    );
    assert_eq!(
        body,
        common::read_fixture("run_manifest_lab_w5_monza_infeasible.json")
    );
}

#[tokio::test]
async fn systems_never_connected_when_every_target_is_unreachable() {
    let store = common::open_store(&common::temp_database()).await;
    let (status, _, body) = common::get_json(common::router(store), "/api/v1/systems", None).await;
    assert_eq!(status, StatusCode::OK);
    let systems = body["systems"].as_array().expect("systems array");
    let ids: Vec<&str> = systems.iter().map(|s| s["id"].as_str().unwrap()).collect();
    assert_eq!(ids, ["lab", "world", "pitwall", "hpc"]);
    for system in systems {
        assert_ne!(
            system["state"], "CONNECTED",
            "no system may be CONNECTED without a real check"
        );
        assert!(system["capabilities"].as_array().unwrap().is_empty());
        assert!(!system["reason"].as_str().unwrap().is_empty());
        assert!(!system["last_checked"].as_str().unwrap().is_empty());
        assert!(system["provenance"]["evidence_class"].is_array());
    }
    assert_eq!(systems[3]["state"], "UNKNOWN");
    assert_eq!(systems[3]["reason"], "not on HPC");
    assert_eq!(systems[2]["state"], "OFFLINE");
    assert!(!body.to_string().contains("CONNECTED"));
}

#[tokio::test]
async fn unknown_run_returns_404_error_json_with_request_id() {
    let store = common::open_store(&common::temp_database()).await;
    let (status, headers, body) = common::get_json(
        common::router(store),
        "/api/v1/runs/run_01M92FPNH0GGZZV6JFWK115DQJ",
        Some("echo-404"),
    )
    .await;
    assert_eq!(status, StatusCode::NOT_FOUND);
    assert_eq!(body["code"], "RUN_NOT_FOUND");
    assert!(body["message"].as_str().is_some_and(|m| !m.is_empty()));
    assert_eq!(body["request_id"], "echo-404");
    assert_eq!(headers.get("x-request-id").unwrap(), "echo-404");
}

#[tokio::test]
async fn malformed_run_id_is_400_not_a_lookup() {
    let store = common::open_store(&common::temp_database()).await;
    let (status, _, body) =
        common::get_json(common::router(store), "/api/v1/runs/not-an-id", None).await;
    assert_eq!(status, StatusCode::BAD_REQUEST);
    assert_eq!(body["code"], "INVALID_RUN_ID");
}

#[tokio::test]
async fn request_id_is_echoed_or_minted_as_a_bare_ulid() {
    let store = common::open_store(&common::temp_database()).await;
    let (status, headers, _) = common::get_json(
        common::router(store.clone()),
        "/api/v1/health",
        Some("trace-7"),
    )
    .await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(headers.get("x-request-id").unwrap(), "trace-7");

    let (_, headers, body) = common::get_json(common::router(store), "/api/v1/nope", None).await;
    let minted = headers
        .get("x-request-id")
        .unwrap()
        .to_str()
        .unwrap()
        .to_owned();
    assert_eq!(minted.len(), 26);
    assert!(!minted.starts_with("req_"));
    assert_eq!(body["code"], "ROUTE_NOT_FOUND");
    assert_eq!(body["request_id"], minted.as_str());
}

#[tokio::test]
async fn runs_list_carries_three_statuses_and_provenance() {
    let (store, _) = common::seeded_store().await;
    let (status, _, body) = common::get_json(common::router(store), "/api/v1/runs", None).await;
    assert_eq!(status, StatusCode::OK);
    let runs = body["runs"].as_array().expect("runs array");
    assert_eq!(runs.len(), 3);
    for run in runs {
        assert_eq!(run["status"].as_object().unwrap().len(), 3);
        assert!(run["provenance"]["evidence_class"].is_array());
    }
}

#[tokio::test]
async fn runs_list_rejects_bad_limit_with_json_error() {
    let store = common::open_store(&common::temp_database()).await;
    let (status, _, body) =
        common::get_json(common::router(store.clone()), "/api/v1/runs?limit=0", None).await;
    assert_eq!(status, StatusCode::BAD_REQUEST);
    assert_eq!(body["code"], "INVALID_LIMIT");
    let (status, _, body) =
        common::get_json(common::router(store), "/api/v1/runs?limit=abc", None).await;
    assert_eq!(status, StatusCode::BAD_REQUEST);
    assert_eq!(body["code"], "INVALID_QUERY");
}

#[tokio::test]
async fn portal_overview_reports_counts_and_non_connected_systems() {
    let (store, _) = common::seeded_store().await;
    let (status, _, body) =
        common::get_json(common::router(store), "/api/v1/portal/overview", None).await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(body["counts"]["runs"]["value"], 3);
    assert_eq!(body["counts"]["sessions"]["value"], 1);
    assert_eq!(body["counts"]["active_jobs"]["value"], 0);
    assert_eq!(body["recent_runs"].as_array().unwrap().len(), 3);
    assert_eq!(body["warnings"].as_array().unwrap().len(), 4);
    assert!(body["systems"]
        .as_array()
        .unwrap()
        .iter()
        .all(|s| s["state"] != "CONNECTED"));
    assert_eq!(body["systems"][3]["state"], "UNKNOWN");
}

#[tokio::test]
async fn job_lookup_is_404_because_no_job_is_seeded() {
    let store = common::open_store(&common::temp_database()).await;
    let (status, _, body) = common::get_json(
        common::router(store),
        "/api/v1/jobs/job_01M92FPNH0GGZZV6JFWK115DQJ",
        None,
    )
    .await;
    assert_eq!(status, StatusCode::NOT_FOUND);
    assert_eq!(body["code"], "JOB_NOT_FOUND");
}

#[tokio::test]
async fn health_reports_database_probe() {
    let store = common::open_store(&common::temp_database()).await;
    let (status, _, body) = common::get_json(common::router(store), "/api/v1/health", None).await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(body["status"], "ok");
    assert_eq!(body["database"]["value"], "ok");
    assert!(body["database"]["provenance"]["evidence_class"].is_array());
}

#[tokio::test]
async fn method_not_allowed_is_a_json_error_body() {
    use axum::body::Body;
    use axum::http::Request;
    use http_body_util::BodyExt;
    use tower::ServiceExt;
    let store = common::open_store(&common::temp_database()).await;
    let response = common::router(store)
        .oneshot(
            Request::builder()
                .method("POST")
                .uri("/api/v1/systems")
                .body(Body::empty())
                .unwrap(),
        )
        .await
        .unwrap();
    assert_eq!(response.status(), StatusCode::METHOD_NOT_ALLOWED);
    let bytes = response.into_body().collect().await.unwrap().to_bytes();
    let body: serde_json::Value = serde_json::from_slice(&bytes).expect("JSON error body");
    assert_eq!(body["code"], "METHOD_NOT_ALLOWED");
}

#[tokio::test]
async fn run_submission_rejects_non_lab_targets_before_dispatch() {
    use axum::body::Body;
    use axum::http::Request;
    use http_body_util::BodyExt;
    use tower::ServiceExt;

    let store = common::open_store(&common::temp_database()).await;
    let response = common::router(store)
        .oneshot(
            Request::builder()
                .method("POST")
                .uri("/api/v1/runs")
                .header("content-type", "application/json")
                .body(Body::from(r#"{"target_system":"world"}"#))
                .unwrap(),
        )
        .await
        .unwrap();
    assert_eq!(response.status(), StatusCode::BAD_REQUEST);
    let body = response.into_body().collect().await.unwrap().to_bytes();
    let body: serde_json::Value = serde_json::from_slice(&body).unwrap();
    assert_eq!(body["code"], "INVALID_RUN_REQUEST");
}
