//! One page summary for the Team Portal: systems, counts, recent runs, warnings.
use serde::Serialize;

use crate::adapters::{self, HealthState, SystemAdapter, SystemStatus};
use crate::domain::provenance::{count_provenance, Attributed};
use crate::domain::runs::RunSummary;
use crate::domain::time::now_utc_rfc3339;
use crate::persistence::repositories::{Store, StoreError};

pub const RECENT_RUN_LIMIT: i64 = 10;

#[derive(Debug, Clone, Serialize)]
pub struct Counts {
    pub runs: Attributed<i64>,
    pub sessions: Attributed<i64>,
    pub active_jobs: Attributed<i64>,
}

#[derive(Debug, Clone, Serialize)]
pub struct PortalOverview {
    pub generated_at_utc: String,
    pub systems: Vec<SystemStatus>,
    pub counts: Counts,
    pub recent_runs: Vec<RunSummary>,
    pub active_jobs: Vec<serde_json::Value>,
    pub warnings: Vec<String>,
}

pub async fn build(
    store: &Store,
    adapters: &[Box<dyn SystemAdapter>],
) -> Result<PortalOverview, StoreError> {
    let systems = adapters::statuses(adapters).await;
    let warnings: Vec<String> = systems
        .iter()
        .filter(|system| system.state != HealthState::Connected)
        .map(|system| {
            format!(
                "{}: {:?}: {}",
                system.id.as_str(),
                system.state,
                system.reason
            )
        })
        .collect();
    let runs = store.count_runs().await?;
    let sessions = store.count_sessions().await?;
    let active_jobs = store.count_active_jobs().await?;
    let recent_runs: Vec<RunSummary> = store
        .list_runs(RECENT_RUN_LIMIT)
        .await?
        .iter()
        .map(RunSummary::from_manifest)
        .collect();
    Ok(PortalOverview {
        generated_at_utc: now_utc_rfc3339(),
        systems,
        counts: Counts {
            runs: Attributed {
                value: runs,
                provenance: count_provenance(),
            },
            sessions: Attributed {
                value: sessions,
                provenance: count_provenance(),
            },
            active_jobs: Attributed {
                value: active_jobs,
                provenance: count_provenance(),
            },
        },
        recent_runs,
        active_jobs: Vec::new(),
        warnings,
    })
}
