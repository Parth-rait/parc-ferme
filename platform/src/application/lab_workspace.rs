//! Read-only view over the generated results catalog used by the Lab workspace.
//! Catalog values are copied from source files by scripts/results_catalog.py; this layer only filters and pages.

use std::path::PathBuf;

use serde::Deserialize;
use serde_json::{json, Value};
use sha2::{Digest, Sha256};

pub const MAX_CATALOG_BYTES: u64 = 64 * 1024 * 1024;
pub const MAX_GRAPH_CATALOG_BYTES: u64 = 1024 * 1024;
pub const MAX_LIMIT: usize = 100;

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
    let graph_list = root
        .get("graphs")
        .and_then(Value::as_array)
        .ok_or_else(|| CatalogError::Corrupt("graphs must be an array".into()))?;
    if graph_list.is_empty() {
        return Err(CatalogError::Corrupt("graphs must not be empty".into()));
    }
    let inputs: Vec<Value> = graph_list
        .iter()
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
        let path = contained_file(repo_dir, std::path::Path::new(relpath))?;
        let data = std::fs::read(path).map_err(|err| CatalogError::Unavailable(err.to_string()))?;
        configuration.insert(
            name.clone(),
            json!(format!("sha256:{:x}", Sha256::digest(&data))),
        );
    }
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
    Ok(root)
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
