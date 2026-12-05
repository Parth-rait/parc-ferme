//! Adapter configuration from environment variables. Tests build it directly and never read the environment.
use std::net::TcpListener;
use std::path::PathBuf;

pub const DEFAULT_PITWALL_URL: &str = "http://127.0.0.1:8000";
pub const DEFAULT_OUTPUTS_DIR: &str = "outputs";
pub const DEFAULT_WORLD_DIR: &str = "world";
pub const DEFAULT_NODE_BIN: &str = "node";
pub const DEFAULT_WORLD_RECENT_DAYS: u64 = 14;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum HpcMode {
    /// Not running on the HPC: the HPC adapter reports UNKNOWN and runs nothing.
    Off,
    /// Running on an HPC login or compute node: `squeue` may be run with fixed arguments.
    Local,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct AdapterConfig {
    /// Track A FastAPI base URL (PLATFORM_PITWALL_URL).
    pub pitwall_url: String,
    /// Root of run outputs (PLATFORM_OUTPUTS_DIR), read by the Lab and World adapters.
    pub outputs_dir: PathBuf,
    /// Optional W8 runs API base URL (PLATFORM_LAB_RUNS_API_URL).
    pub lab_runs_api_url: Option<String>,
    /// Repository directory holding `world/` (PLATFORM_WORLD_DIR).
    pub world_dir: PathBuf,
    /// Node binary, by name on PATH or by path (PLATFORM_NODE_BIN).
    pub node_bin: String,
    /// A World race manifest counts as recent when it was written this many days ago or later (PLATFORM_WORLD_RECENT_DAYS).
    pub world_recent_days: u64,
    /// PLATFORM_HPC_MODE=local turns the HPC adapter on.
    pub hpc_mode: HpcMode,
    /// Account whose jobs `squeue -u` lists (PLATFORM_HPC_USER).
    pub hpc_user: Option<String>,
}

fn var(name: &str) -> Option<String> {
    std::env::var(name)
        .ok()
        .map(|value| value.trim().to_owned())
        .filter(|value| !value.is_empty())
}

impl AdapterConfig {
    pub fn from_env() -> Self {
        Self {
            pitwall_url: var("PLATFORM_PITWALL_URL").unwrap_or_else(|| DEFAULT_PITWALL_URL.to_owned()),
            outputs_dir: var("PLATFORM_OUTPUTS_DIR")
                .map(PathBuf::from)
                .unwrap_or_else(|| PathBuf::from(DEFAULT_OUTPUTS_DIR)),
            lab_runs_api_url: var("PLATFORM_LAB_RUNS_API_URL"),
            world_dir: var("PLATFORM_WORLD_DIR")
                .map(PathBuf::from)
                .unwrap_or_else(|| PathBuf::from(DEFAULT_WORLD_DIR)),
            node_bin: var("PLATFORM_NODE_BIN").unwrap_or_else(|| DEFAULT_NODE_BIN.to_owned()),
            world_recent_days: var("PLATFORM_WORLD_RECENT_DAYS")
                .and_then(|value| value.parse().ok())
                .unwrap_or(DEFAULT_WORLD_RECENT_DAYS),
            hpc_mode: if var("PLATFORM_HPC_MODE").as_deref() == Some("local") {
                HpcMode::Local
            } else {
                HpcMode::Off
            },
            hpc_user: var("PLATFORM_HPC_USER"),
        }
    }

    /// Every target absent or unreachable: a closed local port, missing directories, HPC off.
    /// Used by tests so the host's own files and services never count as connected.
    pub fn unreachable() -> Self {
        Self {
            pitwall_url: format!("http://127.0.0.1:{}", closed_local_port()),
            outputs_dir: PathBuf::from("/nonexistent-parc-ferme-outputs"),
            lab_runs_api_url: None,
            world_dir: PathBuf::from("/nonexistent-parc-ferme-world"),
            node_bin: "/nonexistent-parc-ferme-node/node".to_owned(),
            world_recent_days: DEFAULT_WORLD_RECENT_DAYS,
            hpc_mode: HpcMode::Off,
            hpc_user: None,
        }
    }
}

/// A local port with nothing listening on it: bind to port 0, note the port, and release it.
pub fn closed_local_port() -> u16 {
    let listener = TcpListener::bind("127.0.0.1:0").expect("bind an ephemeral local port");
    let port = listener.local_addr().expect("local addr").port();
    drop(listener);
    port
}
