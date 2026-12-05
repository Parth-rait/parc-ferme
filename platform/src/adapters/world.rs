//! World (file-based capability check). Checks that `world/scripts/parc/race-export.ts` exists, that a node
//! binary is on PATH, and counts recent World race manifests under the outputs dir. Never runs a race.
use std::path::{Path, PathBuf};
use std::time::{Duration, SystemTime};

use serde_json::{json, Value};

use super::{BoxFuture, CapabilityReport, HealthReport, HealthState, SystemAdapter, SystemId, FS_TIMEOUT};

pub const WORLD_CAPABILITIES: &[&str] = &["race_export_available"];
pub const RACE_EXPORT_SCRIPT: &str = "scripts/parc/race-export.ts";
const MAX_ENTRIES: usize = 50_000;
/// Known World manifests sit at depth 5 (w6/corpus/runs/<id>/export/manifest.json). A shallow walk keeps the
/// check inside its time budget on the cluster's large outputs tree.
const MAX_DEPTH: usize = 6;
const MAX_MANIFEST_READS: usize = 500;
const SAMPLE_PATHS: usize = 5;

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct RecentManifests {
    pub count: usize,
    pub sample: Vec<PathBuf>,
    pub capped: bool,
}

/// Finds `name` on PATH (or checks it directly when it contains a slash). Nothing is executed.
pub fn resolve_on_path(name: &str) -> Option<PathBuf> {
    if name.contains('/') {
        let path = PathBuf::from(name);
        return path.is_file().then_some(path);
    }
    let path_var = std::env::var_os("PATH")?;
    std::env::split_paths(&path_var)
        .map(|dir| dir.join(name))
        .find(|candidate| candidate.is_file())
}

/// A World race manifest is `manifest.json` written by the exporter (`provenance.origin == "world"` and a
/// `world_commit`), with its `race.json` beside it, and modified no earlier than `cutoff`.
pub fn recent_world_manifests(outputs_dir: &Path, cutoff: SystemTime) -> RecentManifests {
    let mut result = RecentManifests { count: 0, sample: Vec::new(), capped: false };
    let mut budget = MAX_ENTRIES;
    let mut reads = 0usize;
    let mut stack: Vec<(PathBuf, usize)> = vec![(outputs_dir.to_path_buf(), 0)];
    while let Some((dir, depth)) = stack.pop() {
        let entries = match std::fs::read_dir(&dir) {
            Ok(entries) => entries,
            Err(_) => continue,
        };
        for entry in entries.flatten() {
            if budget == 0 {
                result.capped = true;
                return result;
            }
            budget -= 1;
            let path = entry.path();
            let is_dir = entry.file_type().map(|t| t.is_dir()).unwrap_or(false);
            if is_dir {
                if depth + 1 < MAX_DEPTH {
                    stack.push((path, depth + 1));
                }
                continue;
            }
            if path.file_name().and_then(|n| n.to_str()) != Some("manifest.json") {
                continue;
            }
            let modified = match entry.metadata().and_then(|m| m.modified()) {
                Ok(modified) => modified,
                Err(_) => continue,
            };
            if modified < cutoff || reads >= MAX_MANIFEST_READS {
                continue;
            }
            reads += 1;
            let is_world = std::fs::read_to_string(&path)
                .ok()
                .and_then(|text| serde_json::from_str::<Value>(&text).ok())
                .map(|manifest| {
                    manifest.get("world_commit").and_then(Value::as_str).is_some()
                        && manifest
                            .get("provenance")
                            .and_then(|p| p.get("origin"))
                            .and_then(Value::as_str)
                            == Some("world")
                })
                .unwrap_or(false);
            if is_world && path.parent().map(|p| p.join("race.json").is_file()).unwrap_or(false) {
                result.count += 1;
                if result.sample.len() < SAMPLE_PATHS {
                    result.sample.push(path.clone());
                }
            }
        }
    }
    result
}

pub struct WorldAdapter {
    world_dir: PathBuf,
    outputs_dir: PathBuf,
    node_bin: String,
    recent_days: u64,
}

impl WorldAdapter {
    pub fn new(world_dir: PathBuf, outputs_dir: PathBuf, node_bin: String, recent_days: u64) -> Self {
        Self { world_dir, outputs_dir, node_bin, recent_days }
    }

    async fn check(&self) -> HealthReport {
        let system = SystemId::World;
        let script = self.world_dir.join(RACE_EXPORT_SCRIPT);
        if !script.is_file() {
            return HealthReport::new(
                system,
                HealthState::Offline,
                format!("{} not found", script.display()),
            );
        }
        if resolve_on_path(&self.node_bin).is_none() {
            return HealthReport::new(
                system,
                HealthState::Offline,
                format!("node binary {:?} not found on PATH", self.node_bin),
            );
        }
        let cutoff = SystemTime::now()
            .checked_sub(Duration::from_secs(self.recent_days.saturating_mul(86_400)))
            .unwrap_or(SystemTime::UNIX_EPOCH);
        let outputs = self.outputs_dir.clone();
        let joined = tokio::time::timeout(
            FS_TIMEOUT,
            tokio::task::spawn_blocking(move || recent_world_manifests(&outputs, cutoff)),
        )
        .await;
        let found = match joined {
            Ok(Ok(found)) => found,
            Ok(Err(_)) => return HealthReport::new(system, HealthState::Degraded, "manifest discovery failed"),
            Err(_) => {
                return HealthReport::new(
                    system,
                    HealthState::Degraded,
                    format!("manifest discovery did not finish within {} s", FS_TIMEOUT.as_secs()),
                )
            }
        };
        let sample: Vec<String> = found.sample.iter().map(|p| p.display().to_string()).collect();
        let details = json!({
            "race_export": script.display().to_string(),
            "node_bin": self.node_bin,
            "outputs_dir": self.outputs_dir.display().to_string(),
            "recent_days": self.recent_days,
            "recent_manifests": found.count,
            "capped": found.capped,
            "sample_manifests": sample,
        });
        let qualifier = if found.capped { "at least " } else { "" };
        if found.count == 0 {
            return HealthReport::new(
                system,
                HealthState::Degraded,
                format!(
                    "race-export.ts and node found; no World race manifests from the last {} days under {}",
                    self.recent_days,
                    self.outputs_dir.display()
                ),
            )
            .with_details(details);
        }
        HealthReport::new(
            system,
            HealthState::Connected,
            format!(
                "race-export.ts and node found; {qualifier}{} World race manifests from the last {} days (no race run)",
                found.count, self.recent_days
            ),
        )
        .with_details(details)
    }
}

impl SystemAdapter for WorldAdapter {
    fn system(&self) -> SystemId {
        SystemId::World
    }

    fn health(&self) -> BoxFuture<'_, HealthReport> {
        Box::pin(self.check())
    }

    fn capabilities(&self) -> CapabilityReport {
        CapabilityReport {
            system: SystemId::World,
            capabilities: WORLD_CAPABILITIES.iter().map(|c| (*c).to_owned()).collect(),
        }
    }
}
