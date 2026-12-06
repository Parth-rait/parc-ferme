//! Allow-listed, idempotent submission of registered Lab programs.
use std::collections::BTreeMap;
use std::path::PathBuf;

use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use tokio::process::Command;

use crate::domain::ids;
use crate::domain::provenance::{EvidenceClass, Mode, Provenance, ValueWithReason};
use crate::domain::runs::{
    ArtifactRef, Assessment, Availability, AvailabilityStatus, CheckResult, Engine,
    ExecutionStatus, Fidelity, HashRef, NativeStatus, RunKind, RunManifest, RunStatus, Verdict,
};
use crate::domain::time::now_utc_rfc3339;
use crate::persistence::repositories::{self, NewRun, Store};

const SCOPE: &str = "POST /api/v1/runs";
const SYNTHETIC_PROGRAM: &str = "synthetic_demo";
const GRAPH_PROGRAM: &str = "world_ggv_to_qss";
const QSS_PROGRAM: &str = "world_qss_vs_replay";
const MAX_GRAPH_RUNTIME_S: f64 = 120.0;

#[derive(Debug, Clone)]
struct GraphRun {
    graph_id: String,
    graph_version: String,
    top_knot_policy: String,
    integrator: String,
    configuration: BTreeMap<String, String>,
    inputs: Vec<ArtifactRef>,
    world_commit: String,
    runner_args: Vec<String>,
    geometry_sha256: Option<String>,
}

#[derive(Debug)]
pub enum SubmitError {
    Invalid(String),
    Conflict(String),
    Database(sqlx::Error),
    Corrupt(String),
}

impl From<sqlx::Error> for SubmitError {
    fn from(error: sqlx::Error) -> Self {
        Self::Database(error)
    }
}

#[derive(Debug, Clone)]
pub struct SubmissionConfig {
    pub repo_dir: PathBuf,
    pub outputs_dir: PathBuf,
    pub python: String,
}

impl SubmissionConfig {
    pub fn from_env() -> Self {
        let repo_dir = std::env::var_os("PLATFORM_REPO_DIR")
            .map(PathBuf::from)
            .unwrap_or_else(|| PathBuf::from(env!("CARGO_MANIFEST_DIR")).join(".."));
        Self {
            outputs_dir: std::env::var_os("PLATFORM_OUTPUTS_DIR")
                .map(PathBuf::from)
                .unwrap_or_else(|| repo_dir.join("outputs")),
            repo_dir,
            python: std::env::var("PLATFORM_LAB_PYTHON").unwrap_or_else(|_| "python3".to_owned()),
        }
    }
}

fn digest(value: &Value) -> String {
    format!(
        "sha256:{:x}",
        Sha256::digest(serde_json::to_vec(value).unwrap_or_default())
    )
}

async fn existing_response(
    store: &Store,
    key: &str,
    request_hash: &str,
) -> Result<Option<Value>, SubmitError> {
    use sqlx::Row;
    let row = sqlx::query("SELECT request_sha256,response_body_json FROM idempotency_keys WHERE scope=$1 AND (idempotency_key=$2 OR request_sha256=$3) ORDER BY CASE WHEN idempotency_key=$2 THEN 0 ELSE 1 END LIMIT 1")
        .bind(SCOPE).bind(key).bind(request_hash).fetch_optional(store.pool()).await?;
    let Some(row) = row else {
        return Ok(None);
    };
    let previous_hash: String = row.try_get("request_sha256")?;
    if previous_hash != request_hash {
        return Err(SubmitError::Conflict(
            "Idempotency-Key was already used for a different request".into(),
        ));
    }
    let body: Option<String> = row.try_get("response_body_json")?;
    body.and_then(|text| serde_json::from_str(&text).ok())
        .map(Some)
        .ok_or_else(|| SubmitError::Corrupt("idempotency response is missing or invalid".into()))
}

fn null_ref(reason: &str) -> ValueWithReason<String> {
    ValueWithReason {
        value: None,
        reason: Some(reason.to_owned()),
    }
}

fn manifest(run_id: &str, request: &Value) -> Result<RunManifest, SubmitError> {
    let request_id = request
        .get("request_id")
        .and_then(Value::as_str)
        .ok_or_else(|| SubmitError::Invalid("run_request.request_id is required".to_owned()))?;
    if !ids::is_valid_id(request_id, "req") {
        return Err(SubmitError::Invalid(
            "run_request.request_id must be a req_ identifier".to_owned(),
        ));
    }
    let seed = request
        .pointer("/execution/seed")
        .and_then(Value::as_u64)
        .ok_or_else(|| SubmitError::Invalid("run_request.execution.seed is required".to_owned()))?;
    let m = RunManifest {
        schema_version: "1.0".to_owned(), run_id: run_id.to_owned(), external_refs: BTreeMap::new(),
        kind: RunKind::LabStrategySearch, mode: Mode::NotApplicable,
        team_id: null_ref("No team is assigned to this synthetic Lab run."),
        vehicle_config_id: null_ref("The synthetic demo uses its bundled fixture configuration."),
        track_version_id: null_ref("This standalone synthetic Lab demo does not use a track."),
        request_id: ValueWithReason { value: Some(request_id.to_owned()), reason: None },
        parent_run_id: null_ref("This standalone Lab run has no parent run."),
        session_ids: Vec::new(), dataset_ids: Vec::new(),
        engine: Engine { name: "lab_synthetic_demo".to_owned(), version: Some("1".to_owned()), source_commit: null_ref("The local source commit is not pinned by this smoke runner.") },
        fidelity: None, seed: ValueWithReason { value: Some(seed), reason: None },
        parameters: json!({"program": SYNTHETIC_PROGRAM}),
        config_inputs: BTreeMap::new(), inputs: Vec::new(), output_artifacts: Vec::new(),
        status: RunStatus { execution: ExecutionStatus::Queued, assessment: Assessment::Unknown, verdict: Verdict::NotReviewed },
        native_status: vec![NativeStatus { system: "platform".into(), field: "source_linkage".into(), value: "reference_only_synthetic".into() }],
        checks: vec![CheckResult { name: "allow_list_program".into(), passed: Some(true), native_value: json!(SYNTHETIC_PROGRAM) }],
        provenance: Provenance { evidence_class: vec![EvidenceClass::Synthetic, EvidenceClass::Modelled], native_labels: vec!["SYNTHETIC: Standalone Lab demo uses its bundled fixture; no external race data is read".into()], caveat: Some("Synthetic Lab smoke run only. Output is produced by the Lab demo and is not measured race data.".into()) },
        created_at_utc: Some(now_utc_rfc3339()), started_at_utc: None, finished_at_utc: None,
        limitations: vec!["Synthetic demo only; not derived from World simulation or measured race data.".into()],
        notes: "Standalone synthetic Lab run. World and measured-data sources are not required.".into(),
    };
    m.validate().map_err(SubmitError::Corrupt)?;
    Ok(m)
}

fn graph_run(
    request: &crate::domain::run_request::RunRequest,
    config: &SubmissionConfig,
) -> Result<GraphRun, SubmitError> {
    let native = request
        .scenario
        .native_request
        .as_ref()
        .ok_or_else(|| SubmitError::Invalid("Lab graph native_request is required".into()))?;
    let native_object = native
        .as_object()
        .ok_or_else(|| SubmitError::Invalid("Lab graph native_request must be an object".into()))?;
    if native_object.len() != 4
        || ["graph_id", "graph_version", "parameters", "program"]
            .iter()
            .any(|key| !native_object.contains_key(*key))
    {
        return Err(SubmitError::Invalid(
            "Lab graph native_request must contain only graph_id, graph_version, parameters and program".into(),
        ));
    }
    if request.kind != RunKind::LabQss
        || request.engine.name != "lab_graph"
        || request.engine.version.as_deref() != Some("1")
        || request.fidelity.as_ref().and_then(Value::as_str) != Some("reduced_optimisation")
    {
        return Err(SubmitError::Invalid(
            "the allow-listed Lab graph requires kind lab_qss, engine lab_graph@1 and reduced_optimisation fidelity".into(),
        ));
    }
    let program = native
        .get("program")
        .and_then(Value::as_str)
        .unwrap_or_default();
    let (program, expected_graph_id) = match program {
        GRAPH_PROGRAM => (GRAPH_PROGRAM, GRAPH_PROGRAM),
        QSS_PROGRAM => (QSS_PROGRAM, crate::application::lab_workspace::QSS_WORLD_GRAPH_ID),
        _ => {
            return Err(SubmitError::Invalid(
                "requested Lab graph is not allow-listed".into(),
            ))
        }
    };
    let is_qss = program == QSS_PROGRAM;
    let catalog = crate::application::lab_workspace::graph_catalog(&config.repo_dir)
        .map_err(|err| SubmitError::Invalid(format!("Lab graph catalog: {err:?}")))?;
    let graph_id = native
        .get("graph_id")
        .and_then(Value::as_str)
        .ok_or_else(|| SubmitError::Invalid("graph_id is required".into()))?;
    let graph_version = native
        .get("graph_version")
        .and_then(Value::as_str)
        .ok_or_else(|| SubmitError::Invalid("graph_version is required".into()))?;
    let graph = catalog["graphs"]
        .as_array()
        .and_then(|graphs| {
            graphs
                .iter()
                .find(|graph| graph["graph_id"] == graph_id && graph["version"] == graph_version)
        })
        .ok_or_else(|| SubmitError::Invalid("requested Lab graph is not registered".into()))?;
    if graph_id != expected_graph_id {
        return Err(SubmitError::Invalid(
            "requested Lab graph is not allow-listed".into(),
        ));
    }
    if graph.get("available") == Some(&json!(false)) {
        return Err(SubmitError::Invalid(format!(
            "requested Lab graph is unavailable: {}",
            graph["unavailable_reason"].as_str().unwrap_or("not registered")
        )));
    }
    let scenario = &request.scenario;
    let track_ok = if is_qss {
        let registered_track = graph["registration"]["track_id"].as_str();
        registered_track.is_some()
            && scenario.track_id.as_deref() == registered_track
            && scenario.track_length_m.is_none()
            && scenario.laps.is_none()
            && scenario.cars.is_none()
            && scenario.native_argv.is_empty()
    } else {
        scenario.track_id.is_none()
            && scenario.laps.is_none()
            && scenario.cars.is_none()
            && scenario.track_length_m == Some(1200.0)
            && scenario.native_argv.is_empty()
    };
    if !track_ok {
        return Err(SubmitError::Invalid(if is_qss {
            "the registered QSS comparison accepts only its registered track_id, with track_length_m null".into()
        } else {
            "the registered Lab graph only accepts its catalogued synthetic 1200 m track-line input".into()
        }));
    }
    if request.execution.seed != 0
        || request.execution.replicate_count != 1
        || request.execution.max_runtime_s.is_none_or(|seconds| {
            !seconds.is_finite() || seconds <= 0.0 || seconds > MAX_GRAPH_RUNTIME_S
        })
    {
        return Err(SubmitError::Invalid(
            "the registered Lab graph is deterministic, accepts one replicate, and has a maximum runtime of 120 seconds".into(),
        ));
    }
    if request.solver.name.as_deref() != Some("qss")
        || request.solver.version.as_deref() != Some("1")
    {
        return Err(SubmitError::Invalid("solver must be qss@1".into()));
    }

    let parameters = native
        .get("parameters")
        .and_then(Value::as_object)
        .ok_or_else(|| SubmitError::Invalid("graph parameters must be an object".into()))?;
    if parameters.len() != 2 {
        return Err(SubmitError::Invalid(
            "graph parameters must include top_knot_policy and integrator only".into(),
        ));
    }
    let choice = |name: &str| -> Result<String, SubmitError> {
        let value = parameters
            .get(name)
            .and_then(Value::as_str)
            .ok_or_else(|| SubmitError::Invalid(format!("graph parameter {name} is required")))?;
        let choices = graph["parameters"][name]["choices"]
            .as_array()
            .ok_or_else(|| {
                SubmitError::Corrupt(format!("registered graph parameter {name} has no choices"))
            })?;
        if !choices.iter().any(|item| item.as_str() == Some(value)) {
            return Err(SubmitError::Invalid(format!(
                "graph parameter {name} must be one of the registered choices"
            )));
        }
        Ok(value.to_owned())
    };
    let top_knot_policy = choice("top_knot_policy")?;
    let integrator = choice("integrator")?;
    if request.solver.options.len() != 1
        || request
            .solver
            .options
            .get("integrator")
            .and_then(Value::as_str)
            != Some(integrator.as_str())
    {
        return Err(SubmitError::Invalid(
            "solver.options.integrator must match the registered graph parameter".into(),
        ));
    }

    // The World GGV graph keeps the global configuration and inputs; the QSS comparison uses its own.
    let (configuration_source, inputs_source) = if is_qss {
        (&graph["configuration"], &graph["input_artifacts"])
    } else {
        (&catalog["configuration"], &catalog["input_artifacts"])
    };
    let expected_configuration: BTreeMap<String, String> = configuration_source
        .as_object()
        .ok_or_else(|| SubmitError::Corrupt("graph catalog configuration is missing".into()))?
        .iter()
        .map(|(name, value)| {
            value
                .as_str()
                .map(|hash| (name.clone(), hash.to_owned()))
                .ok_or_else(|| SubmitError::Corrupt(format!("graph config hash {name} is invalid")))
        })
        .collect::<Result<_, _>>()?;
    if request.configuration != expected_configuration {
        return Err(SubmitError::Invalid(
            "configuration hashes do not match the current registered graph and input files".into(),
        ));
    }
    let expected_inputs: Vec<ArtifactRef> = inputs_source
        .as_array()
        .ok_or_else(|| SubmitError::Corrupt("graph catalog inputs are missing".into()))?
        .iter()
        .map(|item| {
            serde_json::from_value(json!({
                "relpath": item["relpath"],
                "sha256": item["sha256"],
                "size_bytes": item["size_bytes"],
                "media_type": item["media_type"]
            }))
            .map_err(|err| SubmitError::Corrupt(format!("registered input reference: {err}")))
        })
        .collect::<Result<_, _>>()?;
    let supplied_inputs: Vec<ArtifactRef> = request
        .inputs
        .iter()
        .cloned()
        .map(|item| {
            serde_json::from_value(item)
                .map_err(|err| SubmitError::Invalid(format!("input artifact reference: {err}")))
        })
        .collect::<Result<_, _>>()?;
    if supplied_inputs != expected_inputs {
        return Err(SubmitError::Invalid(
            "input artifacts must match the pinned artifacts registered for this graph".into(),
        ));
    }
    if request.mode != Mode::NotApplicable {
        return Err(SubmitError::Invalid(
            "Lab graph mode must be NOT_APPLICABLE".into(),
        ));
    }
    let ggv_relpath = if is_qss {
        graph["registration"]["ggv_relpath"]
            .as_str()
            .ok_or_else(|| SubmitError::Corrupt("registered QSS GGV path is missing".into()))?
            .to_owned()
    } else {
        expected_inputs
            .first()
            .ok_or_else(|| SubmitError::Corrupt("registered World GGV input is missing".into()))?
            .relpath
            .clone()
    };
    let repo_root = config.repo_dir.canonicalize()
        .map_err(|err| SubmitError::Invalid(format!("platform repository is unavailable: {err}")))?;
    let source_path = config.repo_dir.join(&ggv_relpath).canonicalize()
        .map_err(|err| SubmitError::Invalid(format!("World GGV input unavailable: {err}")))?;
    if !source_path.starts_with(&repo_root) || !source_path.is_file() {
        return Err(SubmitError::Invalid("registered World GGV path is outside the repository".into()));
    }
    let source: Value = serde_json::from_slice(
        &std::fs::read(&source_path)
            .map_err(|err| SubmitError::Invalid(format!("World GGV input unavailable: {err}")))?,
    )
    .map_err(|err| SubmitError::Corrupt(format!("World GGV input is invalid: {err}")))?;
    let world_commit = source
        .pointer("/manifest/world_commit")
        .and_then(Value::as_str)
        .ok_or_else(|| SubmitError::Corrupt("World GGV input has no source commit".into()))?
        .to_owned();
    if !ids::is_commit_sha(&world_commit) {
        return Err(SubmitError::Corrupt(
            "World GGV source commit is invalid".into(),
        ));
    }
    let (runner_args, geometry_sha256) = if is_qss {
        let registration_relpath = graph["registration"]["relpath"]
            .as_str()
            .ok_or_else(|| SubmitError::Corrupt("registered QSS input path is missing".into()))?;
        let geometry = graph["registration"]["geometry_sha256"]
            .as_str()
            .ok_or_else(|| SubmitError::Corrupt("registered QSS geometry hash is missing".into()))?;
        (
            vec![
                "--top-knot-policy".into(),
                top_knot_policy.clone(),
                "--integrator".into(),
                integrator.clone(),
                "--qss-inputs-relpath".into(),
                registration_relpath.to_owned(),
            ],
            Some(geometry.to_owned()),
        )
    } else {
        // Only an operator-registered GGV under outputs/world_inputs is passed to the runner. The
        // checked-in fixture is the runner's own default and is not named on the command line.
        let mut args = vec![
            "--top-knot-policy".into(),
            top_knot_policy.clone(),
            "--integrator".into(),
            integrator.clone(),
        ];
        if std::path::Path::new(&ggv_relpath).starts_with("outputs/world_inputs") {
            args.push("--world-ggv-relpath".into());
            args.push(ggv_relpath);
        }
        (args, None)
    };
    Ok(GraphRun {
        graph_id: graph_id.to_owned(),
        graph_version: graph_version.to_owned(),
        top_knot_policy,
        integrator,
        configuration: expected_configuration,
        inputs: expected_inputs,
        world_commit,
        runner_args,
        geometry_sha256,
    })
}

fn qss_manifest(
    run_id: &str,
    request: &Value,
    graph: &GraphRun,
) -> Result<RunManifest, SubmitError> {
    let request_id = request
        .get("request_id")
        .and_then(Value::as_str)
        .ok_or_else(|| SubmitError::Invalid("run_request.request_id is required".to_owned()))?;
    let geometry = graph
        .geometry_sha256
        .clone()
        .ok_or_else(|| SubmitError::Corrupt("QSS geometry hash is missing".into()))?;
    let config_inputs = graph
        .configuration
        .iter()
        .map(|(name, hash)| {
            (
                name.clone(),
                HashRef {
                    hash: Some(hash.clone()),
                    availability: Availability {
                        status: AvailabilityStatus::Available,
                        reason: None,
                    },
                },
            )
        })
        .collect();
    let manifest = RunManifest {
        schema_version: "1.0".into(),
        run_id: run_id.into(),
        external_refs: BTreeMap::new(),
        kind: RunKind::LabQss,
        mode: Mode::NotApplicable,
        team_id: null_ref("No team is assigned to the Lab comparison run."),
        vehicle_config_id: null_ref("The World GGV and replay carry source configuration hashes; no promoted vehicle configuration record is registered."),
        track_version_id: null_ref("The geometry is identified by its sha256 in config_inputs.qss_geometry; platform track version ids are prefixed identifiers, not file hashes."),
        request_id: ValueWithReason { value: Some(request_id.into()), reason: None },
        parent_run_id: null_ref("This standalone Lab comparison run has no parent run."),
        session_ids: Vec::new(),
        dataset_ids: Vec::new(),
        engine: Engine {
            name: "lab_graph".into(),
            version: Some("1".into()),
            source_commit: null_ref("The local Lab runtime commit is recorded in the execution environment, not pinned by this adapter."),
        },
        fidelity: Some(Fidelity::ReducedOptimisation),
        seed: ValueWithReason { value: None, reason: Some("This registered comparison is deterministic and uses no random seed.".into()) },
        parameters: json!({
            "program": QSS_PROGRAM,
            "graph_id": graph.graph_id,
            "graph_version": graph.graph_version,
            "top_knot_policy": graph.top_knot_policy,
            "integrator": graph.integrator
        }),
        config_inputs,
        inputs: graph.inputs.clone(),
        output_artifacts: Vec::new(),
        status: RunStatus { execution: ExecutionStatus::Queued, assessment: Assessment::Unknown, verdict: Verdict::NotReviewed },
        native_status: vec![
            NativeStatus { system: "lab".into(), field: "graph_id".into(), value: graph.graph_id.clone() },
            NativeStatus { system: "world".into(), field: "source_commit".into(), value: graph.world_commit.clone() },
            NativeStatus { system: "world".into(), field: "geometry_sha256".into(), value: geometry },
        ],
        checks: vec![
            CheckResult { name: "registered_graph".into(), passed: Some(true), native_value: json!({"graph_id":graph.graph_id,"version":graph.graph_version}) },
            CheckResult { name: "pinned_input_hashes".into(), passed: Some(true), native_value: json!(graph.inputs.iter().map(|input| &input.sha256).collect::<Vec<_>>()) },
        ],
        provenance: Provenance {
            evidence_class: vec![EvidenceClass::Modelled, EvidenceClass::Assumed],
            native_labels: vec![
                "MODELLED: The World replay lap and the World GGV capability are simulator outputs, not measured telemetry.".into(),
                "ASSUMED: The curvature smoothing window and the path step are registered processing choices.".into(),
            ],
            caveat: Some("Model against model: a reduced Lab QSS lap is compared with one World replay lap at the same lap fraction. No tolerance is applied and the verdict is NOT_REVIEWED.".into()),
        },
        created_at_utc: Some(now_utc_rfc3339()),
        started_at_utc: None,
        finished_at_utc: None,
        limitations: vec![
            "Model against model: the QSS lap and the World replay are two simulators, not validation against measured data.".into(),
            format!("World GGV source commit: {}.", graph.world_commit),
            "The verdict is NOT_REVIEWED; the metrics carry no tolerance and no pass or fail.".into(),
        ],
        notes: "Registered World GGV and geometry -> Lab QSS fixed-line lap, compared with a registered World replay lap.".into(),
    };
    manifest.validate().map_err(SubmitError::Corrupt)?;
    Ok(manifest)
}

fn graph_manifest(
    run_id: &str,
    request: &Value,
    graph: &GraphRun,
) -> Result<RunManifest, SubmitError> {
    let request_id = request
        .get("request_id")
        .and_then(Value::as_str)
        .ok_or_else(|| SubmitError::Invalid("run_request.request_id is required".to_owned()))?;
    let config_inputs = graph
        .configuration
        .iter()
        .map(|(name, hash)| {
            (
                name.clone(),
                HashRef {
                    hash: Some(hash.clone()),
                    availability: Availability {
                        status: AvailabilityStatus::Available,
                        reason: None,
                    },
                },
            )
        })
        .collect();
    let manifest = RunManifest {
        schema_version: "1.0".into(),
        run_id: run_id.into(),
        external_refs: BTreeMap::new(),
        kind: RunKind::LabQss,
        mode: Mode::NotApplicable,
        team_id: null_ref("No team is assigned to the Lab graph run."),
        vehicle_config_id: null_ref("The World GGV export carries source configuration hashes; no promoted vehicle configuration record is registered."),
        track_version_id: null_ref("The graph input is synthetic geometry, not a registered circuit."),
        request_id: ValueWithReason { value: Some(request_id.into()), reason: None },
        parent_run_id: null_ref("This standalone Lab graph run has no parent run."),
        session_ids: Vec::new(),
        dataset_ids: Vec::new(),
        engine: Engine {
            name: "lab_graph".into(),
            version: Some("1".into()),
            source_commit: null_ref("The local Lab runtime commit is recorded in the execution environment, not pinned by this first local adapter."),
        },
        fidelity: Some(Fidelity::ReducedOptimisation),
        seed: ValueWithReason { value: None, reason: Some("This registered graph is deterministic and uses no random seed.".into()) },
        parameters: json!({
            "program": GRAPH_PROGRAM,
            "graph_id": graph.graph_id,
            "graph_version": graph.graph_version,
            "top_knot_policy": graph.top_knot_policy,
            "integrator": graph.integrator
        }),
        config_inputs,
        inputs: graph.inputs.clone(),
        output_artifacts: Vec::new(),
        status: RunStatus { execution: ExecutionStatus::Queued, assessment: Assessment::Unknown, verdict: Verdict::NotReviewed },
        native_status: vec![
            NativeStatus { system: "lab".into(), field: "graph_id".into(), value: graph.graph_id.clone() },
            NativeStatus { system: "world".into(), field: "source_commit".into(), value: graph.world_commit.clone() },
        ],
        checks: vec![
            CheckResult { name: "registered_graph".into(), passed: Some(true), native_value: json!({"graph_id":graph.graph_id,"version":graph.graph_version}) },
            CheckResult { name: "pinned_input_hashes".into(), passed: Some(true), native_value: json!(graph.inputs.iter().map(|input| &input.sha256).collect::<Vec<_>>()) },
        ],
        provenance: Provenance {
            evidence_class: vec![EvidenceClass::Modelled, EvidenceClass::Assumed, EvidenceClass::Synthetic],
            native_labels: vec![
                format!("MODELLED: World GGV capability input is a checksum-pinned World simulator export at {} (not measured telemetry).", graph.inputs.first().map(|input| input.relpath.as_str()).unwrap_or("the registered fixture")),
                "ASSUMED: The GGV-to-envelope adapter applies its declared combined-demand convention.".into(),
                "SYNTHETIC: Track geometry is a straight-loop fixture, not a circuit.".into(),
            ],
            caveat: Some("Reduced Lab QSS result; no transient World physics, surveyed track geometry, or real race data are used.".into()),
        },
        created_at_utc: Some(now_utc_rfc3339()),
        started_at_utc: None,
        finished_at_utc: None,
        limitations: vec![
            "The track line is a synthetic loop and the result is not a real circuit lap prediction.".into(),
            format!("World GGV source commit: {}.", graph.world_commit),
            "The output is a reduced Lab model result; validation in transient World physics is not part of this run.".into(),
        ],
        notes: "Registered World GGV capability -> Lab envelope -> QSS fixed-line graph execution. The synthetic straight-loop track remains an explicit demonstration input.".into(),
    };
    manifest.validate().map_err(SubmitError::Corrupt)?;
    Ok(manifest)
}

fn job_body(job_id: &str, run_id: &str, state: &str) -> Value {
    json!({"job_id":job_id,"run_id":run_id,"backend":"local_allowlisted_lab","state":state,"scheduler_job_id":null})
}

/// Registers once before dispatch. A reused key with a different body is rejected.
pub async fn submit(
    store: &Store,
    config: SubmissionConfig,
    key: &str,
    envelope: &Value,
) -> Result<Value, SubmitError> {
    if !ids::is_correlation_id(key) {
        return Err(SubmitError::Invalid(
            "Idempotency-Key is missing or invalid".into(),
        ));
    }
    if envelope.get("target_system").and_then(Value::as_str) != Some("lab") {
        return Err(SubmitError::Invalid(
            "target_system must be lab for this executor".into(),
        ));
    }
    let hash = digest(envelope);
    if let Some(response) = existing_response(store, key, &hash).await? {
        return Ok(response);
    }
    let request = envelope
        .get("run_request")
        .ok_or_else(|| SubmitError::Invalid("run_request is required".into()))?;
    let typed_request =
        crate::domain::run_request::parse_request(request).map_err(SubmitError::Invalid)?;
    crate::domain::run_request::check_common(&typed_request).map_err(SubmitError::Invalid)?;
    let program = request
        .pointer("/scenario/native_request/program")
        .and_then(Value::as_str)
        .ok_or_else(|| {
            SubmitError::Invalid("scenario.native_request.program is required".into())
        })?;
    let run_id = ids::mint("run");
    let job_id = ids::mint("job");
    let (manifest, program, runner_args, output_name) = match program {
        SYNTHETIC_PROGRAM => {
            if typed_request.kind != RunKind::LabStrategySearch
                || typed_request.engine.name != SYNTHETIC_PROGRAM
                || typed_request.fidelity.is_some()
                || !typed_request.inputs.is_empty()
            {
                return Err(SubmitError::Invalid(
                    "synthetic_demo requires lab_strategy_search, engine synthetic_demo and no input artifacts".into(),
                ));
            }
            (
                manifest(&run_id, request)?,
                SYNTHETIC_PROGRAM.to_owned(),
                Vec::new(),
                "synthetic_demo_result.json".to_owned(),
            )
        }
        GRAPH_PROGRAM => {
            let graph = graph_run(&typed_request, &config)?;
            let manifest = graph_manifest(&run_id, request, &graph)?;
            (
                manifest,
                GRAPH_PROGRAM.to_owned(),
                graph.runner_args,
                "lab_graph_result.json".to_owned(),
            )
        }
        QSS_PROGRAM => {
            let graph = graph_run(&typed_request, &config)?;
            let manifest = qss_manifest(&run_id, request, &graph)?;
            (
                manifest,
                QSS_PROGRAM.to_owned(),
                graph.runner_args,
                "qss_world_comparison.json".to_owned(),
            )
        }
        _ => {
            return Err(SubmitError::Invalid(
                "Lab program is not allow-listed".into(),
            ))
        }
    };
    let manifest = manifest;
    let response =
        json!({"run_id":run_id,"job_id":job_id,"status":"QUEUED","provenance":manifest.provenance});
    let now = now_utc_rfc3339();
    let request_text =
        serde_json::to_string(request).map_err(|e| SubmitError::Corrupt(e.to_string()))?;
    let body_text =
        serde_json::to_string(&manifest).map_err(|e| SubmitError::Corrupt(e.to_string()))?;
    let job_text = serde_json::to_string(&job_body(&job_id, &run_id, "QUEUED")).unwrap();
    let response_text = serde_json::to_string(&response).unwrap();
    let mut tx = store.pool().begin().await?;
    let inserted = sqlx::query("INSERT INTO idempotency_keys (scope,idempotency_key,request_sha256,resource_id,response_status,response_body_json,created_at_utc) VALUES ($1,$2,$3,$4,202,$5,$6) ON CONFLICT (scope,idempotency_key) DO NOTHING")
        .bind(SCOPE).bind(key).bind(&hash).bind(&run_id).bind(&response_text).bind(&now).execute(&mut *tx).await?.rows_affected();
    if inserted == 0 {
        let row = sqlx::query("SELECT request_sha256,response_body_json FROM idempotency_keys WHERE scope=$1 AND (idempotency_key=$2 OR request_sha256=$3) ORDER BY CASE WHEN idempotency_key=$2 THEN 0 ELSE 1 END LIMIT 1")
            .bind(SCOPE).bind(key).bind(&hash).fetch_one(&mut *tx).await?;
        use sqlx::Row;
        let old_hash: String = row.try_get("request_sha256")?;
        let old_body: Option<String> = row.try_get("response_body_json")?;
        tx.rollback().await?;
        if old_hash != hash {
            return Err(SubmitError::Conflict(
                "Idempotency-Key was already used for a different request".into(),
            ));
        }
        return old_body
            .and_then(|s| serde_json::from_str(&s).ok())
            .ok_or_else(|| SubmitError::Corrupt("idempotency response is missing".into()));
    }
    repositories::insert_run_request(
        &mut *tx,
        &manifest.request_id.value.clone().unwrap(),
        &request_text,
        &now,
    )
    .await?;
    let kind_value = serde_json::to_value(manifest.kind).unwrap();
    let kind = kind_value.as_str().unwrap();
    let mode_value = serde_json::to_value(manifest.mode).unwrap();
    let mode = mode_value.as_str().unwrap();
    let execution = "QUEUED";
    let assessment = "UNKNOWN";
    let verdict = "NOT_REVIEWED";
    let evidence = serde_json::to_string(&manifest.provenance.evidence_class).unwrap();
    let run_row = NewRun {
        run_id: &run_id,
        kind,
        mode,
        execution,
        assessment,
        verdict,
        evidence_classes: &evidence,
        request_id: manifest.request_id.value.as_deref(),
        created_at_utc: manifest.created_at_utc.as_deref(),
        body_json: &body_text,
        registered_at_utc: &now,
    };
    repositories::insert_run(&mut *tx, &run_row).await?;
    sqlx::query("INSERT INTO compute_jobs(job_id,run_id,backend,state,scheduler_job_id,body_json,registered_at_utc) VALUES($1,$2,'local_allowlisted_lab','QUEUED',NULL,$3,$4)")
        .bind(&job_id).bind(&run_id).bind(&job_text).bind(&now).execute(&mut *tx).await?;
    tx.commit().await?;
    tokio::spawn(execute(
        store.clone(),
        config,
        run_id,
        job_id,
        program,
        runner_args,
        output_name,
    ));
    Ok(response)
}

async fn execute(
    store: Store,
    config: SubmissionConfig,
    run_id: String,
    job_id: String,
    program: String,
    runner_args: Vec<String>,
    output_name: String,
) {
    let started = now_utc_rfc3339();
    let Some(mut manifest) = store
        .get_run(&run_id)
        .await
        .ok()
        .flatten()
        .and_then(|v| serde_json::from_value::<RunManifest>(v).ok())
    else {
        return;
    };
    manifest.status.execution = ExecutionStatus::Running;
    manifest.started_at_utc = Some(started.clone());
    let _ = update(&store, &run_id, &job_id, &manifest, "RUNNING").await;
    let out_dir = config.outputs_dir.join("platform_runs").join(&run_id);
    let script = config.repo_dir.join("scripts/platform_lab_runner.py");
    let mut command = Command::new(&config.python);
    command
        .arg(&script)
        .arg("--program")
        .arg(&program)
        .arg("--out-dir")
        .arg(&out_dir)
        .current_dir(&config.repo_dir)
        .env("PYTHONPATH", config.repo_dir.join("src"))
        .kill_on_drop(true);
    command.args(&runner_args);
    let result = tokio::time::timeout(std::time::Duration::from_secs(120), command.output()).await;
    let finished = now_utc_rfc3339();
    match result {
        Ok(Ok(output)) if output.status.success() => {
            let file = out_dir.join(&output_name);
            match std::fs::read(&file) {
                Ok(bytes) => {
                    let verified = match program.as_str() {
                        GRAPH_PROGRAM => verify_graph_result(&bytes, &manifest),
                        QSS_PROGRAM => verify_qss_result(&bytes, &manifest),
                        _ => Ok(()),
                    };
                    if let Err(reason) = verified {
                        manifest.finished_at_utc = Some(finished.clone());
                        manifest.limitations.push(reason);
                        fail(&store, &run_id, &job_id, &mut manifest, &finished).await;
                        return;
                    }
                    let hash = format!("sha256:{:x}", Sha256::digest(&bytes));
                    let relpath = format!("platform_runs/{run_id}/{output_name}");
                    manifest.output_artifacts.push(ArtifactRef {
                        relpath: relpath.clone(),
                        sha256: hash.clone(),
                        size_bytes: Some(bytes.len() as u64),
                        media_type: Some("application/json".into()),
                    });
                    manifest.status.execution = ExecutionStatus::Succeeded;
                    manifest.finished_at_utc = Some(finished.clone());
                    let artifact = json!({"artifact_id":ids::mint("art"),"relpath":relpath,"uri":null,"sha256":hash,"size_bytes":bytes.len(),"media_type":"application/json","payload_schema":null,"payload_schema_version":null,"produced_by":program,"access":"internal"});
                    let am_id = ids::mint("amf");
                    let am = json!({"schema_version":"1.0","artifact_manifest_id":am_id,"run_id":run_id,"artifacts":[artifact],"notes":"Allow-listed Lab output; provenance and limitations are recorded on the run."});
                    if manifest.validate().is_err()
                        || complete(&store, &run_id, &job_id, &manifest, &artifact, &am)
                            .await
                            .is_err()
                    {
                        fail(&store, &run_id, &job_id, &mut manifest, &finished).await;
                    }
                }
                Err(_) => fail(&store, &run_id, &job_id, &mut manifest, &finished).await,
            }
        }
        _ => fail(&store, &run_id, &job_id, &mut manifest, &finished).await,
    }
}

fn verify_graph_result(bytes: &[u8], manifest: &RunManifest) -> Result<(), String> {
    let result: Value = serde_json::from_slice(bytes)
        .map_err(|err| format!("Lab graph result is invalid JSON: {err}"))?;
    if result.get("schema").and_then(Value::as_str) != Some("parc.lab.graph_result/1")
        || result.get("graph_id").and_then(Value::as_str)
            != manifest.parameters.get("graph_id").and_then(Value::as_str)
        || result.get("graph_version").and_then(Value::as_str)
            != manifest
                .parameters
                .get("graph_version")
                .and_then(Value::as_str)
    {
        return Err("Lab graph result identity does not match the submitted graph.".into());
    }
    let expected_configuration: serde_json::Map<String, Value> = manifest
        .config_inputs
        .iter()
        .map(|(name, hash)| (name.clone(), json!(hash.hash)))
        .collect();
    if result.get("configuration") != Some(&Value::Object(expected_configuration)) {
        return Err("Lab graph result configuration hashes differ from the submitted run.".into());
    }
    let result_inputs = result
        .get("inputs")
        .and_then(Value::as_object)
        .ok_or_else(|| "Lab graph result input references are missing.".to_owned())?;
    for input in &manifest.inputs {
        let matched = result_inputs.values().any(|actual| {
            actual.get("relpath").and_then(Value::as_str) == Some(input.relpath.as_str())
                && actual.get("sha256").and_then(Value::as_str) == Some(input.sha256.as_str())
        });
        if !matched {
            return Err(format!(
                "Lab graph output was produced from a different input hash: {}.",
                input.relpath
            ));
        }
    }
    let lap_time = result
        .pointer("/outputs/lap_time_s")
        .and_then(Value::as_f64)
        .ok_or_else(|| "Lab graph result has no finite lap_time_s output.".to_owned())?;
    if !lap_time.is_finite() || lap_time <= 0.0 {
        return Err("Lab graph result lap_time_s must be positive and finite.".into());
    }
    for required in ["MODELLED", "ASSUMED", "SYNTHETIC"] {
        if !manifest
            .provenance
            .evidence_class
            .iter()
            .any(|label| format!("{label:?}").to_ascii_uppercase() == required)
        {
            return Err(format!(
                "Submitted graph manifest is missing {required} provenance."
            ));
        }
    }
    Ok(())
}

/// The comparison output must carry the submitted identity, configuration and pinned inputs, be
/// labelled model against model (no MEASURED anywhere in provenance), keep verdict NOT_REVIEWED,
/// and report a finite, positive QSS lap time.
fn verify_qss_result(bytes: &[u8], manifest: &RunManifest) -> Result<(), String> {
    let result: Value = serde_json::from_slice(bytes)
        .map_err(|err| format!("QSS comparison result is invalid JSON: {err}"))?;
    if result.get("schema").and_then(Value::as_str) != Some("parc.lab.qss_world_comparison/1")
        || result.get("graph_id") != manifest.parameters.get("graph_id")
        || result.get("graph_version") != manifest.parameters.get("graph_version")
    {
        return Err("QSS comparison identity does not match the submitted graph.".into());
    }
    let expected_configuration: serde_json::Map<String, Value> = manifest
        .config_inputs
        .iter()
        .map(|(name, hash)| (name.clone(), json!(hash.hash)))
        .collect();
    if result.get("configuration") != Some(&Value::Object(expected_configuration)) {
        return Err("QSS comparison configuration hashes differ from the submitted run.".into());
    }
    let result_inputs = result
        .get("inputs")
        .and_then(Value::as_object)
        .ok_or_else(|| "QSS comparison input references are missing.".to_owned())?;
    for input in &manifest.inputs {
        let matched = result_inputs.values().any(|actual| {
            actual.get("relpath").and_then(Value::as_str) == Some(input.relpath.as_str())
                && actual.get("sha256").and_then(Value::as_str) == Some(input.sha256.as_str())
        });
        if !matched {
            return Err(format!(
                "QSS comparison was produced from a different input hash: {}.",
                input.relpath
            ));
        }
    }
    if result.get("verdict").and_then(Value::as_str) != Some("NOT_REVIEWED") {
        return Err("QSS comparison verdict must be NOT_REVIEWED.".into());
    }
    let lap_time = result
        .pointer("/outputs/qss/lap_time_s")
        .and_then(Value::as_f64)
        .ok_or_else(|| "QSS comparison has no finite lap time.".to_owned())?;
    if !lap_time.is_finite() || lap_time <= 0.0 {
        return Err("QSS comparison lap time must be positive and finite.".into());
    }
    if result
        .get("provenance")
        .is_some_and(|provenance| provenance.to_string().contains("MEASURED"))
    {
        return Err("QSS comparison provenance must not claim MEASURED data.".into());
    }
    for required in ["MODELLED", "ASSUMED"] {
        if !manifest
            .provenance
            .evidence_class
            .iter()
            .any(|label| format!("{label:?}").to_ascii_uppercase() == required)
        {
            return Err(format!(
                "Submitted comparison manifest is missing {required} provenance."
            ));
        }
    }
    if manifest
        .provenance
        .evidence_class
        .iter()
        .any(|label| format!("{label:?}").to_ascii_uppercase() == "SYNTHETIC")
    {
        return Err("Submitted comparison manifest must not carry SYNTHETIC provenance.".into());
    }
    Ok(())
}

async fn fail(
    store: &Store,
    run_id: &str,
    job_id: &str,
    manifest: &mut RunManifest,
    finished: &str,
) {
    manifest.status.execution = ExecutionStatus::Failed;
    manifest.finished_at_utc = Some(finished.to_owned());
    manifest
        .limitations
        .push("Allow-listed Lab execution failed; inspect platform logs.".into());
    let _ = update(store, run_id, job_id, manifest, "FAILED").await;
}

async fn update(
    store: &Store,
    run_id: &str,
    job_id: &str,
    manifest: &RunManifest,
    state: &str,
) -> Result<(), sqlx::Error> {
    let body = serde_json::to_string(manifest).unwrap_or_else(|_| "{}".into());
    let job = serde_json::to_string(&job_body(job_id, run_id, state)).unwrap();
    let now = now_utc_rfc3339();
    let mut tx = store.pool().begin().await?;
    sqlx::query(
        "UPDATE runs SET execution_status=$1, body_json=$2, registered_at_utc=$3 WHERE run_id=$4",
    )
    .bind(state)
    .bind(body)
    .bind(&now)
    .bind(run_id)
    .execute(&mut *tx)
    .await?;
    sqlx::query("UPDATE compute_jobs SET state=$1, body_json=$2 WHERE job_id=$3")
        .bind(state)
        .bind(job)
        .bind(job_id)
        .execute(&mut *tx)
        .await?;
    tx.commit().await?;
    Ok(())
}

async fn complete(
    store: &Store,
    run_id: &str,
    job_id: &str,
    manifest: &RunManifest,
    artifact: &Value,
    artifact_manifest: &Value,
) -> Result<(), sqlx::Error> {
    let now = now_utc_rfc3339();
    let body = serde_json::to_string(manifest).expect("valid run manifest serializes");
    let job = serde_json::to_string(&job_body(job_id, run_id, "SUCCEEDED")).unwrap();
    let artifact_body = serde_json::to_string(artifact).unwrap();
    let artifact_manifest_body = serde_json::to_string(artifact_manifest).unwrap();
    let mut tx = store.pool().begin().await?;
    sqlx::query("UPDATE runs SET execution_status='SUCCEEDED',body_json=$1,registered_at_utc=$2 WHERE run_id=$3")
        .bind(body).bind(&now).bind(run_id).execute(&mut *tx).await?;
    sqlx::query("UPDATE compute_jobs SET state='SUCCEEDED',body_json=$1 WHERE job_id=$2")
        .bind(job)
        .bind(job_id)
        .execute(&mut *tx)
        .await?;
    sqlx::query("INSERT INTO run_artifacts(artifact_id,run_id,relpath,sha256,size_bytes,media_type,body_json,registered_at_utc) VALUES($1,$2,$3,$4,$5,$6,$7,$8)")
        .bind(artifact["artifact_id"].as_str().unwrap()).bind(run_id).bind(artifact["relpath"].as_str().unwrap())
        .bind(artifact["sha256"].as_str().unwrap()).bind(artifact["size_bytes"].as_i64().unwrap())
        .bind(artifact["media_type"].as_str().unwrap()).bind(artifact_body).bind(&now)
        .execute(&mut *tx).await?;
    sqlx::query("INSERT INTO artifact_manifests(artifact_manifest_id,run_id,body_json,registered_at_utc) VALUES($1,$2,$3,$4)")
        .bind(artifact_manifest["artifact_manifest_id"].as_str().unwrap()).bind(run_id)
        .bind(artifact_manifest_body).bind(now).execute(&mut *tx).await?;
    tx.commit().await?;
    Ok(())
}
