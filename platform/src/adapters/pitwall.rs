//! Pit Wall (Track A FastAPI): GET /health, then a read-only list from GET /api/races. Only the list is read.
//! Offline is reported as OFFLINE, never as zero races.
use std::time::Duration;

use serde_json::{json, Value};

use super::{describe_transport, http_client, BoxFuture, CapabilityReport, HealthReport, HealthState, SystemAdapter, SystemId};

pub const PITWALL_CAPABILITIES: &[&str] = &["race_list"];

pub struct PitwallAdapter {
    base_url: String,
    timeout: Duration,
    client: reqwest::Client,
}

impl PitwallAdapter {
    pub fn new(base_url: &str, timeout: Duration) -> Result<Self, String> {
        let trimmed = base_url.trim().trim_end_matches('/');
        if !(trimmed.starts_with("http://") || trimmed.starts_with("https://")) {
            return Err(format!("PLATFORM_PITWALL_URL must start with http:// or https://, got {base_url:?}"));
        }
        Ok(Self {
            base_url: trimmed.to_owned(),
            timeout,
            client: http_client(timeout)?,
        })
    }

    fn url(&self, path: &str) -> String {
        format!("{}{}", self.base_url, path)
    }

    async fn check(&self) -> HealthReport {
        let system = SystemId::Pitwall;
        let health_response = match self.client.get(self.url("/health")).send().await {
            Ok(response) => response,
            Err(err) => {
                return HealthReport::new(
                    system,
                    HealthState::Offline,
                    format!("no response from {}: {}", self.base_url, describe_transport(&err, self.timeout)),
                )
            }
        };
        let status = health_response.status();
        if !status.is_success() {
            return HealthReport::new(
                system,
                HealthState::Degraded,
                format!("GET /health returned HTTP {}", status.as_u16()),
            );
        }
        let text = match health_response.text().await {
            Ok(text) => text,
            Err(err) => {
                return HealthReport::new(
                    system,
                    HealthState::Offline,
                    format!("GET /health body not read: {}", describe_transport(&err, self.timeout)),
                )
            }
        };
        let health: Value = match serde_json::from_str(&text) {
            Ok(value) => value,
            Err(_) => {
                return HealthReport::new(system, HealthState::Degraded, "GET /health returned a body that is not JSON")
            }
        };
        if health.get("status").and_then(Value::as_str) != Some("ok") {
            return HealthReport::new(system, HealthState::Degraded, "GET /health did not report status ok");
        }

        let races_response = match self.client.get(self.url("/api/races")).send().await {
            Ok(response) => response,
            Err(err) => {
                return HealthReport::new(
                    system,
                    HealthState::Degraded,
                    format!("GET /health is ok but /api/races: {}", describe_transport(&err, self.timeout)),
                )
            }
        };
        let races_status = races_response.status();
        if !races_status.is_success() {
            return HealthReport::new(
                system,
                HealthState::Degraded,
                format!("GET /health is ok but GET /api/races returned HTTP {}", races_status.as_u16()),
            );
        }
        let races_text = match races_response.text().await {
            Ok(text) => text,
            Err(_) => {
                return HealthReport::new(system, HealthState::Degraded, "GET /api/races body not read")
            }
        };
        let count = match serde_json::from_str::<Value>(&races_text) {
            Ok(Value::Array(items)) => items.len(),
            _ => return HealthReport::new(system, HealthState::Degraded, "GET /api/races did not return a JSON list"),
        };
        HealthReport::new(
            system,
            HealthState::Connected,
            format!("GET /health ok; GET /api/races lists {count} races (read-only)"),
        )
        .with_details(json!({ "base_url": self.base_url, "races_listed": count }))
    }
}

impl SystemAdapter for PitwallAdapter {
    fn system(&self) -> SystemId {
        SystemId::Pitwall
    }

    fn health(&self) -> BoxFuture<'_, HealthReport> {
        Box::pin(self.check())
    }

    fn capabilities(&self) -> CapabilityReport {
        CapabilityReport {
            system: SystemId::Pitwall,
            capabilities: PITWALL_CAPABILITIES.iter().map(|c| (*c).to_owned()).collect(),
        }
    }
}
