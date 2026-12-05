use std::path::{Path, PathBuf};
use std::process::ExitCode;

use parc_ferme_platform::adapters;
use parc_ferme_platform::application::seed;
use parc_ferme_platform::config::Config;
use parc_ferme_platform::http::routes::build_router;
use parc_ferme_platform::persistence::{repositories::Store, sqlite};

const USAGE: &str = "usage:\n  platform serve\n  platform seed --fixtures <dir> [--db <path>]";

#[tokio::main]
async fn main() -> ExitCode {
    tracing_subscriber::fmt().with_writer(std::io::stderr).init();
    match run().await {
        Ok(()) => ExitCode::SUCCESS,
        Err(err) => {
            eprintln!("platform: {err}");
            ExitCode::FAILURE
        }
    }
}

async fn run() -> Result<(), Box<dyn std::error::Error>> {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let config = Config::from_env();
    match args.first().map(String::as_str) {
        None | Some("serve") => serve(&config).await,
        Some("seed") => seed_command(&args, &config).await,
        Some(_) => Err(USAGE.into()),
    }
}

async fn serve(config: &Config) -> Result<(), Box<dyn std::error::Error>> {
    let pool = sqlite::open(&config.database_path).await?;
    let adapters = adapters::registry(&config.adapters)?;
    let app = build_router(Store::new(pool), adapters);
    let listener = tokio::net::TcpListener::bind(config.bind_addr.as_str()).await?;
    tracing::info!(address = %config.bind_addr, "platform API listening");
    axum::serve(listener, app)
        .with_graceful_shutdown(async {
            let _ = tokio::signal::ctrl_c().await;
        })
        .await?;
    Ok(())
}

async fn seed_command(args: &[String], config: &Config) -> Result<(), Box<dyn std::error::Error>> {
    let fixtures = flag_value(args, "--fixtures").ok_or(USAGE)?;
    let database: PathBuf = flag_value(args, "--db")
        .map(PathBuf::from)
        .unwrap_or_else(|| config.database_path.clone());
    let store = Store::new(sqlite::open(&database).await?);
    let report = seed::seed_fixtures(&store, Path::new(&fixtures)).await?;
    println!(
        "seed: {} fixture files, {} records inserted, {} already present",
        report.files,
        report.inserted.len(),
        report.already_present.len()
    );
    for id in &report.inserted {
        println!("  inserted {id}");
    }
    for id in &report.already_present {
        println!("  present  {id}");
    }
    Ok(())
}

fn flag_value(args: &[String], flag: &str) -> Option<String> {
    args.iter()
        .position(|a| a.as_str() == flag)
        .and_then(|i| args.get(i + 1))
        .cloned()
}
