"""W4: the World's own code on each circuit pack (needs node and world/node_modules; skipped otherwise).

- `verify-track-pack.ts` loads the pack the way the World does: built spline length, right-hand frame, GLB colliders
  (ground under the centreline and edges, walls) and the pit-lane config reader.
- A short headless race with `race-export.ts` (1 car, 2 laps, default flags, seed 1) must be a clean lap on both car
  models: two laps completed, no off-track, barrier hit, contact, spin, stuck or marshal recovery, no retirement.
  Outputs are kept under outputs/w4/<track>_<car>/. Set PARC_W4_SKIP_RACE=1 to skip the races.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
WORLD = REPO / "world"
CONFIG = json.loads((REPO / "config/world/w4_circuits.json").read_text(encoding="utf-8"))
OFFICIAL = {c["id"]: c["official_length_m"] for c in CONFIG["circuits"] + CONFIG["reference_circuits"]}
IDS = [c["id"] for c in CONFIG["circuits"] if c["enabled"]] + [
    c["id"] for c in CONFIG["reference_circuits"] if c["enabled"]
]
CARS = ["lc26", "f12026-car"]
NODE = ["node", "--disable-warning=THREE_CJS_DEPRECATED", "--import", "tsx"]

pytestmark = pytest.mark.skipif(
    shutil.which("node") is None or not (WORLD / "node_modules").is_dir(),
    reason="node or world/node_modules missing",
)


def run_verify(track_id: str) -> dict:
    proc = subprocess.run(
        [*NODE, "scripts/parc/verify-track-pack.ts", track_id, str(OFFICIAL[track_id])],
        cwd=WORLD,
        capture_output=True,
        text=True,
        timeout=300,
    )
    last = [ln for ln in proc.stdout.splitlines() if ln.startswith("{")]
    assert last, proc.stdout + proc.stderr
    return json.loads(last[-1])


@pytest.mark.parametrize("track_id", IDS)
def test_world_loads_the_pack_and_its_colliders(track_id):
    res = run_verify(track_id)
    failed = [c for c in res["checks"] if not c["ok"]]
    assert not failed, failed


def run_lap(track_id: str, car: str) -> Path:
    out = REPO / "outputs/w4" / f"{track_id}_{car}"
    if out.exists():  # never delete: a previous run is moved aside
        n = 1
        while (aside := out.with_name(f"{out.name}.prev{n}")).exists():
            n += 1
        out.rename(aside)
    out.mkdir(parents=True)
    proc = subprocess.run(
        [
            *NODE,
            "scripts/parc/race-export.ts",
            "--track",
            track_id,
            "--car",
            car,
            "--laps",
            "2",
            "--cars",
            "1",
            "--seed",
            "1",
            "--out-dir",
            str(out),
        ],
        cwd=WORLD,
        capture_output=True,
        text=True,
        timeout=900,
    )
    (out / "stdout.txt").write_text(proc.stdout + proc.stderr, encoding="utf-8")
    assert proc.returncode == 0, proc.stdout[-800:] + proc.stderr[-800:]
    return out


@pytest.fixture(scope="module")
def laps() -> dict[tuple[str, str], Path | Exception]:
    if os.environ.get("PARC_W4_SKIP_RACE"):
        pytest.skip("PARC_W4_SKIP_RACE set")
    jobs = [(t, c) for t in IDS for c in CARS]

    def one(job):
        try:
            return job, run_lap(*job)
        except Exception as exc:  # noqa: BLE001 - reported per test
            return job, exc

    with ThreadPoolExecutor(max_workers=4) as pool:
        return dict(pool.map(one, jobs))


@pytest.mark.parametrize("car", CARS)
@pytest.mark.parametrize("track_id", IDS)
def test_ai_completes_a_clean_lap(laps, track_id, car):
    out = laps[(track_id, car)]
    if isinstance(out, Exception):
        raise out
    race = json.loads((out / "race.json").read_text(encoding="utf-8"))
    (c,) = race["cars"]
    inc = c["incidents"]
    assert len(c["lap_times_ms"]) == 2, c["lap_times_ms"]
    assert not c["retired"]
    for k in ("off_tracks", "barrier_hits", "contacts", "spins", "stuck_recoveries", "marshal_recoveries", "mistakes"):
        assert inc[k] == 0, (k, inc)
    assert c["damage"] == 0
    length = json.loads((WORLD / f"public/tracks/{track_id}/track_data.json").read_text())["metadata"]["lengthMeters"]
    # two laps plus the grid offset were driven
    assert c["end_state"]["distance_m"] > 2 * length - 5
    lap = min(c["lap_times_ms"]) / 1000
    avg_kmh = length / lap * 3.6
    assert 120 < avg_kmh < 260, f"average speed {avg_kmh:.0f} km/h on the best lap is not a plausible lap"


@pytest.mark.parametrize("car", CARS)
@pytest.mark.parametrize("track_id", IDS)
def test_clean_lap_trace_stays_inside_the_road_edges(laps, track_id, car):
    """Independent of the World's off-track counter: the car centre is never beyond the road edge in the trace."""
    out = laps[(track_id, car)]
    if isinstance(out, Exception):
        raise out
    man = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    cols = man["replay"]["trace"]["columns_order"]
    chan = man["replay"]["trace"]["channel_order"]
    li = len(cols) + chan.index("lateral_offset_m")
    di = cols.index("distance_m")
    rows = json.loads((out / "traces/KIG.json").read_text(encoding="utf-8"))
    doc = json.loads((WORLD / f"public/tracks/{track_id}/track_data.json").read_text(encoding="utf-8"))
    samples = doc["samples"]
    length = doc["metadata"]["lengthMeters"]
    ds = length / len(samples)
    worst = max(abs(r[li]) - samples[int(round((r[di] % length) / ds)) % len(samples)]["w"] / 2 for r in rows[::6])
    assert worst < 0.0, f"car centre {worst:+.2f} m beyond the road edge"
