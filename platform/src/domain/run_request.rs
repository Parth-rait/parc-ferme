//! The POST /api/v1/runs envelope and the run request it carries (contracts/platform/v1/run_request.schema.json).
//! The shape is checked here with deny_unknown_fields. Rules that depend on the executor are in
//! application/executor.rs. The v1 contract is not changed: target_system lives in the envelope, not in the request.
use std::collections::BTreeMap;

use serde::Deserialize;
use serde_json::{Map, Value};

use super::ids;
use super::provenance::{Mode, ValueWithReason};
use super::runs::RunKind;

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Envelope {
    pub target_system: String,
    pub run_request: Value,
}

#[derive(Debug, Clone, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EngineRef {
    pub name: String,
    pub version: Option<String>,
}

#[derive(Debug, Clone, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CutRef {
    pub mode: Mode,
    pub event_id: Option<String>,
    pub session_id: Option<String>,
    pub lap_number: Option<u64>,
}

#[derive(Debug, Clone, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ScenarioRef {
    pub track_id: Option<String>,
    pub laps: Option<u64>,
    pub cars: Option<u64>,
    pub track_length_m: Option<f64>,
    pub native_argv: Vec<String>,
    pub native_request: Option<Value>,
}

#[derive(Debug, Clone, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExecutionRef {
    pub seed: u64,
    pub replicate_count: u64,
    pub max_runtime_s: Option<f64>,
    pub resource_profile: Option<String>,
    pub output_profile: Option<String>,
}

#[derive(Debug, Clone, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SolverRef {
    pub name: Option<String>,
    pub version: Option<String>,
    pub options: Map<String, Value>,
}

#[derive(Debug, Clone, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RunRequest {
    pub schema_version: String,
    pub request_id: String,
    pub run_id: ValueWithReason<String>,
    pub external_refs: BTreeMap<String, String>,
    pub kind: RunKind,
    pub engine: EngineRef,
    pub fidelity: Option<Value>,
    pub mode: Mode,
    pub cut: CutRef,
    pub scenario: ScenarioRef,
    pub configuration: BTreeMap<String, String>,
    pub inputs: Vec<Value>,
    pub execution: ExecutionRef,
    pub solver: SolverRef,
    pub world_commit: ValueWithReason<String>,
    pub parent_run_id: ValueWithReason<String>,
    pub created_at_utc: Option<String>,
    pub notes: String,
}

pub fn parse_envelope(value: &Value) -> Result<Envelope, String> {
    serde_json::from_value(value.clone()).map_err(|err| format!("envelope: {err}"))
}

pub fn parse_request(value: &Value) -> Result<RunRequest, String> {
    serde_json::from_value(value.clone()).map_err(|err| format!("run_request: {err}"))
}

/// Rules that hold for every executor. The platform mints run_id and never accepts client-declared parents
/// or World commits. Each allow-listed executor validates its own fidelity and resolves inputs against its registry.
pub fn check_common(request: &RunRequest) -> Result<(), String> {
    if request.schema_version != "1.0" {
        return Err(format!(
            "schema_version must be \"1.0\", found {:?}",
            request.schema_version
        ));
    }
    if !ids::is_valid_id(&request.request_id, "req") {
        return Err("request_id is not a req_ identifier".to_owned());
    }
    request.run_id.check("run_id")?;
    if request.run_id.value.is_some() {
        return Err("run_id must be null: the platform mints the run identifier".to_owned());
    }
    request.world_commit.check("world_commit")?;
    if request.world_commit.value.is_some() {
        return Err("world_commit must be null for this executor".to_owned());
    }
    request.parent_run_id.check("parent_run_id")?;
    if request.parent_run_id.value.is_some() {
        return Err("parent_run_id must be null: no parent runs are accepted yet".to_owned());
    }
    if request.configuration.is_empty() {
        return Err("configuration must name at least one hash".to_owned());
    }
    for (name, hash) in &request.configuration {
        if !ids::is_sha256_label(hash) {
            return Err(format!("configuration.{name} is not a sha256 label"));
        }
    }
    for input in &request.inputs {
        let artifact: super::runs::ArtifactRef = serde_json::from_value(input.clone())
            .map_err(|err| format!("input artifact reference: {err}"))?;
        artifact.validate()?;
    }
    for (key, value) in &request.external_refs {
        let mut chars = key.chars();
        let key_ok = matches!(chars.next(), Some('a'..='z'))
            && chars.all(|c| matches!(c, 'a'..='z' | '0'..='9' | '_'));
        if !key_ok || value.is_empty() {
            return Err(format!("external_refs entry {key:?} is not valid"));
        }
    }
    if let Some(created) = &request.created_at_utc {
        if !created.ends_with('Z') {
            return Err("created_at_utc must be an RFC 3339 UTC timestamp ending in Z".to_owned());
        }
    }
    Ok(())
}
