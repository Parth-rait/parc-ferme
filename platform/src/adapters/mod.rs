//! System adapters: read-only health checks and capability advertisements for the four systems.
//!
//! Only an adapter's own check can report CONNECTED. Every check is bounded by a timeout and reads files or
//! issues HTTP GET requests (or a fixed `squeue` query on the HPC). Nothing is submitted, executed or written.
use std::future::Future;
use std::pin::Pin;
use std::time::Duration;

use serde::Serialize;
use serde_json::Value;

use crate::domain::provenance::{probe_provenance, Provenance};
use crate::domain::time::now_utc_rfc3339;

pub mod config;
pub mod hpc;
pub mod lab;
pub mod pitwall;
pub mod world;

pub use config::{AdapterConfig, HpcMode};

/// Timeout for one HTTP request made by an adapter.
pub const HTTP_TIMEOUT: Duration = Duration::from_secs(2);
/// Timeout for one filesystem discovery pass.
pub const FS_TIMEOUT: Duration = Duration::from_secs(3);
/// Outer bound on one system's whole health check. A check that exceeds it reports UNKNOWN.
pub const PROBE_TIMEOUT: Duration = Duration::from_secs(8);

pub type BoxFuture<'a, T> = Pin<Box<dyn Future<Output = T> + Send + 'a>>;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SystemId {
    Lab,
    World,
    Pitwall,
    Hpc,
}

impl SystemId {
    pub const ALL: [SystemId; 4] = [SystemId::Lab, SystemId::World, SystemId::Pitwall, SystemId::Hpc];

    pub fn as_str(self) -> &'static str {
        match self {
            SystemId::Lab => "lab",
            SystemId::World => "world",
            SystemId::Pitwall => "pitwall",
            SystemId::Hpc => "hpc",
        }
    }

    pub fn display_name(self) -> &'static str {
        match self {
            SystemId::Lab => "Lab",
            SystemId::World => "World",
            SystemId::Pitwall => "Pit Wall",
            SystemId::Hpc => "HPC / Slurm",
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "SCREAMING_SNAKE_CASE")]
pub enum HealthState {
    Unknown,
    Connected,
    Degraded,
    Offline,
}

#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct HealthReport {
    pub system: SystemId,
    pub state: HealthState,
    pub reason: String,
    pub details: Value,
}

impl HealthReport {
    pub fn new(system: SystemId, state: HealthState, reason: impl Into<String>) -> Self {
        Self { system, state, reason: reason.into(), details: Value::Null }
    }

    pub fn with_details(mut self, details: Value) -> Self {
        self.details = details;
        self
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct CapabilityReport {
    pub system: SystemId,
    pub capabilities: Vec<String>,
}

pub trait SystemAdapter: Send + Sync {
    fn system(&self) -> SystemId;
    /// Runs the read-only check. Reports CONNECTED only when that check actually succeeded.
    fn health(&self) -> BoxFuture<'_, HealthReport>;
    /// Capabilities this adapter provides. They are shown only while the system is CONNECTED.
    fn capabilities(&self) -> CapabilityReport;
}

#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct SystemStatus {
    pub id: SystemId,
    pub display_name: &'static str,
    pub state: HealthState,
    pub reason: String,
    pub capabilities: Vec<String>,
    pub details: Value,
    pub last_checked: String,
    pub provenance: Provenance,
}

pub async fn status_of(adapter: &dyn SystemAdapter) -> SystemStatus {
    let system = adapter.system();
    let health = match tokio::time::timeout(PROBE_TIMEOUT, adapter.health()).await {
        Ok(report) => report,
        Err(_) => HealthReport::new(
            system,
            HealthState::Unknown,
            format!("health check did not finish within {} s", PROBE_TIMEOUT.as_secs()),
        ),
    };
    let last_checked = now_utc_rfc3339();
    let capabilities = if health.state == HealthState::Connected {
        adapter.capabilities().capabilities
    } else {
        Vec::new()
    };
    SystemStatus {
        id: system,
        display_name: system.display_name(),
        state: health.state,
        reason: health.reason,
        capabilities,
        details: health.details,
        last_checked,
        provenance: probe_provenance(),
    }
}

/// Checks every system concurrently, so the worst case is one system's timeout, not the sum of them.
pub async fn statuses(adapters: &[Box<dyn SystemAdapter>]) -> Vec<SystemStatus> {
    let mut pending: Vec<Option<BoxFuture<'_, SystemStatus>>> = adapters
        .iter()
        .map(|adapter| Some(Box::pin(status_of(adapter.as_ref())) as BoxFuture<'_, SystemStatus>))
        .collect();
    let mut done: Vec<Option<SystemStatus>> = (0..adapters.len()).map(|_| None).collect();
    std::future::poll_fn(|cx| {
        let mut any_pending = false;
        for (index, slot) in pending.iter_mut().enumerate() {
            if let Some(future) = slot {
                match future.as_mut().poll(cx) {
                    std::task::Poll::Ready(status) => {
                        done[index] = Some(status);
                        *slot = None;
                    }
                    std::task::Poll::Pending => any_pending = true,
                }
            }
        }
        if any_pending {
            std::task::Poll::Pending
        } else {
            std::task::Poll::Ready(())
        }
    })
    .await;
    done.into_iter().map(|status| status.expect("every check finished")).collect()
}

/// Builds the four adapters from configuration. Fails only on a configuration that cannot be used at all.
pub fn registry(config: &AdapterConfig) -> Result<Vec<Box<dyn SystemAdapter>>, String> {
    Ok(vec![
        Box::new(lab::LabAdapter::new(
            config.outputs_dir.clone(),
            config.lab_runs_api_url.clone(),
        )?) as Box<dyn SystemAdapter>,
        Box::new(world::WorldAdapter::new(
            config.world_dir.clone(),
            config.outputs_dir.clone(),
            config.node_bin.clone(),
            config.world_recent_days,
        )) as Box<dyn SystemAdapter>,
        Box::new(pitwall::PitwallAdapter::new(&config.pitwall_url, HTTP_TIMEOUT)?) as Box<dyn SystemAdapter>,
        Box::new(hpc::HpcAdapter::new(config.hpc_mode, config.hpc_user.clone())) as Box<dyn SystemAdapter>,
    ])
}

/// Shared HTTP client for read-only GETs to local services. Proxy settings are ignored on purpose:
/// a site proxy must never answer for the Pit Wall or the runs API.
pub(crate) fn http_client(timeout: Duration) -> Result<reqwest::Client, String> {
    reqwest::Client::builder()
        .timeout(timeout)
        .connect_timeout(timeout)
        .no_proxy()
        .build()
        .map_err(|err| format!("could not build HTTP client: {err}"))
}

/// Short, honest description of a failed HTTP request. Never includes response content.
pub(crate) fn describe_transport(err: &reqwest::Error, timeout: Duration) -> String {
    if err.is_timeout() {
        format!("timed out after {} ms", timeout.as_millis())
    } else if err.is_connect() {
        "connection refused or unreachable".to_owned()
    } else {
        "request failed".to_owned()
    }
}
