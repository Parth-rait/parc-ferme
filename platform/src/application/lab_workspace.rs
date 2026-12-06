//! Read-only view over the generated results catalog used by the Lab workspace.
//! Catalog values are copied from source files by scripts/results_catalog.py; this layer only filters and pages.

use std::path::PathBuf;

use serde::Deserialize;
use serde_json::{json, Value};
use sha2::{Digest, Sha256};

pub const MAX_CATALOG_BYTES: u64 = 64 * 1024 * 1024;
pub const MAX_GRAPH_CATALOG_BYTES: u64 = 1024 * 1024;
pub const MAX_LIMIT: usize = 100;
pub const WORLD_GGV_GRAPH_ID: &str = "world_ggv_to_qss";
pub const QSS_WORLD_GRAPH_ID: &str = "world_ggv_qss_vs_world_replay";
pub const QSS_WORLD_ENV: &str = "PLATFORM_WORLD_QSS_INPUTS_REL_PATH";
const QSS_INPUTS_SCHEMA: &str = "parc.world.qss_inputs/1";

#[derive(Debug, Clone)]
pub struct LabWorkspaceConfig {
    pub catalog_json: PathBuf,
}

impl LabWorkspaceConfig {
    pub fn from_env() -> Self {
        Self {
            catalog_json: std::env::var_os("PLATFORM_CATALOG_JSON")
                .map(PathBuf::from)
                .unwrap_or_else(|| PathBuf::from("outputs/catalog/catalog.json")),
        }
    }
}

#[derive(Debug, Deserialize, Default)]
pub struct CatalogQuery {
    pub milestone: Option<String>,
    pub kind: Option<String>,
    pub q: Option<String>,
    pub limit: Option<usize>,
    pub offset: Option<usize>,
}

#[derive(Debug, PartialEq, Eq)]
pub enum CatalogError {
    Invalid(String),
    Unavailable(String),
    Corrupt(String),
}

pub fn catalog_page(path: &std::path::Path, query: &CatalogQuery) -> Result<Value, CatalogError> {
    let limit = query.limit.unwrap_or(50);
    let offset = query.offset.unwrap_or(0);
    if !(1..=MAX_LIMIT).contains(&limit) {
        return Err(CatalogError::Invalid(format!(
            "limit must be between 1 and {MAX_LIMIT}"
        )));
    }
    if query.q.as_ref().is_some_and(|q| q.len() > 120) {
        return Err(CatalogError::Invalid("q must be at most 120 bytes".into()));
    }
    let metadata =
        std::fs::metadata(path).map_err(|err| CatalogError::Unavailable(err.to_string()))?;
    if metadata.len() > MAX_CATALOG_BYTES {
        return Err(CatalogError::Unavailable(format!(
            "catalog exceeds {MAX_CATALOG_BYTES} bytes"
        )));
    }
    let bytes = std::fs::read(path).map_err(|err| CatalogError::Unavailable(err.to_string()))?;
    let root: Value =
        serde_json::from_slice(&bytes).map_err(|err| CatalogError::Corrupt(err.to_string()))?;
    let entries = root
        .get("entries")
        .and_then(Value::as_array)
        .ok_or_else(|| CatalogError::Corrupt("catalog must contain an entries array".into()))?;
    let milestone = query.milestone.as_deref().map(str::to_ascii_lowercase);
    let kind = query.kind.as_deref().map(str::to_ascii_lowercase);
    let needle = query.q.as_deref().map(str::to_ascii_lowercase);
    let filtered: Vec<&Value> = entries
        .iter()
        .filter(|entry| {
            milestone.as_ref().is_none_or(|m| {
                entry
                    .get("milestone")
                    .and_then(Value::as_str)
                    .is_some_and(|v| v.to_ascii_lowercase() == *m)
            }) && kind.as_ref().is_none_or(|k| {
                entry
                    .get("kind")
                    .and_then(Value::as_str)
                    .is_some_and(|v| v.to_ascii_lowercase() == *k)
            }) && needle
                .as_ref()
                .is_none_or(|q| entry.to_string().to_ascii_lowercase().contains(q))
        })
        .collect();
    let total = filtered.len();
    let page: Vec<Value> = filtered
        .into_iter()
        .skip(offset)
        .take(limit)
        .cloned()
        .collect();
    let mut milestones = serde_json::Map::new();
    let mut kinds = serde_json::Map::new();
    for entry in entries {
        let name = entry
            .get("milestone")
            .and_then(Value::as_str)
            .unwrap_or("unparsed");
        let count = milestones
            .entry(name.to_owned())
            .or_insert_with(|| json!({"entries":0,"by_kind":{}}));
        count["entries"] = json!(count["entries"].as_u64().unwrap_or(0) + 1);
        let kind = entry
            .get("kind")
            .and_then(Value::as_str)
            .unwrap_or("unknown");
        let kind_count = kinds.get(kind).and_then(Value::as_u64).unwrap_or(0);
        kinds.insert(kind.to_owned(), json!(kind_count + 1));
        let by_kind = count["by_kind"]
            .as_object_mut()
            .expect("initialized as object");
        let n = by_kind.get(kind).and_then(Value::as_u64).unwrap_or(0);
        by_kind.insert(kind.to_owned(), json!(n + 1));
    }
    if let Some(source_summary) = root.get("milestones").and_then(Value::as_object) {
        for (milestone, summary) in source_summary {
            milestones
                .entry(milestone.clone())
                .or_insert_with(|| summary.clone());
        }
    }
    Ok(json!({
        "available": true,
        "source": "generated results catalog",
        "total": total,
        "limit": limit,
        "offset": offset,
        "milestones": milestones,
        "kinds": kinds,
        "entries": page
    }))
}

/// The checked-in graph catalog is the source of truth for what the platform exposes. Input paths
/// are resolved below the repository root and returned with byte hashes so clients can submit an
/// immutable input reference without sending file paths or data to the executor.
pub fn graph_catalog(repo_dir: &std::path::Path) -> Result<Value, CatalogError> {
    let world_ggv = std::env::var_os("PLATFORM_WORLD_GGV_REL_PATH").map(PathBuf::from);
    let qss_inputs = std::env::var_os(QSS_WORLD_ENV).map(PathBuf::from);
    graph_catalog_with_inputs(repo_dir, world_ggv.as_deref(), qss_inputs.as_deref())
}

/// Build the public graph catalog with an operator-registered World GGV export. The configured
/// path is deliberately restricted to ignored runtime data under outputs/world_inputs; callers
/// cannot nominate paths through the HTTP request.
pub fn graph_catalog_with_world_input(
    repo_dir: &std::path::Path,
    world_ggv_relpath: Option<&std::path::Path>,
) -> Result<Value, CatalogError> {
    graph_catalog_with_inputs(repo_dir, world_ggv_relpath, None)
}

/// The catalog with both optional operator registrations. A missing or invalid QSS registration
/// marks only the comparison graph unavailable; it never fails the endpoint, and the World GGV
/// graph's top-level configuration and inputs are unaffected by it.
pub fn graph_catalog_with_inputs(
    repo_dir: &std::path::Path,
    world_ggv_relpath: Option<&std::path::Path>,
    qss_inputs_relpath: Option<&std::path::Path>,
) -> Result<Value, CatalogError> {
    let catalog_rel = std::path::Path::new("contracts/lab/v1/graph_catalog.json");
    let catalog_path = contained_file(repo_dir, catalog_rel)?;
    let metadata = std::fs::metadata(&catalog_path)
        .map_err(|err| CatalogError::Unavailable(err.to_string()))?;
    if metadata.len() > MAX_GRAPH_CATALOG_BYTES {
        return Err(CatalogError::Unavailable(format!(
            "graph catalog exceeds {MAX_GRAPH_CATALOG_BYTES} bytes"
        )));
    }
    let bytes =
        std::fs::read(&catalog_path).map_err(|err| CatalogError::Unavailable(err.to_string()))?;
    let mut root: Value =
        serde_json::from_slice(&bytes).map_err(|err| CatalogError::Corrupt(err.to_string()))?;
    if root.get("schema").and_then(Value::as_str) != Some("parc.lab.graph_catalog/1") {
        return Err(CatalogError::Corrupt(
            "graph catalog has an unsupported schema".into(),
        ));
    }
    if let Some(relative) = world_ggv_relpath {
        let components: Vec<_> = relative.components().collect();
        if relative.is_absolute()
            || components.len() < 3
            || components[0] != std::path::Component::Normal("outputs".as_ref())
            || components[1] != std::path::Component::Normal("world_inputs".as_ref())
            || components
                .iter()
                .any(|part| !matches!(part, std::path::Component::Normal(_)))
        {
            return Err(CatalogError::Invalid(
                "PLATFORM_WORLD_GGV_REL_PATH must name a file below outputs/world_inputs".into(),
            ));
        }
        let source_path = contained_file(repo_dir, relative)?;
        let source_bytes = std::fs::read(&source_path)
            .map_err(|err| CatalogError::Unavailable(err.to_string()))?;
        let source: Value = serde_json::from_slice(&source_bytes)
            .map_err(|err| CatalogError::Corrupt(format!("World GGV export is invalid JSON: {err}")))?;
        if source.pointer("/manifest/export_kind").and_then(Value::as_str) != Some("capability")
            || source.pointer("/manifest/provenance/origin").and_then(Value::as_str) != Some("world")
            || source.pointer("/manifest/provenance/label").and_then(Value::as_str) != Some("MODELLED")
            || source.pointer("/manifest/world_commit").and_then(Value::as_str).is_none()
            || source.get("envelope").and_then(Value::as_object).is_none()
        {
            return Err(CatalogError::Corrupt(
                "registered World GGV must be a World capability export labelled MODELLED".into(),
            ));
        }
        let graphs = root
            .get_mut("graphs")
            .and_then(Value::as_array_mut)
            .ok_or_else(|| CatalogError::Corrupt("graphs must be an array".into()))?;
        let graph = graphs
            .iter_mut()
            .find(|graph| graph["graph_id"] == "world_ggv_to_qss")
            .ok_or_else(|| CatalogError::Corrupt("registered World GGV graph is missing".into()))?;
        let input = graph["inputs"]
            .as_array_mut()
            .and_then(|inputs| inputs.iter_mut().find(|input| input["name"] == "world_ggv"))
            .ok_or_else(|| CatalogError::Corrupt("registered World GGV input is missing".into()))?;
        input["relpath"] = json!(relative.to_string_lossy());
        input["evidence_class"] = json!(["MODELLED"]);
        input["description"] = json!("Fresh World-generated GGV capability export registered from HPC output; simulator output, not measured telemetry.");
    }
    let graph_list = root
        .get("graphs")
        .and_then(Value::as_array)
        .ok_or_else(|| CatalogError::Corrupt("graphs must be an array".into()))?;
    if graph_list.is_empty() {
        return Err(CatalogError::Corrupt("graphs must not be empty".into()));
    }
    let inputs: Vec<Value> = graph_list
        .iter()
        .filter(|graph| graph["graph_id"] == WORLD_GGV_GRAPH_ID)
        .flat_map(|graph| {
            graph
                .get("inputs")
                .and_then(Value::as_array)
                .into_iter()
                .flatten()
        })
        .map(|input| {
            let relpath = input
                .get("relpath")
                .and_then(Value::as_str)
                .ok_or_else(|| CatalogError::Corrupt("graph input has no relpath".into()))?;
            let path = contained_file(repo_dir, std::path::Path::new(relpath))?;
            let data =
                std::fs::read(&path).map_err(|err| CatalogError::Unavailable(err.to_string()))?;
            let size = data.len();
            let sha256 = format!("sha256:{:x}", Sha256::digest(&data));
            let mut reference = input.clone();
            let object = reference
                .as_object_mut()
                .ok_or_else(|| CatalogError::Corrupt("graph input must be an object".into()))?;
            object.insert("sha256".into(), json!(sha256));
            object.insert("size_bytes".into(), json!(size));
            object.insert("media_type".into(), json!("application/json"));
            Ok(reference)
        })
        .collect::<Result<_, CatalogError>>()?;
    let mut configuration = serde_json::Map::new();
    configuration.insert(
        "graph_catalog".into(),
        json!(format!("sha256:{:x}", Sha256::digest(&bytes))),
    );
    let configuration_files = root
        .get("configuration_files")
        .and_then(Value::as_object)
        .ok_or_else(|| CatalogError::Corrupt("configuration_files must be an object".into()))?;
    for (name, relpath) in configuration_files {
        let relpath = relpath.as_str().ok_or_else(|| {
            CatalogError::Corrupt(format!("configuration file {name} is invalid"))
        })?;
        configuration.insert(name.clone(), json!(hash_contained(repo_dir, relpath)?.0));
    }
    let base_configuration = configuration.clone();
    for input in &inputs {
        let name = input
            .get("name")
            .and_then(Value::as_str)
            .ok_or_else(|| CatalogError::Corrupt("graph input has no name".into()))?;
        let sha256 = input
            .get("sha256")
            .and_then(Value::as_str)
            .ok_or_else(|| CatalogError::Corrupt("graph input has no sha256".into()))?;
        configuration.insert(name.to_owned(), json!(sha256));
    }
    root.as_object_mut()
        .expect("validated graph catalog object")
        .insert("configuration".into(), json!(configuration));
    root.as_object_mut()
        .expect("validated graph catalog object")
        .insert("input_artifacts".into(), json!(inputs));
    let qss_index = root["graphs"]
        .as_array()
        .and_then(|graphs| graphs.iter().position(|graph| graph["graph_id"] == QSS_WORLD_GRAPH_ID))
        .ok_or_else(|| CatalogError::Corrupt("registered QSS comparison graph is missing".into()))?;
    let qss_config_files: serde_json::Map<String, Value> = root["graphs"][qss_index]
        ["configuration_files"]
        .as_object()
        .cloned()
        .ok_or_else(|| CatalogError::Corrupt("QSS comparison graph has no configuration_files".into()))?;
    let qss_fields = match qss_inputs_relpath {
        None => Err(format!(
            "no operator registration: set {QSS_WORLD_ENV} to a registered qss_inputs.json"
        )),
        Some(relative) => qss_registration(repo_dir, relative, &base_configuration, &qss_config_files),
    };
    let graph = &mut root["graphs"][qss_index];
    match qss_fields {
        Ok(fields) => {
            graph["available"] = json!(true);
            graph["configuration"] = json!(fields.configuration);
            graph["input_artifacts"] = json!(fields.inputs);
            graph["registration"] = fields.registration;
        }
        Err(reason) => {
            graph["available"] = json!(false);
            graph["unavailable_reason"] = json!(reason);
        }
    }
    Ok(root)
}

struct QssFields {
    configuration: serde_json::Map<String, Value>,
    inputs: Vec<Value>,
    registration: Value,
}

fn hash_contained(repo_dir: &std::path::Path, relpath: &str) -> Result<(String, usize), CatalogError> {
    let path = contained_file(repo_dir, std::path::Path::new(relpath))?;
    let data = std::fs::read(path).map_err(|err| CatalogError::Unavailable(err.to_string()))?;
    Ok((format!("sha256:{:x}", Sha256::digest(&data)), data.len()))
}

/// Validate one operator-registered parc.world.qss_inputs/1 set without trusting it: the path shape,
/// containment, the registration schema, and the recorded hash of every file it references. Any
/// failure is returned as a reason, and the comparison graph is then unavailable.
fn qss_registration(
    repo_dir: &std::path::Path,
    relative: &std::path::Path,
    base_configuration: &serde_json::Map<String, Value>,
    config_files: &serde_json::Map<String, Value>,
) -> Result<QssFields, String> {
    let components: Vec<_> = relative.components().collect();
    if relative.is_absolute()
        || components.len() != 4
        || components[0] != std::path::Component::Normal("outputs".as_ref())
        || components[1] != std::path::Component::Normal("world_inputs".as_ref())
        || components[3] != std::path::Component::Normal("qss_inputs.json".as_ref())
        || components
            .iter()
            .any(|part| !matches!(part, std::path::Component::Normal(_)))
    {
        return Err(
            "the registration must be outputs/world_inputs/<set_id>/qss_inputs.json".into(),
        );
    }
    let set_id = components[2].as_os_str().to_string_lossy().into_owned();
    let set_prefix = format!("outputs/world_inputs/{set_id}/");
    let reg_relpath = relative.to_string_lossy().replace('\\', "/");
    let reg_path = contained_file(repo_dir, relative).map_err(|err| format!("{err:?}"))?;
    let outputs_root = repo_dir
        .canonicalize()
        .map_err(|err| err.to_string())?
        .join("outputs/world_inputs");
    if !reg_path.starts_with(&outputs_root) {
        return Err("the registration is outside outputs/world_inputs".into());
    }
    let reg_bytes = std::fs::read(&reg_path).map_err(|err| err.to_string())?;
    let reg: Value = serde_json::from_slice(&reg_bytes)
        .map_err(|err| format!("registration is invalid JSON: {err}"))?;
    if reg["schema"] != QSS_INPUTS_SCHEMA || reg["set_id"] != set_id.as_str() {
        return Err("registration schema or set_id does not match".into());
    }
    let text = |pointer: &str| -> Result<String, String> {
        reg.pointer(pointer)
            .and_then(Value::as_str)
            .map(str::to_owned)
            .ok_or_else(|| format!("registration is missing {pointer}"))
    };
    let ggv_relpath = text("/ggv/relpath")?;
    let ggv_sha = text("/ggv/sha256")?;
    let geometry_relpath = text("/geometry/relpath")?;
    let geometry_sha = text("/geometry/sha256")?;
    let track_id = text("/geometry/track_id")?;
    let mut referenced = vec![
        (ggv_relpath.clone(), ggv_sha.clone()),
        (geometry_relpath.clone(), geometry_sha.clone()),
        (text("/geometry/pack_manifest_relpath")?, text("/geometry/pack_manifest_sha256")?),
        (text("/world_run/run_record/relpath")?, text("/world_run/run_record/sha256")?),
    ];
    let files = reg
        .pointer("/world_run/files")
        .and_then(Value::as_object)
        .ok_or_else(|| "registration is missing /world_run/files".to_owned())?;
    for (relpath, sha) in files {
        referenced.push((
            relpath.clone(),
            sha.as_str()
                .ok_or_else(|| "a registered run file has no sha256".to_owned())?
                .to_owned(),
        ));
    }
    let export_dir = text("/world_run/export_dir_relpath")?;
    if !export_dir.starts_with(&set_prefix) {
        return Err("the World export directory lies outside the set".into());
    }
    let mut inputs = Vec::new();
    for (relpath, recorded) in &referenced {
        if !relpath.starts_with(&set_prefix) {
            return Err(format!("{relpath} lies outside the set directory"));
        }
        let (actual, size) = hash_contained(repo_dir, relpath).map_err(|err| format!("{err:?}"))?;
        if &actual != recorded {
            return Err(format!("sha256 mismatch for {relpath}"));
        }
        if relpath == &ggv_relpath || relpath == &geometry_relpath {
            inputs.push((relpath.clone(), actual, size));
        }
    }
    let (reg_sha, reg_size) = hash_contained(repo_dir, &reg_relpath).map_err(|err| format!("{err:?}"))?;
    let mut configuration = base_configuration.clone();
    for (name, relpath) in config_files {
        let relpath = relpath
            .as_str()
            .ok_or_else(|| format!("configuration file {name} is invalid"))?;
        configuration.insert(
            name.clone(),
            json!(hash_contained(repo_dir, relpath).map_err(|err| format!("{err:?}"))?.0),
        );
    }
    configuration.insert("qss_registration".into(), json!(reg_sha));
    configuration.insert("qss_ggv".into(), json!(ggv_sha));
    configuration.insert("qss_geometry".into(), json!(geometry_sha));
    let artifact = |relpath: &str, sha: &str, size: usize| {
        json!({"relpath": relpath, "sha256": sha, "size_bytes": size, "media_type": "application/json"})
    };
    let mut input_artifacts = vec![artifact(&reg_relpath, &reg_sha, reg_size)];
    for (relpath, sha, size) in &inputs {
        input_artifacts.push(artifact(relpath, sha, *size));
    }
    Ok(QssFields {
        configuration,
        inputs: input_artifacts,
        registration: json!({
            "relpath": reg_relpath,
            "set_id": set_id,
            "track_id": track_id,
            "sha256": reg_sha,
            "ggv_relpath": ggv_relpath,
            "geometry_sha256": geometry_sha,
        }),
    })
}

fn contained_file(
    root: &std::path::Path,
    relative: &std::path::Path,
) -> Result<PathBuf, CatalogError> {
    if relative.is_absolute()
        || relative
            .components()
            .any(|part| !matches!(part, std::path::Component::Normal(_)))
    {
        return Err(CatalogError::Corrupt(
            "graph catalog paths must be repository-relative normal paths".into(),
        ));
    }
    let root = root
        .canonicalize()
        .map_err(|err| CatalogError::Unavailable(err.to_string()))?;
    let path = root
        .join(relative)
        .canonicalize()
        .map_err(|err| CatalogError::Unavailable(err.to_string()))?;
    if !path.starts_with(&root) || !path.is_file() {
        return Err(CatalogError::Corrupt(
            "graph catalog path escapes the repository or is not a file".into(),
        ));
    }
    Ok(path)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn filters_pages_and_counts_only_catalog_rows() {
        let dir = std::env::temp_dir().join(format!("parc-catalog-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let path = dir.join("catalog.json");
        std::fs::write(
            &path,
            r#"{"entries":[
          {"id":"r1","milestone":"W6","kind":"race","labels":["MODELLED"]},
          {"id":"r2","milestone":"W6","kind":"race","labels":["MODELLED"]},
          {"id":"t1","milestone":"W8_runs_api","kind":"test_run","labels":[]}
        ]}"#,
        )
        .unwrap();
        let query = CatalogQuery {
            milestone: Some("w6".into()),
            kind: Some("race".into()),
            limit: Some(1),
            offset: Some(1),
            q: None,
        };
        let page = catalog_page(&path, &query).unwrap();
        assert_eq!(page["total"], 2);
        assert_eq!(page["entries"][0]["id"], "r2");
        assert_eq!(page["milestones"]["W6"]["by_kind"]["race"], 2);
        let _ = std::fs::remove_dir_all(dir);
    }
}
