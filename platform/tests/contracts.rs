mod common;

use parc_ferme_platform::domain::runs::RunManifest;

#[test]
fn every_run_manifest_fixture_is_valid_v1() {
    for name in [
        "run_manifest_lab_w5_monza_infeasible.json",
        "run_manifest_lab_rl_pit_2026-12-04_long.json",
        "run_manifest_world_w6_catalunya.json",
    ] {
        let value = common::read_fixture(name);
        let manifest: RunManifest = serde_json::from_value(value).unwrap_or_else(|e| panic!("{name}: {e}"));
        manifest.validate().unwrap_or_else(|e| panic!("{name}: {e}"));
    }
}

#[test]
fn lab_rl_fixture_keeps_its_kind_and_unknown_assessment() {
    let value = common::read_fixture("run_manifest_lab_rl_pit_2026-12-04_long.json");
    let manifest: RunManifest = serde_json::from_value(value).unwrap();
    assert_eq!(serde_json::to_value(manifest.kind).unwrap(), "lab_rl");
    assert_eq!(serde_json::to_value(manifest.status.assessment).unwrap(), "UNKNOWN");
}
