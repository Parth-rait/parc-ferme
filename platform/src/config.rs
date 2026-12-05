//! Runtime configuration from environment variables.
use std::path::PathBuf;

use crate::adapters::AdapterConfig;

pub const DEFAULT_DATABASE_PATH: &str = "data/platform.sqlite";
pub const DEFAULT_BIND_ADDR: &str = "127.0.0.1:8080";

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Config {
    pub database_path: PathBuf,
    pub bind_addr: String,
    pub adapters: AdapterConfig,
}

impl Config {
    pub fn from_env() -> Self {
        Self {
            database_path: std::env::var_os("PLATFORM_DATABASE_PATH")
                .map(PathBuf::from)
                .unwrap_or_else(|| PathBuf::from(DEFAULT_DATABASE_PATH)),
            bind_addr: std::env::var("PLATFORM_BIND_ADDR")
                .unwrap_or_else(|_| DEFAULT_BIND_ADDR.to_owned()),
            adapters: AdapterConfig::from_env(),
        }
    }
}
