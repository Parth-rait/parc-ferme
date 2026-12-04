"""The immutable, versioned publication bundle Track B's bridge reads (docs/LLD.md section 12).

`build_bundle(clean_root, out)` reads the clean tables of `data/clean/<race_id>/` (parc.data) for
the seasons of `config/publication.yaml` and writes `out/<publication_id>/`:

    manifest.json                        everything below, hashed
    events/<event_id>/<table>.parquet    laps, car_data_clean, quality_counts, race_control,
                                         track_outline, and positions when under the size limit

It reads files on disk only: no network, no FastF1, no model. Seasons are 2022 to 2024; 2025 is the
holdout (D48) and anything else is refused. A publication id is never overwritten: a changed bundle
needs a new semantic version (TRACK_B_REQUIREMENTS decision 5).

Cut scoping (invariant 3). Every published race row carries `visible_from_lap`: the first cut from
which the store (`parc.data.store.RaceStore`) shows it, by the store's own time rule (a row is shown
at cut N when its time is at or before the moment the leader completed lap N). The ex_ante view at
cut N is the rows with `visible_from_lap <= N` (in `laps`, `pit_lane_s` also needs
`pit_lane_s_visible_from_lap <= N`); the whole table is the ex_post view (invariant 4).
`visible_from_lap` is the first cut from which a row stays shown at every later cut, so where the
leader's lap ends do not increase with the lap number it is later than the store's first showing,
never earlier. A null means the row is never shown at any cut (for example a lapped car's last lap,
which ends after the leader's finish). The track outline (the leader's lap 1) is checked against
the position samples at cut 1 before it is published, and a bundle with an outline from later is
refused (CutLeak).

The manifest says the knowledge mode of its own blocks in `manifest_modes`: hindsight about the
whole race (each event's `ex_post` block, with the cut moment of every lap and the raw feed's
quality, and the whole-race `quality_report`) is labelled `ex_post`; hashes and sizes are
`integrity`; whole-race gates the store gives at every cut are `race_level`; everything else is
the same whatever happens after any cut. A race folder marked quarantined by the coverage run
(it failed its leak check) is never published.

Two fields are explicit nulls with a reason: the calibration and comparison split hash (Track A has
no split) and the deployment estimates (D39).
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import shutil
import subprocess
from dataclasses import asdict
from datetime import UTC, datetime
from importlib import metadata
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import yaml
from pydantic import BaseModel, ConfigDict, model_validator

from parc.core import Cut, Evidence, Mode
from parc.data.coverage import QUARANTINE_FILE
from parc.data.quality import quality_report

REPO = Path(__file__).resolve().parents[3]
DEFAULT_CONFIG = REPO / "config" / "publication.yaml"
SCHEMA = "parc.publication/1"
ALLOWED_SEASONS = (2022, 2023, 2024)
HOLDOUT_SEASON = 2025
PREFIX = "track-a-"
SEMVER = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")
MANIFEST = "manifest.json"
EVENTS = "events"

# Clean tables in the bundle, in the order they are written (TRACK_B_REQUIREMENTS decision 6, plus
# quality_counts, the per-lap uncertainty of the lap traces).
TABLES = ("laps", "car_data_clean", "quality_counts", "race_control", "track_outline", "positions")
OUTLINE = "track_outline"
POSITIONS = "positions"
CLEAN_JSON = ("eligibility.json", "meta.json")


class PublicationExists(FileExistsError):
    """The publication id is already published; a changed bundle needs a new version."""


class SeasonRefused(ValueError):
    """A season outside 2022 to 2024 was asked for (2025 is the holdout, D48)."""


class CutLeak(ValueError):
    """A cut-scoped artefact holds a row from after its cut."""


class BundleCorrupt(ValueError):
    """A published bundle does not match its manifest."""


# --------------------------------------------------------------------------------------------
# Labels


class ColumnLabel(BaseModel):
    """The evidence label of one published column. As for a Figure, an estimate needs a caveat."""

    model_config = ConfigDict(frozen=True)

    evidence: Evidence
    caveat: str | None = None

    @model_validator(mode="after")
    def _caveat_for_estimates(self) -> ColumnLabel:
        if self.evidence != "MEASURED" and not (self.caveat and self.caveat.strip()):
            raise ValueError(f"a {self.evidence} column needs a non-empty caveat")
        return self


def _m(caveat: str | None = None) -> ColumnLabel:
    return ColumnLabel(evidence="MEASURED", caveat=caveat)


def _i(caveat: str) -> ColumnLabel:
    return ColumnLabel(evidence="INFERRED", caveat=caveat)


_VISIBLE = _i(
    "computed by the publisher from the race's lap-end times under the store's cut rule: the "
    "first cut from which the row is shown at every later cut; null when never shown"
)
_ADDED = {"event_id": _m(), "session_id": _m(), "visible_from_lap": _VISIBLE}
_LAP_OF_SAMPLE = _i("one more than the car's laps that had ended before the sample")
_ORDER = _i(
    "from the order in which cars completed the same lap number and the differences of their "
    "lap-end times, not the official timing tower"
)

LABELS: dict[str, dict[str, ColumnLabel]] = {
    "laps": {
        "driver": _m(),
        "lap": _m(),
        "lap_time_s": _m(),
        "s1_s": _m("blank on race lap 1, which starts from the grid"),
        "s2_s": _m(),
        "s3_s": _m(),
        "speed_i1": _m(),
        "speed_i2": _m(),
        "speed_fl": _m(),
        "speed_st": _m(),
        "compound": _m(),
        "tyre_age": ColumnLabel(
            evidence="MODELLED",
            caveat=(
                "FastF1's TyreLife: laps on the set counted by FastF1 from the stint data, not a "
                "measured wear or condition"
            ),
        ),
        "fresh_tyre": _m(),
        "stint": _i("FastF1's stint number; a missing value is carried forward, never back"),
        "pit_in": _i(
            "the feed's pit entry, except an entry on a lap ending once the leader had finished "
            "(the in-lap after the flag), which is not a stop"
        ),
        "pit_out": _m(),
        "pit_lane_s": _m("pit exit minus pit entry; an event of the out-lap, see its visibility"),
        "position": _ORDER,
        "gap_ahead_s": _ORDER,
        "gap_leader_s": _ORDER,
        "track_status": _i(
            "one code per lap, chosen from the codes the feed listed for it, worst first "
            "(5, 4, 6, 7, 3, 2, 1)"
        ),
        "is_accurate": _i("FastF1's IsAccurate flag, its own judgement of the lap's timing"),
        "lap_end_s": _m(),
        **_ADDED,
        "lap_id": _m(),
        "pit_lane_s_visible_from_lap": _i(
            "the first cut at which pit_lane_s is known: when the out-lap has ended too"
        ),
    },
    "car_data_clean": {
        "driver": _m(),
        "lap": _i("the lap whose start and end times bracket the sample"),
        "t_lap_s": _m("sample time less the lap's start time"),
        "speed_kmh": _m(),
        "rpm": _m(),
        "gear": _m(),
        "throttle": _m("the feed's fault value 104 is blank"),
        "brake": _m(),
        "drs": _m(),
        "distance_m": _i(
            "integrated from speed, placed with the sector times and rescaled to the official "
            "lap length; the closure error per lap is in quality_counts"
        ),
        "frozen": _i(
            "always false: samples in a frozen span (unchanged speed and RPM) are dropped"
        ),
        "zone": _i(
            "the zone the distance falls in; zone bounds from config, circuit data or sectors"
        ),
        **_ADDED,
    },
    "quality_counts": {
        "driver": _m(),
        "lap": _m(),
        "n_samples_raw": _m(),
        "n_throttle_104": _m(),
        "n_frozen": _i("samples in a run of unchanged speed and RPM, by the clean rule"),
        "n_gap": _i(
            "samples estimated lost across gaps over one second, from the lap's median step"
        ),
        "closure_error_pct": _i(
            "integrated lap distance against the official length before rescaling"
        ),
        **_ADDED,
    },
    "race_control": {
        "time_s": _i(
            "the message's wall-clock time less the session's time zero, placed from the lap-1 "
            "start dates"
        ),
        "lap": _i("the leader's lap in progress at the message time"),
        "category": _m(),
        "message": _m(),
        "flag": _m(),
        "scope": _m(),
        "sector": _m(),
        "racing_number": _m(),
        **_ADDED,
    },
    "positions": {
        "driver": _m(),
        "lap": _LAP_OF_SAMPLE,
        "session_time_s": _m(),
        "x_m": _m("FastF1 position data, tenths of a metre to metres, turned by the map rotation"),
        "y_m": _m("FastF1 position data, tenths of a metre to metres, turned by the map rotation"),
        "z_m": _m("FastF1 position data, tenths of a metre to metres"),
        **_ADDED,
    },
    "track_outline": {
        "x_m": _m("the leader's lap-1 position samples; see positions"),
        "y_m": _m("the leader's lap-1 position samples; see positions"),
        "z_m": _m("the leader's lap-1 position samples (height); see positions"),
        **_ADDED,
    },
}


class TableSpec(BaseModel):
    model_config = ConfigDict(frozen=True)

    description: str
    knowledge_mode: Mode
    ex_ante_view: str
    uncertainty: str


_ROWS_VIEW = "rows with visible_from_lap <= N"
SPECS: dict[str, TableSpec] = {
    "laps": TableSpec(
        description="Race laps, one row per driver and lap (the lap-level race record).",
        knowledge_mode="ex_post",
        ex_ante_view=_ROWS_VIEW + ", with pit_lane_s blank unless pit_lane_s_visible_from_lap <= N",
        uncertainty=(
            "Timing as FastF1 publishes it, in milliseconds; laps the feed did not time are blank "
            "and nothing is interpolated. tyre_age is modelled; position and gaps are derived from "
            "lap-end times."
        ),
    ),
    "car_data_clean": TableSpec(
        description="Race lap traces: car telemetry per driver and lap, cleaned, with distance.",
        knowledge_mode="ex_post",
        ex_ante_view=_ROWS_VIEW + " (the driver's lap row is shown)",
        uncertainty=(
            "Samples lost to gaps or frozen spans are absent, not interpolated; distance is "
            "integrated and rescaled, with its per-lap closure error and the counts of dropped "
            "samples in quality_counts and the quality report."
        ),
    ),
    "quality_counts": TableSpec(
        description="Per driver-lap sample counts behind the lap traces (their uncertainty).",
        knowledge_mode="ex_post",
        ex_ante_view=_ROWS_VIEW + " (the driver's lap row is shown)",
        uncertainty="Counts from the clean rules; n_gap is an estimate from the sample interval.",
    ),
    "race_control": TableSpec(
        description="Race-control messages: flags, safety cars and similar events.",
        knowledge_mode="ex_post",
        ex_ante_view=_ROWS_VIEW,
        uncertainty="Message times are placed through the session's time zero (see time_s).",
    ),
    "positions": TableSpec(
        description="Car positions over time from the race start to the leader's finish.",
        knowledge_mode="ex_post",
        ex_ante_view=_ROWS_VIEW,
        uncertainty=(
            "The source does not state a position accuracy; samples without a fix are dropped "
            "and nothing is interpolated."
        ),
    ),
    "track_outline": TableSpec(
        description="Track outline: the leader's own lap-1 position samples, in metres.",
        knowledge_mode="ex_ante",
        ex_ante_view="every row from cut 1 (visible_from_lap is 1); nothing at cut 0",
        uncertainty=(
            "One lap of position samples, not a surveyed centre line; the source does not state "
            "a position accuracy. Checked against the position samples at cut 1 when published."
        ),
    ),
}

NOT_PUBLISHED = {
    "fuel": (
        "Fuel load is not public; any fuel effect is MODELLED inside parc.strategy and is not part "
        "of this bundle."
    ),
    "tyre_temperature": "Not public.",
    "battery_and_deployment": "Not in Track A's version one (D39); see deployment_estimates.",
    "weather, results, zones, weekend_laps": "Clean tables not in the first bundle (decision 6).",
}

CUT_DEFINITION = (
    "A Cut(race_id, lap) shows the race rows that had happened by the cut moment: the session "
    "time at which the leader (the first car) completed lap `lap`, the least lap_end_s among the "
    "race's lap rows numbered `lap`. Cut 0 is before the start and shows no race row; a cut at a "
    "lap number no car timed is refused. A lap row is shown when its lap_end_s is at or before "
    "the cut moment; a position sample when its session_time_s is; a race-control message when "
    "its time_s is; a car-data or quality row when its driver's lap row is shown; the track "
    "outline from cut 1. An in-lap's pit_lane_s is shown only once the out-lap has ended."
)
KNOWLEDGE_MODES = {
    "ex_ante": (
        "What was known at a cut. At cut N a table's ex_ante view is its rows with "
        "visible_from_lap <= N (laps: pit_lane_s blank unless pit_lane_s_visible_from_lap <= N). "
        "A null visible_from_lap is never known at any cut. For every published table this "
        "equals parc.data.store.RaceStore.table(name, Cut(race_id, N)) when the leader's lap "
        "ends increase with the lap number, and is never more than it."
    ),
    "ex_post": (
        "Hindsight: every row, whatever the cut. Only for reviewing a race after it; a "
        "strategic figure from it carries the ex_post label (CLAUDE.md invariant 4)."
    ),
}
EVENT_EX_POST_REASON = (
    "Hindsight about the whole race: the cut moment of every lap (the leader's lap-end times, "
    "which show slow laps and the finish) and the raw feed's quality counts. Not for a decision "
    "at a cut; a consumer at cut N may read cut_moments_s only up to lap N."
)
QUALITY_EX_POST_REASON = (
    "Computed over the whole race's lap traces, so it holds laps after any cut. For reviewing the "
    "data after the race, never for a decision at a cut."
)
MANIFEST_MODES = {
    "ex_ante": (
        "Every manifest field not listed below (ids, dates, definitions, labels, config): it does "
        "not change with what happens in a race after any cut."
    ),
    "ex_post": ["events[].ex_post", "quality_report"],
    "race_level": [
        "events[].eligibility",
        "events[].eligibility_reasons",
        "events[].sessions",
        "events[].session_reasons",
        "events[].total_laps",
    ],
    "race_level_reason": (
        "Whole-race facts the store gives at every cut: the eligibility gate (a dry race with no "
        "red flag, judged over the whole race, so an eligible race is known to stay in scope) and "
        "the number of laps run. They carry no lap-by-lap figure; a strategic figure built on "
        "them is ex_post."
    ),
    "integrity": [
        "files",
        "table_hashes",
        "manifest_sha256",
        "events[].clean_manifest",
        "events[].clean_manifest_sha256",
        "positions",
    ],
    "integrity_reason": (
        "Hashes and sizes of whole-race files: they change when any row changes. They are for "
        "checking the bundle, not race knowledge, and are never read for a decision at a cut."
    ),
}
ID_TYPES = {
    "event_id": {
        "type": "string",
        "format": "<season>_<circuit_id>",
        "example": "<season>_<circuit key>",
    },
    "session_id": {
        "type": "string",
        "format": "<event_id>/<session name>",
        "example": "<event_id>/<session name>",
    },
    "lap_id": {
        "type": "string",
        "format": "<session_id>/<driver>/<lap>",
        "example": "<event_id>/<session>/<driver>/<lap number>",
    },
    "circuit_id": {
        "type": "string",
        "format": "circuit key of config/circuits.yaml",
        "example": "<circuit key>",
    },
    "layout_id": {
        "type": "string",
        "format": "<circuit_id>@<first season of the layout>",
        "example": "<circuit key>@<season>",
    },
    "driver": {
        "type": "string",
        "format": "three-letter driver code of the timing feed",
        "example": "<three letters>",
    },
}
SPLIT_REASON = (
    "Track A has no calibration and comparison split of circuits: it fits nothing on the lap or "
    "energy layers, so there are no frozen circuit ids and no split hash to publish."
)
DEPLOYMENT_REASON = (
    "Track A's version one has no 2026 energy or deployment estimates (D39); none are supplied."
)
HOLDOUT_REASON = (
    "2025 is the holdout (D48): it stays out of every publication until docs/FREEZE.md exists."
)


# --------------------------------------------------------------------------------------------
# Config, seasons, ids


class PublicationConfig(BaseModel):
    version: str
    seasons: list[int]
    positions_max_bytes: int


def _load_config(path: Path | None) -> PublicationConfig:
    p = Path(path) if path is not None else DEFAULT_CONFIG
    return PublicationConfig(**(yaml.safe_load(p.read_text(encoding="utf-8")) or {}))


def _check_seasons(seasons) -> list[int]:
    seasons = sorted({int(s) for s in seasons})
    if not seasons:
        raise SeasonRefused("no season asked for")
    for s in seasons:
        if s == HOLDOUT_SEASON:
            raise SeasonRefused(HOLDOUT_REASON)
        if s not in ALLOWED_SEASONS:
            raise SeasonRefused(
                f"season {s} is refused: the bundle covers {ALLOWED_SEASONS[0]} to "
                f"{ALLOWED_SEASONS[-1]} only (2025 is the holdout, D48; 2026 is out of scope)"
            )
    return seasons


def _check_version(version: str) -> str:
    if not SEMVER.match(str(version)):
        raise ValueError(f"version {version!r} is not a semantic version (MAJOR.MINOR.PATCH)")
    return str(version)


def publication_id(version: str) -> str:
    return f"{PREFIX}{_check_version(version)}"


# --------------------------------------------------------------------------------------------
# Hashing and JSON


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _jsonable(x: Any) -> Any:
    """Plain JSON values: NaN and infinities become null, numpy scalars become Python ones."""
    if isinstance(x, dict):
        return {str(k): _jsonable(v) for k, v in x.items()}
    if isinstance(x, list | tuple):
        return [_jsonable(v) for v in x]
    if isinstance(x, np.generic):
        x = x.item()
    if isinstance(x, float) and not math.isfinite(x):
        return None
    if x is pd.NA or x is pd.NaT:
        return None
    return x


def _canonical(obj: dict) -> bytes:
    return json.dumps(
        obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False
    ).encode("ascii")


def manifest_hash(manifest: dict) -> str:
    """SHA-256 of the manifest without its `manifest_sha256` field, as canonical JSON (sorted keys,
    no spaces, ASCII)."""
    return hashlib.sha256(
        _canonical({k: v for k, v in manifest.items() if k != "manifest_sha256"})
    ).hexdigest()


def _table_hashes(files: dict[str, str]) -> dict[str, str]:
    """Per table: SHA-256 of its sorted "<path> <sha256>" lines, one per race file."""
    out = {}
    for name in TABLES:
        mine = sorted((r, h) for r, h in files.items() if r.endswith(f"/{name}.parquet"))
        if mine:
            out[name] = hashlib.sha256("\n".join(f"{r} {h}" for r, h in mine).encode()).hexdigest()
    return out


def verify_bundle(bundle: Path) -> dict:
    """Check a published bundle against its manifest and return the manifest.

    Raises BundleCorrupt when the manifest hash, the publication id (against the folder name), a
    file's hash, the set of files or a table hash does not match."""
    bundle = Path(bundle)
    m = json.loads((bundle / MANIFEST).read_text(encoding="utf-8"))
    if manifest_hash(m) != m.get("manifest_sha256"):
        raise BundleCorrupt(f"{bundle / MANIFEST}: the manifest hash does not match its content")
    if m.get("publication_id") != bundle.name:
        raise BundleCorrupt(
            f"publication_id {m.get('publication_id')!r} does not match the folder {bundle.name!r}"
        )
    on_disk = {p.relative_to(bundle).as_posix() for p in bundle.rglob("*") if p.is_file()} - {
        MANIFEST
    }
    if on_disk != set(m["files"]):
        raise BundleCorrupt(f"files differ from the manifest: {sorted(on_disk ^ set(m['files']))}")
    for rel, digest in m["files"].items():
        if _sha256_file(bundle / rel) != digest:
            raise BundleCorrupt(f"{rel}: hash does not match the manifest")
    if _table_hashes(m["files"]) != m["table_hashes"]:
        raise BundleCorrupt("table hashes do not match the file hashes")
    return m


# --------------------------------------------------------------------------------------------
# Producer


def _git(*args: str) -> str | None:
    try:
        r = subprocess.run(
            ["git", *args], cwd=REPO, capture_output=True, text=True, timeout=30, check=True
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout.strip()


def _producer(commit: str | None, generated_at: str | None) -> dict:
    dirty = None
    if commit is None:
        commit = _git("rev-parse", "HEAD") or "unknown"
        status = _git("status", "--porcelain")
        dirty = None if status is None else bool(status)
    if generated_at is None:
        generated_at = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {
        "track": "A",
        "package": "parc.publication",
        "function": "parc.publication.build_bundle",
        "commit": commit,
        "working_tree_dirty": dirty,
        "generated_at": generated_at,
    }


def _version_of(dist: str) -> str | None:
    try:
        return metadata.version(dist)
    except metadata.PackageNotFoundError:
        return None


# --------------------------------------------------------------------------------------------
# Selecting and checking the clean races


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _season(race_dir: Path, meta: dict) -> int:
    if meta.get("race_date"):
        return int(str(meta["race_date"])[:4])
    return int(race_dir.name[:4])


def _check_clean_files(race_dir: Path, manifest: dict) -> None:
    """The clean files the bundle reads must match the clean manifest's hashes."""
    files = manifest.get("files", {})
    wanted = [*CLEAN_JSON, *(f"{t}.parquet" for t in TABLES)]
    for name in wanted:
        path = race_dir / name
        if not path.is_file():
            continue
        if name not in files:
            raise ValueError(f"{race_dir.name}/{name} is not in its clean manifest")
        if _sha256_file(path) != files[name]:
            raise ValueError(f"{race_dir.name}/{name} does not match its clean manifest hash")


def _select(clean_root: Path, seasons: list[int]) -> list[Path]:
    races = []
    for d in sorted(p for p in Path(clean_root).iterdir() if p.is_dir()):
        if d.name.endswith(".partial") or not (d / "manifest.json").is_file():
            continue
        if (d / QUARANTINE_FILE).exists():
            continue  # failed its leak check (parc.data.coverage): never published
        meta = _read_json(d / "meta.json")
        if _season(d, meta) not in seasons:
            continue  # the holdout and other seasons are never opened past meta.json
        if _read_json(d / "eligibility.json").get("race") != "ok":
            continue
        _check_clean_files(d, _read_json(d / "manifest.json"))
        races.append(d)
    if not races:
        raise ValueError(f"no eligible clean race of {seasons} under {clean_root}")
    return races


# --------------------------------------------------------------------------------------------
# Cut scoping


def _cut_moments(laps: pd.DataFrame) -> pd.Series:
    """The store's cut moment of each lap number 1..last: the least lap_end_s of the race lap rows
    of that number; NaN for a lap number no car timed (the store refuses that cut)."""
    total = int(laps["lap"].max())
    ends = laps.dropna(subset=["lap_end_s"]).groupby("lap")["lap_end_s"].min()
    return ends.reindex(range(1, total + 1)).astype(float)


def _visible_from(times: np.ndarray, moments: pd.Series) -> np.ndarray:
    """For each time, the first timed cut N from which it is at or before the cut moment of every
    timed cut >= N; NaN when there is none (or the time is missing). Equals the store's first
    showing when the cut moments increase with the lap number, and is never earlier."""
    t = np.asarray(times, dtype=float)
    timed = moments.dropna()
    out = np.full(len(t), np.nan)
    if timed.empty:
        return out
    cuts = timed.index.to_numpy(dtype="int64")
    floor = np.minimum.accumulate(timed.to_numpy(dtype=float)[::-1])[::-1]  # non-decreasing
    idx = np.searchsorted(floor, t, side="left")  # first cut whose floor is >= t
    ok = np.isfinite(t) & (idx < len(cuts))
    out[ok] = cuts[idx[ok]]
    return out


def _as_int(values: np.ndarray) -> pd.Series:
    return pd.Series(values, dtype="float64").astype("Int64")


def _lap_keys(df: pd.DataFrame, offset: int = 0) -> pd.MultiIndex:
    return pd.MultiIndex.from_arrays(
        [df["driver"].astype(str).to_numpy(), df["lap"].astype("int64").to_numpy() + offset]
    )


def _check_outline(outline: pd.DataFrame, positions: pd.DataFrame | None, t1: float) -> None:
    """Every outline point must be a position sample at or before the cut moment of lap 1."""
    if outline.empty:
        return
    if positions is None or not np.isfinite(t1):
        raise CutLeak("track_outline: no position samples at cut 1 to check it against")
    keys = [c for c in ("x_m", "y_m", "z_m") if c in outline.columns and c in positions.columns]
    seen = positions.loc[positions["session_time_s"] <= t1, keys].drop_duplicates()
    hit = outline[keys].merge(seen, on=keys, how="left", indicator=True)
    late = int((hit["_merge"] != "both").sum())
    if late:
        raise CutLeak(
            f"track_outline: {late} of {len(outline)} points are not position samples at or "
            "before the cut moment of lap 1"
        )


def _scope(
    clean: dict[str, pd.DataFrame], event_id: str, session_id: str
) -> dict[str, pd.DataFrame]:
    """The published tables of one race: the clean tables plus ids and visibility columns."""
    laps = clean["laps"]
    moments = _cut_moments(laps)
    lap_vf = _visible_from(laps["lap_end_s"].to_numpy(), moments)
    # a driver lap is shown once any lap row with its key is (the store's rule; keys are unique in
    # clean data, and the minimum keeps the rule exact if they were not)
    by_lap = pd.Series(lap_vf, index=_lap_keys(laps)).groupby(level=[0, 1]).min()

    out: dict[str, pd.DataFrame] = {}
    for name, df in clean.items():
        if name.startswith("_"):  # read for a check only, never published
            continue
        df = df.copy()
        df["event_id"] = event_id
        df["session_id"] = session_id
        if name == "laps":
            df["lap_id"] = [
                f"{session_id}/{d}/{int(n)}" for d, n in zip(df["driver"], df["lap"], strict=True)
            ]
            df["visible_from_lap"] = _as_int(lap_vf)
            nxt = by_lap.reindex(_lap_keys(df, offset=1)).to_numpy()
            df["pit_lane_s_visible_from_lap"] = _as_int(nxt)
        elif name == OUTLINE:
            _check_outline(df, clean.get("_positions_check"), float(moments.get(1, np.nan)))
            df["visible_from_lap"] = _as_int(np.ones(len(df)))
        elif name in ("car_data_clean", "quality_counts"):
            df["visible_from_lap"] = _as_int(by_lap.reindex(_lap_keys(df)).to_numpy())
        elif name == "positions":
            df["visible_from_lap"] = _as_int(
                _visible_from(df["session_time_s"].to_numpy(), moments)
            )
        elif name == "race_control":
            df["visible_from_lap"] = _as_int(_visible_from(df["time_s"].to_numpy(), moments))
        else:
            raise ValueError(f"no cut rule for table {name!r}")
        if set(df.columns) != set(LABELS[name]):  # the published schema is the labelled one
            raise ValueError(
                f"{event_id}/{name}: columns without a label "
                f"{sorted(set(df.columns) - set(LABELS[name]))}, labels without a column "
                f"{sorted(set(LABELS[name]) - set(df.columns))}"
            )
        out[name] = df
    return out


# --------------------------------------------------------------------------------------------
# Build


def _quality(clean_root: Path, race_ids: list[str]) -> dict:
    q = quality_report(clean_root, race_ids)
    return {
        "knowledge_mode": "ex_post",
        "reason": QUALITY_EX_POST_REASON,
        "params": q.params.model_dump(),
        "races": {rid: asdict(r) for rid, r in q.races.items()},
        "metrics": q.metrics.to_dict(orient="records"),
        "lap_level": "per driver-lap counts are in each event's quality_counts table",
    }


def _event(race_dir: Path, moments: pd.Series, published: list[str]) -> dict:
    meta = _read_json(race_dir / "meta.json")
    elig = _read_json(race_dir / "eligibility.json")
    manifest = _read_json(race_dir / "manifest.json")
    event_id = manifest.get("race_id", race_dir.name)
    sessions = list(elig.get("sessions", {}))
    race_session = sessions[-1] if sessions else "Race"  # schedule order: the race is last
    raw_q = race_dir / "raw_quality.json"
    return {
        "event_id": event_id,
        "season": _season(race_dir, meta),
        "race_date": meta.get("race_date"),
        "circuit_id": meta.get("circuit_key"),
        "layout_id": meta.get("layout_id"),
        "eligibility": elig.get("race"),
        "eligibility_reasons": list(elig.get("reasons", [])),
        "sessions": dict(elig.get("sessions", {})),
        "session_reasons": dict(elig.get("session_reasons", {})),
        "session_ids": [f"{event_id}/{s}" for s in sessions] or [f"{event_id}/{race_session}"],
        "race_session_id": f"{event_id}/{race_session}",
        "total_laps": int(manifest["total_laps"]),
        "tables": published,
        "clean_manifest": manifest,
        "clean_manifest_sha256": _sha256_file(race_dir / "manifest.json"),
        "ex_post": {
            "knowledge_mode": "ex_post",
            "reason": EVENT_EX_POST_REASON,
            "cut_moments_s": {str(k): v for k, v in moments.items()},
            "raw_quality": _read_json(raw_q) if raw_q.is_file() else None,
        },
    }


def build_bundle(
    clean_root: Path,
    out: Path,
    *,
    config_path: Path | None = None,
    version: str | None = None,
    seasons: list[int] | tuple[int, ...] | None = None,
    producer_commit: str | None = None,
    generated_at: str | None = None,
) -> Path:
    """Write the bundle `out/<publication_id>/` from the clean races of `clean_root` and return its
    path. `version` and `seasons` default to config/publication.yaml (or `config_path`).

    Raises SeasonRefused for a season outside 2022 to 2024 (2025: the holdout, D48),
    PublicationExists when the publication id is already in `out`, ValueError for a bad version or
    a clean file that does not match its clean manifest, and CutLeak for a track outline from
    after cut 1. Nothing is left in `out` when it raises.
    """
    cfg = _load_config(config_path)
    chosen = _check_seasons(cfg.seasons if seasons is None else seasons)
    semver = _check_version(cfg.version if version is None else version)
    pub_id = publication_id(semver)
    out = Path(out)
    final = out / pub_id
    if final.exists():
        raise PublicationExists(
            f"{final} is already published and is never overwritten; publish a new version"
        )
    clean_root = Path(clean_root)
    races = _select(clean_root, chosen)
    positions_bytes = sum(
        (d / f"{POSITIONS}.parquet").stat().st_size
        for d in races
        if (d / f"{POSITIONS}.parquet").is_file()
    )
    with_positions = positions_bytes <= cfg.positions_max_bytes

    partial = out / f"{pub_id}.partial"
    if partial.exists():
        shutil.rmtree(partial)
    partial.mkdir(parents=True)
    try:
        events, origins = [], set()
        for d in races:
            manifest = _read_json(d / "manifest.json")
            event_id = manifest.get("race_id", d.name)
            origins.add(manifest.get("origin"))
            sessions = list(_read_json(d / "eligibility.json").get("sessions", {}))
            session_id = f"{event_id}/{sessions[-1] if sessions else 'Race'}"
            clean = {
                t: pd.read_parquet(d / f"{t}.parquet")
                for t in TABLES
                if (d / f"{t}.parquet").is_file()
            }
            if "laps" not in clean:
                raise ValueError(f"{d.name}: no laps.parquet")
            if POSITIONS in clean:
                clean["_positions_check"] = clean[POSITIONS]
                if not with_positions:
                    del clean[POSITIONS]
            for t in list(clean):
                if "role" in clean[t].columns:  # race rows only (the store's rule)
                    clean[t] = clean[t][clean[t]["role"] == "race"].drop(columns="role")
            tables = _scope(clean, event_id, session_id)
            target = partial / EVENTS / event_id
            target.mkdir(parents=True)
            for name in TABLES:
                if name in tables:
                    tables[name].to_parquet(target / f"{name}.parquet", index=False)
            events.append(
                _event(d, _cut_moments(clean["laps"]), [t for t in TABLES if t in tables])
            )

        files = {
            p.relative_to(partial).as_posix(): _sha256_file(p)
            for p in sorted(partial.rglob("*"))
            if p.is_file()
        }
        published = {t for e in events for t in e["tables"]}
        manifest = {
            "schema": SCHEMA,
            "publication_id": pub_id,
            "semver": semver,
            "producer": _producer(producer_commit, generated_at),
            "seasons": chosen,
            "holdout": {"season": HOLDOUT_SEASON, "included": False, "reason": HOLDOUT_REASON},
            "source": {
                "origins": sorted(o for o in origins if o),
                "reader": "parc.data clean tables on disk (data/clean/<race_id>/)",
                "upstream": "FastF1 cache, read offline (D48 data rules)",
                "fastf1_version": _version_of("fastf1"),
                "network": None,
                "network_reason": "build_bundle reads files on disk only and opens no connection",
            },
            "id_types": ID_TYPES,
            "events": events,
            "quality_report": _quality(clean_root, [e["event_id"] for e in events]),
            "cut": {
                "type": "parc.core.Cut",
                "schema": Cut.model_json_schema(),
                "definition": CUT_DEFINITION,
            },
            "knowledge_modes": KNOWLEDGE_MODES,
            "manifest_modes": MANIFEST_MODES,
            "tables": {
                name: {
                    **SPECS[name].model_dump(),
                    "path": f"{EVENTS}/<event_id>/{name}.parquet",
                    "provenance": {
                        "clean_table": f"{name}.parquet",
                        "clean_builder": "parc.data.clean.build_clean",
                        "producer": "parc.publication.build_bundle",
                        "clean_hashes": "events[].clean_manifest.files",
                    },
                    "columns": {c: lab.model_dump() for c, lab in LABELS[name].items()},
                }
                for name in TABLES
                if name in published
            },
            "positions": {
                "included": with_positions,
                "measured_bytes": positions_bytes,
                "limit_bytes": cfg.positions_max_bytes,
                "measured_as": "sum of the clean positions.parquet sizes of the bundled races",
                "reason": None
                if with_positions
                else (
                    f"the clean positions files measure {positions_bytes} bytes, over the "
                    f"limit of {cfg.positions_max_bytes} in config/publication.yaml"
                ),
            },
            "not_published": NOT_PUBLISHED,
            "calibration_circuit_ids": None,
            "comparison_circuit_ids": None,
            "split_hash": None,
            "split_hash_reason": SPLIT_REASON,
            "deployment_estimates": None,
            "deployment_estimates_reason": DEPLOYMENT_REASON,
            "files": files,
            "table_hashes": _table_hashes(files),
        }
        manifest = _jsonable(manifest)
        manifest["manifest_sha256"] = manifest_hash(manifest)
        (partial / MANIFEST).write_text(
            json.dumps(manifest, indent=2, allow_nan=False), encoding="utf-8"
        )
        partial.rename(final)
    except BaseException:
        shutil.rmtree(partial, ignore_errors=True)
        raise
    return final
