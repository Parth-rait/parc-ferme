"""Track A's publication bundle (PLAN_TRACK_A.md A7, D50; docs/LLD.md section 12).

Synthetic races only (tests/synth.py, which never imports the code checked here). No network, no
model, no real data.

The leak tests: every published race row carries `visible_from_lap`, the first cut at which the
store shows it, and the bundle's ex_ante view at cut N (rows with visible_from_lap <= N) must equal
`RaceStore.table(name, Cut(N))` at every cut, and must not change when every row after cut N is
scrambled. A mutation that publishes rows one cut early is caught. The same holds for the
manifest: scrambling after a cut changes nothing it presents as ex_ante (every block outside its
own `manifest_modes` ex_post and integrity lists), and an unlabelled copy of the cut moments is
caught.
"""

from __future__ import annotations

import ast
import hashlib
import json
import re
import shutil
import socket
from datetime import date
from pathlib import Path

import pandas as pd
import pytest
import yaml

import synth
from parc.core import Cut
from parc.data.store import RaceStore
from parc.publication import (
    BundleCorrupt,
    CutLeak,
    PublicationExists,
    SeasonRefused,
    build_bundle,
    manifest_hash,
    verify_bundle,
)

RACE = "2023_fixture"
HOLDOUT_RACE = "2025_fixture"
COMMIT = "0123456789abcdef0123456789abcdef01234567"
WHEN = "2026-12-04T12:00:00Z"
TABLES = {"laps", "car_data_clean", "quality_counts", "race_control", "track_outline", "positions"}
ADDED = ["event_id", "session_id", "lap_id", "visible_from_lap", "pit_lane_s_visible_from_lap"]
SRC = Path(__file__).resolve().parents[2] / "src" / "parc" / "publication"


def _race(root: Path, year: int, **opts):
    race = synth.synthetic_race(
        root / f"{year}_fixture", year=year, race_date=date(year, 6, 11), n_teams=3, **opts
    )
    # synth writes no quality_counts (only parc.data.clean makes it): a plain one per car-data lap
    cd = pd.read_parquet(race.root / "car_data_clean.parquet")
    qc = cd.groupby(["driver", "lap"], as_index=False).size().rename(columns={"size": "n_raw"})
    pd.DataFrame(
        {
            "driver": qc["driver"],
            "lap": qc["lap"].astype("int64"),
            "n_samples_raw": qc["n_raw"].astype("int64"),
            "n_throttle_104": 0,
            "n_frozen": 0,
            "n_gap": 0,
            "closure_error_pct": 0.5,
        }
    ).to_parquet(race.root / "quality_counts.parquet", index=False)
    synth.finalise_manifest(race.root, race.race_id)
    return race


@pytest.fixture(scope="module")
def clean_root(tmp_path_factory) -> Path:
    root = tmp_path_factory.mktemp("clean")
    _race(root, 2023)
    _race(root, 2025)  # the holdout: present on disk, never published
    return root


def _build(clean_root: Path, out: Path, **kw) -> Path:
    kw.setdefault("producer_commit", COMMIT)
    kw.setdefault("generated_at", WHEN)
    return build_bundle(clean_root, out, **kw)


@pytest.fixture(scope="module")
def bundle(clean_root, tmp_path_factory) -> Path:
    return _build(clean_root, tmp_path_factory.mktemp("publications"))


def _manifest(bundle: Path) -> dict:
    return json.loads((bundle / "manifest.json").read_text(encoding="utf-8"))


def _table(bundle: Path, name: str, race: str = RACE) -> pd.DataFrame:
    return pd.read_parquet(bundle / "events" / race / f"{name}.parquet")


# --------------------------------------------------------------------------------------------
# Manifest fields


def test_bundle_sits_under_its_publication_id(bundle):
    m = _manifest(bundle)
    assert bundle.name == m["publication_id"] == "track-a-1.0.0"
    assert re.fullmatch(r"\d+\.\d+\.\d+", m["semver"]) and m["semver"] == "1.0.0"


def test_producer_and_source(bundle):
    m = _manifest(bundle)
    assert m["producer"]["track"] == "A"
    assert m["producer"]["package"] == "parc.publication"
    assert m["producer"]["commit"] == COMMIT
    assert m["producer"]["generated_at"] == WHEN
    assert m["source"]["network"] is None and m["source"]["network_reason"]
    assert m["source"]["origins"] == ["synthetic"]


def test_seasons_and_holdout(bundle):
    m = _manifest(bundle)
    assert m["seasons"] == [2022, 2023, 2024]
    assert m["holdout"]["season"] == 2025 and m["holdout"]["included"] is False
    assert "D48" in m["holdout"]["reason"]
    assert [e["event_id"] for e in m["events"]] == [RACE]
    assert not (bundle / "events" / HOLDOUT_RACE).exists()
    assert HOLDOUT_RACE not in json.dumps(m)


def test_typed_event_session_lap_circuit_ids(bundle, clean_root):
    m = _manifest(bundle)
    ids = m["id_types"]
    assert set(ids) == {"event_id", "session_id", "lap_id", "circuit_id", "layout_id", "driver"}
    for spec in ids.values():
        assert spec["type"] == "string" and spec["format"] and spec["example"]
    (ev,) = m["events"]
    meta = json.loads((clean_root / RACE / "meta.json").read_text(encoding="utf-8"))
    assert ev["event_id"] == RACE and ev["season"] == 2023
    assert ev["circuit_id"] == meta["circuit_key"] and ev["layout_id"] == meta["layout_id"]
    assert ev["race_date"] == meta["race_date"]
    assert ev["race_session_id"] == f"{RACE}/Race"
    assert ev["race_session_id"] in ev["session_ids"]
    assert all(s.startswith(f"{RACE}/") for s in ev["session_ids"])
    assert ev["total_laps"] == RaceStore(clean_root / RACE).total_laps
    laps = _table(bundle, "laps")
    assert (laps["event_id"] == RACE).all() and (laps["session_id"] == ev["race_session_id"]).all()
    want = [f"{RACE}/Race/{d}/{n}" for d, n in zip(laps["driver"], laps["lap"], strict=True)]
    assert laps["lap_id"].tolist() == want
    assert laps["lap_id"].is_unique


def test_session_manifest_and_quality_report(bundle, clean_root):
    m = _manifest(bundle)
    (ev,) = m["events"]
    elig = json.loads((clean_root / RACE / "eligibility.json").read_text(encoding="utf-8"))
    assert ev["eligibility"] == elig["race"] == "ok"
    assert set(ev["sessions"]) == set(elig["sessions"])
    clean_manifest = json.loads((clean_root / RACE / "manifest.json").read_text(encoding="utf-8"))
    assert ev["clean_manifest"] == clean_manifest
    q = m["quality_report"]
    assert set(q["races"]) == {RACE}
    assert q["races"][RACE]["eligibility"] == "ok"
    assert q["metrics"] and {r["race_id"] for r in q["metrics"]} == {RACE}
    assert {"throttle_104_pct", "frozen_span_pct", "gap_gt_1s_pct", "alert"} <= set(q["metrics"][0])
    assert q["params"]["trace_unusable_share"] > 0


def test_cut_and_knowledge_mode_definitions(bundle):
    m = _manifest(bundle)
    cut = m["cut"]
    assert set(cut["schema"]["properties"]) == {"race_id", "lap"}
    assert "leader" in cut["definition"] and "lap_end_s" in cut["definition"]
    assert set(m["knowledge_modes"]) == {"ex_ante", "ex_post"}
    assert "visible_from_lap" in m["knowledge_modes"]["ex_ante"]
    for name, t in m["tables"].items():
        assert t["knowledge_mode"] in ("ex_ante", "ex_post"), name
        assert t["ex_ante_view"], name


def test_tables_provenance_uncertainty_and_labels(bundle):
    m = _manifest(bundle)
    assert set(m["tables"]) == TABLES
    for name, t in m["tables"].items():
        assert t["provenance"]["clean_table"] == f"{name}.parquet"
        assert t["provenance"]["producer"] == "parc.publication.build_bundle"
        assert t["uncertainty"], name
        df = _table(bundle, name)
        assert set(t["columns"]) == set(df.columns), name
        for col, label in t["columns"].items():
            assert label["evidence"] in ("MEASURED", "INFERRED", "MODELLED", "CITED", "ASSUMED")
            if label["evidence"] != "MEASURED":
                assert label["caveat"], (name, col)
    laps = m["tables"]["laps"]["columns"]
    assert laps["lap_time_s"]["evidence"] == "MEASURED"
    assert laps["s1_s"]["evidence"] == "MEASURED"
    assert laps["tyre_age"]["evidence"] == "MODELLED"
    assert laps["position"]["evidence"] == "INFERRED"
    assert laps["visible_from_lap"]["evidence"] == "INFERRED"
    assert m["tables"]["car_data_clean"]["columns"]["speed_kmh"]["evidence"] == "MEASURED"
    assert m["tables"]["car_data_clean"]["columns"]["distance_m"]["evidence"] == "INFERRED"
    assert "fuel" in m["not_published"]


def test_the_outline_height_column_is_labelled_like_x_and_y(bundle):
    cols = _manifest(bundle)["tables"]["track_outline"]["columns"]
    outline = _table(bundle, "track_outline")
    assert {"x_m", "y_m", "z_m"} <= set(outline.columns)
    assert set(cols) == set(outline.columns)
    assert cols["z_m"]["evidence"] == cols["x_m"]["evidence"] == cols["y_m"]["evidence"]
    assert cols["z_m"]["caveat"]
    assert "positions" in cols["z_m"]["caveat"]


def test_explicit_nulls_with_reasons(bundle):
    m = _manifest(bundle)
    for key in ("split_hash", "calibration_circuit_ids", "comparison_circuit_ids"):
        assert key in m and m[key] is None
    assert "split" in m["split_hash_reason"]
    assert "deployment_estimates" in m and m["deployment_estimates"] is None
    assert "D39" in m["deployment_estimates_reason"]


def test_positions_included_under_the_configured_limit(bundle, clean_root):
    m = _manifest(bundle)
    p = m["positions"]
    limit = yaml.safe_load(
        (Path(__file__).resolve().parents[2] / "config" / "publication.yaml").read_text("utf-8")
    )["positions_max_bytes"]
    assert p["limit_bytes"] == limit
    assert p["measured_bytes"] == (clean_root / RACE / "positions.parquet").stat().st_size
    assert p["included"] is True and p["reason"] is None


def test_positions_left_out_over_the_limit(clean_root, tmp_path):
    cfg = tmp_path / "publication.yaml"
    cfg.write_text(
        'version: "1.0.0"\nseasons: [2022, 2023, 2024]\npositions_max_bytes: 1\n', "utf-8"
    )
    out = _build(clean_root, tmp_path / "pubs", config_path=cfg)
    m = _manifest(out)
    assert m["positions"]["included"] is False
    assert m["positions"]["measured_bytes"] > 1 and m["positions"]["reason"]
    assert "positions" not in m["tables"]
    assert not (out / "events" / RACE / "positions.parquet").exists()
    verify_bundle(out)


# --------------------------------------------------------------------------------------------
# Hashes


def test_manifest_hash_and_file_hashes(bundle):
    m = _manifest(bundle)
    body = {k: v for k, v in m.items() if k != "manifest_sha256"}
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    assert m["manifest_sha256"] == hashlib.sha256(canonical.encode()).hexdigest()
    assert manifest_hash(m) == m["manifest_sha256"]
    on_disk = {
        p.relative_to(bundle).as_posix()
        for p in bundle.rglob("*")
        if p.is_file() and p.name != "manifest.json"
    }
    assert set(m["files"]) == on_disk
    for rel, digest in m["files"].items():
        assert hashlib.sha256((bundle / rel).read_bytes()).hexdigest() == digest
    for name in m["tables"]:
        mine = sorted((r, h) for r, h in m["files"].items() if r.endswith(f"/{name}.parquet"))
        assert mine
        joined = "\n".join(f"{r} {h}" for r, h in mine)
        assert m["table_hashes"][name] == hashlib.sha256(joined.encode()).hexdigest()
    verify_bundle(bundle)


def test_verify_bundle_catches_tampering(bundle, tmp_path):
    copy = tmp_path / bundle.name
    shutil.copytree(bundle, copy)
    path = copy / "events" / RACE / "laps.parquet"
    path.write_bytes(path.read_bytes() + b"\0")
    with pytest.raises(BundleCorrupt, match="laps.parquet"):
        verify_bundle(copy)

    shutil.rmtree(copy)
    shutil.copytree(bundle, copy)
    m = _manifest(copy)
    m["semver"] = "9.9.9"
    (copy / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
    with pytest.raises(BundleCorrupt, match="manifest"):
        verify_bundle(copy)


def test_verify_bundle_checks_the_folder_name(bundle, tmp_path):
    copy = tmp_path / "track-a-9.9.9"
    shutil.copytree(bundle, copy)
    with pytest.raises(BundleCorrupt, match="publication_id"):
        verify_bundle(copy)


def test_a_quarantined_race_is_never_published(clean_root, tmp_path):
    from parc.data.coverage import QUARANTINE_FILE

    root = tmp_path / "clean"
    shutil.copytree(clean_root / RACE, root / RACE)
    (root / RACE / QUARANTINE_FILE).write_text('{"reason": "leak check failed"}', "utf-8")
    with pytest.raises(ValueError, match="no eligible clean race"):
        _build(root, tmp_path / "pubs")
    assert not (tmp_path / "pubs" / "track-a-1.0.0").exists()


def test_clean_files_must_match_their_manifest(clean_root, tmp_path):
    root = tmp_path / "clean"
    shutil.copytree(clean_root / RACE, root / RACE)
    p = root / RACE / "laps.parquet"
    p.write_bytes(p.read_bytes() + b"\0")
    with pytest.raises(ValueError, match="laps.parquet"):
        _build(root, tmp_path / "pubs")
    assert not (tmp_path / "pubs" / "track-a-1.0.0").exists()


# --------------------------------------------------------------------------------------------
# Seasons, immutability, no network


@pytest.mark.parametrize("seasons", [(2025,), (2024, 2025), (2026,), (2021,)])
def test_seasons_outside_2022_to_2024_are_refused(clean_root, tmp_path, seasons):
    with pytest.raises(SeasonRefused):
        _build(clean_root, tmp_path / "pubs", seasons=seasons)
    assert not (tmp_path / "pubs").exists() or not any((tmp_path / "pubs").iterdir())


def test_holdout_in_the_config_is_refused(clean_root, tmp_path):
    cfg = tmp_path / "publication.yaml"
    cfg.write_text('version: "1.0.0"\nseasons: [2024, 2025]\npositions_max_bytes: 1\n', "utf-8")
    with pytest.raises(SeasonRefused, match="D48"):
        _build(clean_root, tmp_path / "pubs", config_path=cfg)


def test_an_existing_publication_is_never_overwritten(clean_root, tmp_path):
    out = tmp_path / "pubs"
    first = _build(clean_root, out)
    before = {p: p.read_bytes() for p in first.rglob("*") if p.is_file()}
    with pytest.raises(PublicationExists):
        _build(clean_root, out, generated_at="2026-12-05T00:00:00Z")
    assert {p: p.read_bytes() for p in first.rglob("*") if p.is_file()} == before
    second = _build(clean_root, out, version="1.1.0")
    assert second.name == "track-a-1.1.0" and second != first
    assert _manifest(second)["semver"] == "1.1.0"


def test_bad_version_is_refused(clean_root, tmp_path):
    with pytest.raises(ValueError, match="semantic"):
        _build(clean_root, tmp_path / "pubs", version="v1")


def test_build_never_opens_a_socket(clean_root, tmp_path, monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("build_bundle opened a network connection")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    _build(clean_root, tmp_path / "pubs")


def test_publication_imports_only_core_and_data():
    for path in SRC.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                names = [node.module]
            for name in names:
                if name.split(".")[0] == "parc":
                    assert name.split(".")[1] in ("core", "data", "publication"), (path, name)


# --------------------------------------------------------------------------------------------
# Leak tests


def _ex_ante(df: pd.DataFrame, n: int) -> pd.DataFrame:
    """The bundle's ex_ante view at cut n, in the clean table's columns."""
    vf = df["visible_from_lap"]
    out = df[vf.notna() & (vf <= n)].copy()
    if "pit_lane_s_visible_from_lap" in out:
        pv = out["pit_lane_s_visible_from_lap"]
        out["pit_lane_s"] = out["pit_lane_s"].where(pv.notna() & (pv <= n))
    return out.drop(columns=[c for c in ADDED if c in out]).reset_index(drop=True)


def _assert_slices_match_store(bundle: Path, clean_race: Path) -> None:
    store = RaceStore(clean_race)
    for name in TABLES:
        df = _table(bundle, name, store.race_id)
        for n in range(store.total_laps + 1):
            want = store.table(name, Cut(race_id=store.race_id, lap=n))
            pd.testing.assert_frame_equal(_ex_ante(df, n), want, obj=f"{name} at cut {n}")


def test_ex_ante_view_equals_the_store_at_every_cut(bundle, clean_root):
    _assert_slices_match_store(bundle, clean_root / RACE)


def test_every_race_row_is_cut_scoped(bundle):
    for name in TABLES:
        df = _table(bundle, name)
        assert "visible_from_lap" in df.columns, name
        assert df["visible_from_lap"].notna().any(), name
    outline = _table(bundle, "track_outline")
    assert (outline["visible_from_lap"] == 1).all()


def _scrambled(clean_root: Path, tmp_path: Path, cut: int) -> Path:
    scrambled = tmp_path / "clean"
    synth.scramble_after(clean_root / RACE, cut, scrambled / RACE, seed=7)
    synth.finalise_manifest(scrambled / RACE, RACE)
    return scrambled


@pytest.mark.parametrize("cut", [1, 5, 9])
def test_rows_after_the_cut_never_reach_the_ex_ante_view(bundle, clean_root, tmp_path, cut):
    other = _build(_scrambled(clean_root, tmp_path, cut), tmp_path / "pubs")
    changed = False
    for name in TABLES:
        a, b = _table(bundle, name), _table(other, name)
        pd.testing.assert_frame_equal(_ex_ante(b, cut), _ex_ante(a, cut), obj=f"{name}@{cut}")
        changed |= not a.equals(b)
    assert changed, "the scramble changed nothing, so the test would be vacuous"


def _drop(m: dict, path: str) -> None:
    if path.startswith("events[]."):
        for ev in m["events"]:
            ev.pop(path.removeprefix("events[]."), None)
    else:
        m.pop(path, None)


def _manifest_ex_ante(m: dict) -> dict:
    """The manifest less every block it itself labels ex_post or integrity: what it presents as
    known at any cut."""
    m = json.loads(json.dumps(m))
    modes = m["manifest_modes"]
    for path in [*modes["ex_post"], *modes["integrity"]]:
        _drop(m, path)
    return m


def test_manifest_hindsight_is_labelled_ex_post(bundle):
    m = _manifest(bundle)
    modes = m["manifest_modes"]
    assert {"events[].ex_post", "quality_report"} <= set(modes["ex_post"])
    assert modes["ex_ante"] and modes["integrity"]
    (ev,) = m["events"]
    assert "cut_moments_s" not in ev and "raw_quality" not in ev
    assert ev["ex_post"]["knowledge_mode"] == "ex_post" and ev["ex_post"]["reason"]
    assert set(ev["ex_post"]["cut_moments_s"]) == {str(n) for n in range(1, ev["total_laps"] + 1)}
    assert "raw_quality" in ev["ex_post"]
    assert m["quality_report"]["knowledge_mode"] == "ex_post"
    assert m["quality_report"]["reason"]


@pytest.mark.parametrize("cut", [1, 5, 9])
def test_scrambling_after_the_cut_leaves_the_manifest_ex_ante_part_alone(
    bundle, clean_root, tmp_path, cut
):
    other = _build(_scrambled(clean_root, tmp_path, cut), tmp_path / "pubs")
    a, b = _manifest(bundle), _manifest(other)
    assert _manifest_ex_ante(b) == _manifest_ex_ante(a)
    assert a["events"][0]["ex_post"] != b["events"][0]["ex_post"] or (
        a["quality_report"] != b["quality_report"]
    ), "the scramble changed no ex_post block, so the test would be vacuous"


def test_the_manifest_leak_test_bites_on_unlabelled_cut_moments(clean_root, tmp_path, monkeypatch):
    import parc.publication.bundle as mod

    honest = mod._event

    def unlabelled(*a, **k):
        ev = honest(*a, **k)
        ev["cut_moments_s"] = ev["ex_post"]["cut_moments_s"]
        return ev

    monkeypatch.setattr(mod, "_event", unlabelled)
    a = _manifest(_build(clean_root, tmp_path / "a"))
    b = _manifest(_build(_scrambled(clean_root, tmp_path, 5), tmp_path / "b"))
    assert _manifest_ex_ante(a) != _manifest_ex_ante(b)


def test_the_leak_test_bites_on_rows_published_one_cut_early(clean_root, tmp_path, monkeypatch):
    import parc.publication.bundle as mod

    honest = mod._visible_from

    def early(times, moments):
        return honest(times, moments) - 1

    monkeypatch.setattr(mod, "_visible_from", early)
    leaky = _build(clean_root, tmp_path / "pubs")
    with pytest.raises(AssertionError):
        _assert_slices_match_store(leaky, clean_root / RACE)


def test_scrambled_before_cut_one_the_outline_is_refused(clean_root, tmp_path):
    """Scrambled after cut 0, the outline (shown from cut 1) and every position sample are
    permuted, so the outline is no longer a set of samples from lap 1: the build refuses it."""
    with pytest.raises(CutLeak, match="track_outline"):
        _build(_scrambled(clean_root, tmp_path, 0), tmp_path / "pubs")
    assert not (tmp_path / "pubs" / "track-a-1.0.0").exists()


def test_an_outline_from_after_cut_one_is_refused(clean_root, tmp_path):
    root = tmp_path / "clean"
    shutil.copytree(clean_root / RACE, root / RACE)
    laps = pd.read_parquet(root / RACE / "laps.parquet")
    leader = laps[laps["lap"] == 1].sort_values("lap_end_s")["driver"].iloc[0]
    pos = pd.read_parquet(root / RACE / "positions.parquet")
    lap2 = pos[(pos["driver"] == leader) & (pos["lap"] == 2)][["x_m", "y_m"]]
    lap2.reset_index(drop=True).to_parquet(root / RACE / "track_outline.parquet", index=False)
    synth.finalise_manifest(root / RACE, RACE)
    with pytest.raises(CutLeak, match="track_outline"):
        _build(root, tmp_path / "pubs")
    assert not (tmp_path / "pubs" / "track-a-1.0.0").exists()
