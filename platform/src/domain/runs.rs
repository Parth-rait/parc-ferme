//! The v1 run manifest (run_manifest.schema.json) with its three separate statuses.
use std::collections::BTreeMap;

use serde::{Deserialize, Serialize};

use super::ids;
use super::provenance::{Mode, Provenance, ValueWithReason};

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum RunKind {
    WorldRace,
    LabQss,
    LabOcp,
    LabStrategySearch,
    Calibration,
    Comparison,
    LabRl,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Fidelity {
    FullPhysics,
    ReducedOptimisation,
    ReducedMonteCarlo,
}

/// Execution axis: did the program run to completion.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "SCREAMING_SNAKE_CASE")]
pub enum ExecutionStatus {
    Created,
    Queued,
    Running,
    Succeeded,
    Failed,
    Cancelled,
    Partial,
}

/// Assessment axis: the technical or mathematical judgement of the result.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "SCREAMING_SNAKE_CASE")]
pub enum Assessment {
    Unknown,
    Feasible,
    Infeasible,
    NotApplicable,
}

/// Verdict axis: set only by a reviewer.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "SCREAMING_SNAKE_CASE")]
pub enum Verdict {
    NotReviewed,
    Accepted,
    Rejected,
    AcceptedWithCaveat,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RunStatus {
    pub execution: ExecutionStatus,
    pub assessment: Assessment,
    pub verdict: Verdict,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum AvailabilityStatus {
    Available,
    UnavailableInWorld,
    NotYetExported,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Availability {
    pub status: AvailabilityStatus,
    pub reason: Option<String>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct HashRef {
    pub hash: Option<String>,
    pub availability: Availability,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ArtifactRef {
    pub relpath: String,
    pub sha256: String,
    pub size_bytes: Option<u64>,
    pub media_type: Option<String>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Engine {
    pub name: String,
    pub version: Option<String>,
    pub source_commit: ValueWithReason<String>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct NativeStatus {
    pub system: String,
    pub field: String,
    pub value: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CheckResult {
    pub name: String,
    pub passed: Option<bool>,
    pub native_value: serde_json::Value,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RunManifest {
    pub schema_version: String,
    pub run_id: String,
    pub external_refs: BTreeMap<String, String>,
    pub kind: RunKind,
    pub mode: Mode,
    pub team_id: ValueWithReason<String>,
    pub vehicle_config_id: ValueWithReason<String>,
    pub track_version_id: ValueWithReason<String>,
    pub request_id: ValueWithReason<String>,
    pub parent_run_id: ValueWithReason<String>,
    pub session_ids: Vec<String>,
    pub dataset_ids: Vec<String>,
    pub engine: Engine,
    pub fidelity: Option<Fidelity>,
    pub seed: ValueWithReason<u64>,
    pub parameters: serde_json::Value,
    pub config_inputs: BTreeMap<String, HashRef>,
    pub inputs: Vec<ArtifactRef>,
    pub output_artifacts: Vec<ArtifactRef>,
    pub status: RunStatus,
    pub native_status: Vec<NativeStatus>,
    pub checks: Vec<CheckResult>,
    pub provenance: Provenance,
    pub created_at_utc: Option<String>,
    pub started_at_utc: Option<String>,
    pub finished_at_utc: Option<String>,
    pub limitations: Vec<String>,
    pub notes: String,
}

impl Availability {
    fn validate(&self, field: &str) -> Result<(), String> {
        match (self.status, &self.reason) {
            (AvailabilityStatus::Available, None) => Ok(()),
            (AvailabilityStatus::Available, Some(_)) => {
                Err(format!("{field}: available must have a null reason"))
            }
            (_, Some(reason)) if !reason.is_empty() => Ok(()),
            (_, _) => Err(format!(
                "{field}: a status other than available needs a reason"
            )),
        }
    }
}

impl HashRef {
    fn validate(&self, field: &str) -> Result<(), String> {
        match (&self.hash, self.availability.status) {
            (Some(hash), AvailabilityStatus::Available) => {
                if !ids::is_sha256_label(hash) {
                    return Err(format!("{field}: hash is not a sha256 label"));
                }
            }
            (None, status) if status != AvailabilityStatus::Available => {}
            (Some(_), _) => {
                return Err(format!(
                    "{field}: hash is set but availability is not available"
                ))
            }
            (None, _) => {
                return Err(format!(
                    "{field}: hash is null but availability says available"
                ))
            }
        }
        self.availability.validate(field)
    }
}

impl ArtifactRef {
    pub(crate) fn validate(&self) -> Result<(), String> {
        if self.relpath.is_empty() {
            return Err("artifact relpath is empty".to_owned());
        }
        if !ids::is_sha256_label(&self.sha256) {
            return Err(format!("artifact {} has a bad sha256", self.relpath));
        }
        Ok(())
    }
}

impl RunManifest {
    /// Checks the rules serde cannot express: null-with-reason pairs, id shapes, hash shapes, provenance.
    pub fn validate(&self) -> Result<(), String> {
        if self.schema_version != "1.0" {
            return Err(format!(
                "schema_version must be \"1.0\", found {:?}",
                self.schema_version
            ));
        }
        if !ids::is_valid_id(&self.run_id, "run") {
            return Err(format!("run_id {:?} is not a run_ identifier", self.run_id));
        }
        let references = [
            ("team_id", &self.team_id),
            ("vehicle_config_id", &self.vehicle_config_id),
            ("track_version_id", &self.track_version_id),
            ("request_id", &self.request_id),
            ("parent_run_id", &self.parent_run_id),
        ];
        for (field, reference) in references {
            reference.check(field)?;
            if let Some(id) = &reference.value {
                if !ids::is_any_id(id) {
                    return Err(format!("{field} {id:?} is not a platform identifier"));
                }
            }
        }
        self.seed.check("seed")?;
        self.engine.source_commit.check("engine.source_commit")?;
        if let Some(commit) = &self.engine.source_commit.value {
            if !ids::is_commit_sha(commit) {
                return Err("engine.source_commit is not a 40-character SHA".to_owned());
            }
        }
        for id in self.session_ids.iter().chain(self.dataset_ids.iter()) {
            if !ids::is_any_id(id) {
                return Err(format!("{id:?} is not a platform identifier"));
            }
        }
        for (key, hash_ref) in &self.config_inputs {
            hash_ref.validate(&format!("config_inputs.{key}"))?;
        }
        for artifact in self.inputs.iter().chain(self.output_artifacts.iter()) {
            artifact.validate()?;
        }
        self.provenance.validate()?;
        if !self.parameters.is_object() {
            return Err("parameters must be an object".to_owned());
        }
        Ok(())
    }
}

/// The list and overview view of a run: the three statuses and provenance, not the full manifest.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct RunSummary {
    pub run_id: String,
    pub kind: RunKind,
    pub mode: Mode,
    pub status: RunStatus,
    pub provenance: Provenance,
    pub created_at_utc: Option<String>,
    pub external_refs: BTreeMap<String, String>,
}

impl RunSummary {
    pub fn from_manifest(manifest: &RunManifest) -> Self {
        Self {
            run_id: manifest.run_id.clone(),
            kind: manifest.kind,
            mode: manifest.mode,
            status: manifest.status,
            provenance: manifest.provenance.clone(),
            created_at_utc: manifest.created_at_utc.clone(),
            external_refs: manifest.external_refs.clone(),
        }
    }
}
