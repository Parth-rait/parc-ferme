//! Lab (file-based): counts the run outputs that already exist, using the same three discovery rules as the
//! W8 runs API (`src/parc/runs_api/app.py` `discover`): `w6/pilot/*/w6_run.json`, `learn/*/summary.json` and
//! `w5/**/*.json`. Optionally reads the W8 runs API `/health` and `/runs?limit=1`. Reads files only.
use std::path::{Path, PathBuf};

use serde_json::{json, Value};

use super::{describe_transport, http_client, BoxFuture, CapabilityReport, HealthReport, HealthState, SystemAdapter, SystemId, FS_TIMEOUT, HTTP_TIMEOUT};

pub const LAB_CAPABILITIES: &[&str] = &["run_output_discovery"];
/// Upper bound on directory entries visited by one discovery pass. Past it, counts are reported as "at least".
pub const MAX_ENTRIES: usize = 50_000;
const MAX_DEPTH: usize = 12;

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct KindCount {
    pub kind: &'static str,
    pub source: PathBuf,
    pub present: bool,
    pub count: usize,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Discovery {
    pub outputs_dir: PathBuf,
    pub outputs_present: bool,
    pub kinds: Vec<KindCount>,
    pub capped: bool,
}

impl Discovery {
    pub fn total(&self) -> usize {
        self.kinds.iter().map(|kind| kind.count).sum()
    }
}

fn count_named_children(root: &Path, file_name: &str) -> (bool, usize) {
    let entries = match std::fs::read_dir(root) {
        Ok(entries) => entries,
        Err(_) => return (false, 0),
    };
    let count = entries
        .flatten()
        .filter(|entry| entry.path().join(file_name).is_file())
        .count();
    (true, count)
}

fn count_json_files(root: &Path, budget: &mut usize, capped: &mut bool) -> (bool, usize) {
    if !root.is_dir() {
        return (false, 0);
    }
    let mut count = 0;
    let mut stack: Vec<(PathBuf, usize)> = vec![(root.to_path_buf(), 0)];
    while let Some((dir, depth)) = stack.pop() {
        let entries = match std::fs::read_dir(&dir) {
            Ok(entries) => entries,
            Err(_) => continue,
        };
        for entry in entries.flatten() {
            if *budget == 0 {
                *capped = true;
                return (true, count);
            }
            *budget -= 1;
            let path = entry.path();
            let is_dir = entry.file_type().map(|t| t.is_dir()).unwrap_or(false);
            if is_dir {
                if depth + 1 < MAX_DEPTH {
                    stack.push((path, depth + 1));
                }
            } else if path.extension().and_then(|ext| ext.to_str()) == Some("json") {
                count += 1;
            }
        }
    }
    (true, count)
}

/// Pure file-system discovery. Blocking: call it from `spawn_blocking`.
pub fn discover(outputs_dir: &Path) -> Discovery {
    let outputs_present = outputs_dir.is_dir();
    let mut capped = false;
    let mut budget = MAX_ENTRIES;

    let pilot = outputs_dir.join("w6").join("pilot");
    let (w6_present, w6_count) = count_named_children(&pilot, "w6_run.json");
    let learn = outputs_dir.join("learn");
    let (learn_present, learn_count) = count_named_children(&learn, "summary.json");
    let w5 = outputs_dir.join("w5");
    let (w5_present, w5_count) = count_json_files(&w5, &mut budget, &mut capped);

    Discovery {
        outputs_dir: outputs_dir.to_path_buf(),
        outputs_present,
        kinds: vec![
            KindCount { kind: "w6_corpus", source: pilot, present: w6_present, count: w6_count },
            KindCount { kind: "rl_lab", source: learn, present: learn_present, count: learn_count },
            KindCount { kind: "w5_study", source: w5, present: w5_present, count: w5_count },
        ],
        capped,
    }
}

pub struct LabAdapter {
    outputs_dir: PathBuf,
    runs_api_url: Option<String>,
    client: reqwest::Client,
}

impl LabAdapter {
    pub fn new(outputs_dir: PathBuf, runs_api_url: Option<String>) -> Result<Self, String> {
        let runs_api_url = match runs_api_url {
            Some(url) => {
                let trimmed = url.trim().trim_end_matches('/').to_owned();
                if !(trimmed.starts_with("http://") || trimmed.starts_with("https://")) {
                    return Err(format!("PLATFORM_LAB_RUNS_API_URL must start with http:// or https://, got {url:?}"));
                }
                Some(trimmed)
            }
            None => None,
        };
        Ok(Self { outputs_dir, runs_api_url, client: http_client(HTTP_TIMEOUT)? })
    }

    async fn get_json(&self, url: &str) -> Result<Value, String> {
        let response = self
            .client
            .get(url)
            .send()
            .await
            .map_err(|err| describe_transport(&err, HTTP_TIMEOUT))?;
        if !response.status().is_success() {
            return Err(format!("HTTP {}", response.status().as_u16()));
        }
        let text = response.text().await.map_err(|err| describe_transport(&err, HTTP_TIMEOUT))?;
        serde_json::from_str(&text).map_err(|_| "body is not JSON".to_owned())
    }

    /// Returns the runs API's total run count, or why it could not be read.
    async fn runs_api_total(&self, base: &str) -> Result<usize, String> {
        let health = self.get_json(&format!("{base}/health")).await?;
        if health.get("status").and_then(Value::as_str) != Some("ok") {
            return Err("runs API /health did not report ok".to_owned());
        }
        let runs = self.get_json(&format!("{base}/runs?limit=1")).await?;
        runs.get("total")
            .and_then(Value::as_u64)
            .map(|total| total as usize)
            .ok_or_else(|| "runs API /runs did not report a total".to_owned())
    }

    async fn check(&self) -> HealthReport {
        let system = SystemId::Lab;
        let outputs = self.outputs_dir.clone();
        let joined = tokio::time::timeout(
            FS_TIMEOUT,
            tokio::task::spawn_blocking(move || discover(&outputs)),
        )
        .await;
        let discovery = match joined {
            Ok(Ok(discovery)) => discovery,
            Ok(Err(_)) => return HealthReport::new(system, HealthState::Degraded, "run output discovery failed"),
            Err(_) => {
                return HealthReport::new(
                    system,
                    HealthState::Degraded,
                    format!("run output discovery did not finish within {} s", FS_TIMEOUT.as_secs()),
                )
            }
        };

        let api = match &self.runs_api_url {
            Some(base) => Some((base.clone(), self.runs_api_total(base).await)),
            None => None,
        };

        let kinds_json: Vec<Value> = discovery
            .kinds
            .iter()
            .map(|kind| json!({ "kind": kind.kind, "count": kind.count, "source": kind.source.display().to_string(), "present": kind.present }))
            .collect();
        let runs_api_json = match &api {
            Some((base, Ok(total))) => json!({ "base_url": base, "total": total }),
            Some((base, Err(reason))) => json!({ "base_url": base, "error": reason }),
            None => Value::Null,
        };
        let details = json!({
            "outputs_dir": discovery.outputs_dir.display().to_string(),
            "outputs_present": discovery.outputs_present,
            "capped": discovery.capped,
            "kinds": kinds_json,
            "runs_api": runs_api_json,
        });
        let counts = discovery
            .kinds
            .iter()
            .map(|kind| format!("{} {}", kind.kind, kind.count))
            .collect::<Vec<_>>()
            .join(", ");
        let qualifier = if discovery.capped { "at least " } else { "" };
        let total = discovery.total();
        let files_reason = format!(
            "{qualifier}{total} run output files under {} ({counts})",
            discovery.outputs_dir.display()
        );
        let api_reason = match &api {
            Some((base, Ok(total))) => format!("; runs API at {base} reports {total} runs"),
            Some((base, Err(reason))) => format!("; runs API at {base} not read: {reason}"),
            None => String::new(),
        };

        if discovery.capped {
            return HealthReport::new(
                system,
                HealthState::Degraded,
                format!("{files_reason}; discovery stopped at {MAX_ENTRIES} entries, so counts are lower bounds{api_reason}"),
            )
            .with_details(details);
        }
        if discovery.outputs_present && total > 0 {
            return HealthReport::new(system, HealthState::Connected, format!("{files_reason}{api_reason}"))
                .with_details(details);
        }
        if let Some((_, Ok(_))) = &api {
            return HealthReport::new(system, HealthState::Connected, format!("{files_reason}{api_reason}"))
                .with_details(details);
        }
        if discovery.outputs_present {
            return HealthReport::new(
                system,
                HealthState::Degraded,
                format!("no run outputs found under {}{api_reason}", discovery.outputs_dir.display()),
            )
            .with_details(details);
        }
        HealthReport::new(
            system,
            HealthState::Offline,
            format!("outputs dir {} not found{api_reason}", discovery.outputs_dir.display()),
        )
        .with_details(details)
    }
}

impl SystemAdapter for LabAdapter {
    fn system(&self) -> SystemId {
        SystemId::Lab
    }

    fn health(&self) -> BoxFuture<'_, HealthReport> {
        Box::pin(self.check())
    }

    fn capabilities(&self) -> CapabilityReport {
        CapabilityReport {
            system: SystemId::Lab,
            capabilities: LAB_CAPABILITIES.iter().map(|c| (*c).to_owned()).collect(),
        }
    }
}
