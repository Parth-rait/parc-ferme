mod common;

use parc_ferme_platform::application::seed::{self, SeedError};
use parc_ferme_platform::persistence::sqlite;

const TABLES: [&str; 9] = [
    "run_requests",
    "sessions",
    "runs",
    "compute_jobs",
    "variable_values",
    "idempotency_keys",
    "fixture_seed_ledger",
    "run_artifacts",
    "artifact_manifests",
];

#[tokio::test]
async fn migrations_apply_and_can_run_again() {
    let path = common::temp_database();
    let store = common::open_store(&path).await;
    let tables: Vec<String> =
        sqlx::query_scalar("SELECT name FROM sqlite_master WHERE type = 'table'")
            .fetch_all(store.pool())
            .await
            .unwrap();
    for table in TABLES {
        assert!(tables.iter().any(|t| t == table), "missing table {table}");
    }
    let indexes: Vec<String> =
        sqlx::query_scalar("SELECT name FROM sqlite_master WHERE type = 'index'")
            .fetch_all(store.pool())
            .await
            .unwrap();
    assert!(indexes
        .iter()
        .any(|name| name == "idempotency_request_unique"));
    assert!(indexes.iter().any(|name| name == "runs_request_id_unique"));
    // Opening the same file again must be a no-op.
    let _again = common::open_store(&path).await;
}

#[tokio::test]
async fn seed_loads_all_five_fixtures() {
    let (store, report) = common::seeded_store().await;
    assert_eq!(report.files, 5);
    assert_eq!(report.inserted.len(), 5);
    assert_eq!(store.count_runs().await.unwrap(), 3);
    assert_eq!(store.count_sessions().await.unwrap(), 1);
    let requests: i64 = sqlx::query_scalar("SELECT COUNT(*) FROM run_requests")
        .fetch_one(store.pool())
        .await
        .unwrap();
    assert_eq!(requests, 1);
    let ledger: i64 = sqlx::query_scalar("SELECT COUNT(*) FROM fixture_seed_ledger")
        .fetch_one(store.pool())
        .await
        .unwrap();
    assert_eq!(ledger, 5);
}

#[tokio::test]
async fn reseeding_is_idempotent() {
    let (store, _) = common::seeded_store().await;
    let again = seed::seed_fixtures(&store, &common::fixtures_dir())
        .await
        .unwrap();
    assert!(again.inserted.is_empty());
    assert_eq!(again.already_present.len(), 5);
    assert_eq!(store.count_runs().await.unwrap(), 3);
}

#[tokio::test]
async fn changed_fixture_is_refused() {
    let (store, _) = common::seeded_store().await;
    let dir = std::env::temp_dir().join(format!("parc-platform-changed-{}", ulid::Ulid::new()));
    std::fs::create_dir_all(&dir).unwrap();
    let source =
        std::fs::read_to_string(common::fixtures_dir().join("session_track_a_2024_monza.json"))
            .unwrap();
    std::fs::write(
        dir.join("session_track_a_2024_monza.json"),
        source.replace("Italian Grand Prix", "Italian GP"),
    )
    .unwrap();
    let err = seed::seed_fixtures(&store, &dir).await.unwrap_err();
    assert!(matches!(err, SeedError::Changed { .. }), "got {err}");
}

#[tokio::test]
async fn database_opens_in_a_fresh_directory() {
    let dir = std::env::temp_dir().join(format!("parc-platform-dir-{}", ulid::Ulid::new()));
    let path = dir.join("nested").join("platform.sqlite");
    sqlite::open(&path)
        .await
        .expect("creates directory and migrates");
    assert!(path.exists());
}
