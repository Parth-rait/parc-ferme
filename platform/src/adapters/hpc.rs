//! HPC / Slurm (allow-listed, read-only). On the HPC (PLATFORM_HPC_MODE=local) it runs exactly one command,
//! `squeue -u <user> -h -o "%i|%T|%j"`, with literal arguments and no shell. Elsewhere it reports UNKNOWN.
//! It submits, cancels and modifies nothing.
use std::process::Stdio;
use std::time::Duration;

use serde_json::json;
use tokio::process::Command;

use super::{BoxFuture, CapabilityReport, HealthReport, HealthState, HpcMode, SystemAdapter, SystemId};

pub const HPC_CAPABILITIES: &[&str] = &["job_status_read"];
pub const SQUEUE_FORMAT: &str = "%i|%T|%j";
pub const SQUEUE_TIMEOUT: Duration = Duration::from_secs(5);
const MAX_REASON_CHARS: usize = 160;

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct JobRow {
    pub job_id: String,
    pub state: String,
    pub name: String,
}

/// Parses output of `squeue -h -o "%i|%T|%j"`. The job name is last, so a `|` inside it is kept.
pub fn parse_squeue(text: &str) -> Result<Vec<JobRow>, String> {
    let mut rows = Vec::new();
    for (index, line) in text.lines().enumerate() {
        if line.trim().is_empty() {
            continue;
        }
        let mut parts = line.splitn(3, '|');
        let job_id = parts.next().unwrap_or("").trim();
        let state = parts.next().unwrap_or("").trim();
        let name = match parts.next() {
            Some(name) => name,
            None => return Err(format!("line {} has fewer than three fields", index + 1)),
        };
        let id_ok = job_id.chars().next().map(|c| c.is_ascii_digit()).unwrap_or(false)
            && job_id.chars().all(|c| c.is_ascii_alphanumeric() || "_[]-,.".contains(c));
        if !id_ok {
            return Err(format!("line {} has an unexpected job id", index + 1));
        }
        if state.is_empty() || !state.chars().all(|c| c.is_ascii_uppercase() || c == '_') {
            return Err(format!("line {} has an unexpected state", index + 1));
        }
        rows.push(JobRow {
            job_id: job_id.to_owned(),
            state: state.to_owned(),
            name: name.to_owned(),
        });
    }
    Ok(rows)
}

fn valid_user(user: &str) -> bool {
    !user.is_empty() && user.chars().all(|c| c.is_ascii_alphanumeric() || "._-".contains(c))
}

pub struct HpcAdapter {
    mode: HpcMode,
    user: Option<String>,
}

impl HpcAdapter {
    pub fn new(mode: HpcMode, user: Option<String>) -> Self {
        Self { mode, user }
    }

    async fn check(&self) -> HealthReport {
        let system = SystemId::Hpc;
        if self.mode != HpcMode::Local {
            return HealthReport::new(system, HealthState::Unknown, "not on HPC");
        }
        let user = match &self.user {
            Some(user) => user.clone(),
            None => return HealthReport::new(system, HealthState::Unknown, "PLATFORM_HPC_USER is not set"),
        };
        if !valid_user(&user) {
            return HealthReport::new(
                system,
                HealthState::Unknown,
                "PLATFORM_HPC_USER has characters outside [A-Za-z0-9._-]",
            );
        }

        let mut command = Command::new("squeue");
        command
            .args(["-u", user.as_str(), "-h", "-o", SQUEUE_FORMAT])
            .stdin(Stdio::null())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped())
            .kill_on_drop(true);
        let output = match tokio::time::timeout(SQUEUE_TIMEOUT, command.output()).await {
            Err(_) => {
                return HealthReport::new(
                    system,
                    HealthState::Degraded,
                    format!("squeue did not answer within {} s", SQUEUE_TIMEOUT.as_secs()),
                )
            }
            Ok(Err(err)) if err.kind() == std::io::ErrorKind::NotFound => {
                return HealthReport::new(system, HealthState::Offline, "squeue not found on PATH")
            }
            Ok(Err(err)) => {
                return HealthReport::new(system, HealthState::Degraded, format!("could not run squeue: {}", err.kind()))
            }
            Ok(Ok(output)) => output,
        };
        if !output.status.success() {
            let stderr = String::from_utf8_lossy(&output.stderr);
            let first: String = stderr.lines().next().unwrap_or("").chars().take(MAX_REASON_CHARS).collect();
            return HealthReport::new(
                system,
                HealthState::Degraded,
                format!("squeue exited with {}: {first}", output.status),
            );
        }
        let text = String::from_utf8_lossy(&output.stdout);
        let rows = match parse_squeue(&text) {
            Ok(rows) => rows,
            Err(err) => {
                return HealthReport::new(system, HealthState::Degraded, format!("squeue output not understood: {err}"))
            }
        };
        let running = rows.iter().filter(|row| row.state == "RUNNING").count();
        let pending = rows.iter().filter(|row| row.state == "PENDING").count();
        HealthReport::new(
            system,
            HealthState::Connected,
            format!(
                "squeue answered for {user}: {} jobs ({running} running, {pending} pending)",
                rows.len()
            ),
        )
        .with_details(json!({
            "jobs": rows.len(),
            "running": running,
            "pending": pending,
            "other": rows.len() - running - pending,
        }))
    }
}

impl SystemAdapter for HpcAdapter {
    fn system(&self) -> SystemId {
        SystemId::Hpc
    }

    fn health(&self) -> BoxFuture<'_, HealthReport> {
        Box::pin(self.check())
    }

    fn capabilities(&self) -> CapabilityReport {
        CapabilityReport {
            system: SystemId::Hpc,
            capabilities: HPC_CAPABILITIES.iter().map(|c| (*c).to_owned()).collect(),
        }
    }
}
