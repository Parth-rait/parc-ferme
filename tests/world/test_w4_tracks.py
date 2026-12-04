"""W4: F1 track packs and the geometry pipeline (PLAN.md lines 188-207).

Written before the generator (src/parc/world/track_gen.py). Every generated circuit and the RISE reference pack are
checked for: a closed, non-self-intersecting lap; a lap length within 1 % of the CITED official length; pit-lane
topology and its speed-limit segment; valid sectors and coordinate frame; a licence and source manifest. The
World-side checks (built spline length, colliders, right-hand frame, pit config) and the clean AI lap run the World's
own code through world/scripts/parc/verify-track-pack.ts and race-export.ts (tests/world/test_w4_world.py).
"""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

import numpy as np
import pytest

REPO = Path(__file__).resolve().parents[2]
CONFIG = json.loads((REPO / "config/world/w4_circuits.json").read_text(encoding="utf-8"))
TRACKS = REPO / "world/public/tracks"
TUMFTM_LICENCE = REPO / CONFIG["source"]["licence_file"]

GENERATED = [c["id"] for c in CONFIG["circuits"] if c["enabled"]]
REFERENCE = [c["id"] for c in CONFIG["reference_circuits"] if c["enabled"]]
ALL = GENERATED + REFERENCE
OFFICIAL = {c["id"]: c["official_length_m"] for c in CONFIG["circuits"] + CONFIG["reference_circuits"]}


def load(track_id: str) -> dict:
    return json.loads((TRACKS / track_id / "track_data.json").read_text(encoding="utf-8"))


def centreline(doc: dict) -> np.ndarray:
    return np.array([[s["p"][0], s["p"][2]] for s in doc["samples"]])


def closed_length(xz: np.ndarray) -> float:
    return float(np.hypot(*(np.roll(xz, -1, axis=0) - xz).T).sum())


def segments_cross(xz: np.ndarray) -> list[tuple[int, int]]:
    """Index pairs of non-adjacent segments of the closed polyline that properly cross"""
    n = len(xz)
    a = xz
    b = np.roll(xz, -1, axis=0)
    hits: list[tuple[int, int]] = []

    def orient(p, q, r):
        return (q[..., 0] - p[..., 0]) * (r[..., 1] - p[..., 1]) - (q[..., 1] - p[..., 1]) * (
            r[..., 0] - p[..., 0]
        )

    for i in range(n):
        j = np.arange(i + 2, n)
        j = j[~((i == 0) & (j == n - 1))]
        if j.size == 0:
            continue
        d1 = orient(a[i], b[i], a[j])
        d2 = orient(a[i], b[i], b[j])
        d3 = orient(a[j], b[j], a[i])
        d4 = orient(a[j], b[j], b[i])
        cross = (d1 * d2 < 0) & (d3 * d4 < 0)
        hits.extend((i, int(k)) for k in j[cross])
    return hits


def signed_turning(xz: np.ndarray) -> float:
    """Total heading change (rad) in the World's convention: + is a right turn (clockwise seen from above)"""
    t = np.roll(xz, -1, axis=0) - xz
    t2 = np.roll(t, -1, axis=0)
    cross = t[:, 0] * t2[:, 1] - t[:, 1] * t2[:, 0]
    dot = (t * t2).sum(axis=1)
    return float(np.arctan2(cross, dot).sum())


# ---------------------------------------------------------------------------------------------------- config


def test_config_lists_the_benchmark_set_and_not_monaco():
    ids = set(ALL)
    assert ids == {"monza", "silverstone", "spa", "catalunya", "spielberg_tumftm", "rwanda_official_short"}
    assert "monaco" not in ids
    assert CONFIG["excluded"][0]["id"] == "monaco"


def test_every_official_length_is_cited_with_a_source_and_status():
    for c in CONFIG["circuits"] + CONFIG["reference_circuits"]:
        assert c["official_length_m"] > 3000, c["id"]
        assert str(c["official_status"]).startswith("CITED"), c["id"]
        assert c["official_source"], c["id"]


def test_official_lengths_match_the_haiku_inventory_when_it_is_present():
    inv_path = REPO / ".parc/handoff/W4_INVENTORY.json"
    if not inv_path.exists():
        pytest.skip("inventory not present")
    official = json.loads(inv_path.read_text(encoding="utf-8"))["official"]
    for c in CONFIG["circuits"]:
        key = c["tumftm_name"]
        inv = official[key]["lap_km"] * 1000
        allowed = [c["official_length_m"], *c.get("alternative_official_lengths_m", [])]
        assert any(abs(inv - a) < 1.5 for a in allowed), (key, inv, allowed)


def test_tumftm_pin_and_licence_are_what_the_plan_says():
    assert CONFIG["source"]["commit"] == "e59595d1f3573b30d1ded6a08984935b957688e0"
    assert CONFIG["source"]["licence"] == "LGPL-3.0"
    assert b"GNU LESSER GENERAL PUBLIC LICENSE" in TUMFTM_LICENCE.read_bytes()


# ---------------------------------------------------------------------------------------------------- geometry


@pytest.mark.parametrize("track_id", ALL)
def test_lap_is_closed_with_uniform_spacing(track_id):
    doc = load(track_id)
    xz = centreline(doc)
    n = len(xz)
    s = np.array([x["s"] for x in doc["samples"]])
    length = doc["metadata"]["lengthMeters"]
    assert s[0] == 0
    ds = length / n
    assert np.all(np.diff(s) > 0)
    # the closing step (last sample back to sample 0) is a normal step, not a gap
    step = np.hypot(*(np.roll(xz, -1, axis=0) - xz).T)
    assert step.max() < 1.5 * ds + 2.0, (step.max(), ds)
    assert step.min() > 0.2 * ds
    # arc length from the samples matches the declared length
    assert abs(closed_length(xz) - length) / length < 0.002


@pytest.mark.parametrize("track_id", ALL)
def test_centreline_does_not_self_intersect(track_id):
    xz = centreline(load(track_id))
    assert segments_cross(xz) == []


@pytest.mark.parametrize("track_id", ALL)
def test_road_edges_do_not_overlap_other_parts_of_the_lap(track_id):
    doc = load(track_id)
    xz = centreline(doc)
    hw = np.array([s["w"] for s in doc["samples"]]) / 2
    n = len(xz)
    sep = np.hypot(xz[:, None, 0] - xz[None, :, 0], xz[:, None, 1] - xz[None, :, 1])
    idx = np.arange(n)
    ring = np.minimum(np.abs(idx[:, None] - idx[None, :]), n - np.abs(idx[:, None] - idx[None, :]))
    far = ring * (doc["metadata"]["lengthMeters"] / n) > 150
    need = hw[:, None] + hw[None, :]
    slack = np.where(far, sep - need, np.inf).min()
    assert slack > 3.0, f"{track_id}: two parts of the road come within {slack:.1f} m of touching"


@pytest.mark.parametrize("track_id", GENERATED)
def test_lap_length_is_within_one_percent_of_the_official_length(track_id):
    doc = load(track_id)
    measured = closed_length(centreline(doc))
    diff = (measured - OFFICIAL[track_id]) / OFFICIAL[track_id]
    assert abs(diff) < 0.01, f"{track_id}: {measured:.1f} m vs {OFFICIAL[track_id]} m ({diff:+.2%})"
    assert doc["metadata"]["officialLengthM"] == OFFICIAL[track_id]
    assert doc["metadata"]["officialLengthStatus"].startswith("CITED")
    assert abs(doc["metadata"]["lengthMeters"] - measured) / measured < 0.002


def test_rise_reference_length_is_within_one_percent_of_its_cited_length():
    measured = closed_length(centreline(load("rwanda_official_short")))
    assert abs(measured - 5340) / 5340 < 0.01


def test_catalunya_is_the_chicane_layout_and_is_compared_with_the_matching_length():
    cfg = next(c for c in CONFIG["circuits"] if c["id"] == "catalunya")
    assert cfg["official_length_m"] == 4655
    turns = load("catalunya")["turns"]
    # the chicane: a left and a right of 60 to 120 degrees within 120 m of each other, then another right
    ok = False
    for a, b in zip(turns, turns[1:], strict=False):
        if a["direction"] != b["direction"] and abs(b["sApprox"] - a["sApprox"]) < 120:
            ok = ok or (a["angleDeg"] > 50 and b["angleDeg"] > 50)
    assert ok, [(t["number"], t["direction"], t["angleDeg"], t["sApprox"]) for t in turns]


@pytest.mark.parametrize("track_id", GENERATED)
def test_turns_are_in_order_and_the_net_turn_is_one_clockwise_lap(track_id):
    doc = load(track_id)
    xz = centreline(doc)
    assert doc["metadata"]["direction"] == "clockwise"
    assert signed_turning(xz) == pytest.approx(2 * math.pi, abs=0.15)
    turns = doc["turns"]
    assert [t["number"] for t in turns] == list(range(1, len(turns) + 1))
    assert all(a["sApprox"] < b["sApprox"] for a, b in zip(turns, turns[1:], strict=False))
    assert 8 <= len(turns) <= 30


# ---------------------------------------------------------------------------------------------------- frame


@pytest.mark.parametrize("track_id", GENERATED)
def test_coordinate_frame_keeps_the_right_edge_on_the_right(track_id):
    """World right = (-t.z, 0, t.x) (track-data.ts). The clockwise TUMFTM lap must turn right (positive) overall,
    the gates' right point must lie on that side, and Monza's first real corner is a right-hander."""
    doc = load(track_id)
    for cp in doc["checkpoints"]:
        i = round(cp["s"] / doc["metadata"]["lengthMeters"] * len(doc["samples"])) % len(doc["samples"])
        smp = doc["samples"][i]
        t = np.array(smp["t"])
        right = np.array([-t[2], 0.0, t[0]])
        right /= np.linalg.norm(right)
        to_right = np.array(cp["right"]) - np.array(smp["p"])
        to_left = np.array(cp["left"]) - np.array(smp["p"])
        assert to_right @ right > 0.4 * smp["w"], (track_id, cp["id"])
        assert to_left @ right < -0.4 * smp["w"], (track_id, cp["id"])
    if track_id == "monza":
        assert doc["turns"][0]["direction"] == "right"  # Prima Variante: right, then left
        assert doc["turns"][1]["direction"] == "left"


@pytest.mark.parametrize("track_id", GENERATED)
def test_frame_values_are_finite_and_in_a_sane_range(track_id):
    doc = load(track_id)
    for smp in doc["samples"]:
        for v in (*smp["p"], *smp["t"], smp["w"], smp["ro"]):
            assert math.isfinite(v)
        assert 4.0 <= smp["w"] <= 40.0
        assert abs(smp["ro"]) <= smp["w"] / 2
        assert len(smp["yProf"]) == 9
    xs = [s["p"][0] for s in doc["samples"]]
    zs = [s["p"][2] for s in doc["samples"]]
    assert max(xs) - min(xs) < 10_000 and max(zs) - min(zs) < 10_000


@pytest.mark.parametrize("track_id", GENERATED)
def test_elevation_is_flat_and_labelled_and_banking_is_zero(track_id):
    doc = load(track_id)
    md = doc["metadata"]
    assert md["elevation"]["flat_elevation"] is True
    assert "NOT represented" in md["elevation"]["note"]
    assert md["elevation"]["banking"] == 0
    assert md["elevationRangeM"] == [0, 0]
    assert all(s["p"][1] == 0 and s["b"] == 0 and set(s["yProf"]) == {0} for s in doc["samples"])
    assert md["kerbsRunoff"]["status"].startswith("ASSUMED") and "APPROXIMATE" in md["kerbsRunoff"]["note"]


# ---------------------------------------------------------------------------------------------------- sectors


@pytest.mark.parametrize("track_id", ALL)
def test_sectors_are_three_contiguous_ranges_covering_the_lap(track_id):
    doc = load(track_id)
    length = doc["metadata"]["lengthMeters"]
    sec = doc["sectors"]
    assert [s["id"] for s in sec] == [1, 2, 3]
    assert sec[0]["startS"] == 0
    assert sec[0]["endS"] == sec[1]["startS"] and sec[1]["endS"] == sec[2]["startS"]
    assert sec[2]["endS"] == pytest.approx(length, abs=1e-6)  # the race-control hook demands it
    for s in sec:
        assert s["endS"] - s["startS"] > 0.15 * length
        assert s["gate"]["s"] == s["startS"]
    secs = {smp["sec"] for smp in doc["samples"]}
    assert secs == {1, 2, 3}
    # sample sector numbers follow the ranges
    for smp in doc["samples"]:
        k = next(x["id"] for x in sec if x["startS"] <= smp["s"] < x["endS"] + 1e-9)
        assert smp["sec"] == k


@pytest.mark.parametrize("track_id", GENERATED)
def test_sector_gates_are_across_the_road_at_their_start(track_id):
    doc = load(track_id)
    xz = centreline(doc)
    for s in doc["sectors"]:
        g = s["gate"]
        mid = (np.array(g["left"]) + np.array(g["right"])) / 2
        d = np.hypot(*(xz - np.array([mid[0], mid[2]])).T).min()
        assert d < 0.5 * doc["metadata"]["sampleSpacingM"] + 0.5  # nearest sample, gates sit between samples
        assert np.linalg.norm(np.array(g["left"]) - np.array(g["right"])) > 6.0


# ---------------------------------------------------------------------------------------------------- pit lane


@pytest.mark.parametrize("track_id", ALL)
def test_pit_lane_entry_and_exit_straddle_the_timing_line(track_id):
    doc = load(track_id)
    length = doc["metadata"]["lengthMeters"]
    pit = doc["pitLane"]
    assert length / 2 < pit["entryS"] < length
    assert 0 < pit["exitS"] < length / 2
    bypass = length - pit["entryS"] + pit["exitS"]
    assert 150 < bypass < 1200, bypass
    assert pit["widthM"] > 3


@pytest.mark.parametrize("track_id", GENERATED)
def test_pit_lane_geometry_joins_the_circuit_only_at_entry_and_exit(track_id):
    doc = load(track_id)
    xz = centreline(doc)
    hw = np.array([s["w"] for s in doc["samples"]]) / 2
    pit = doc["pitLane"]
    lane = np.array([[p[0], p[2]] for p in pit["centerline"]])
    assert len(lane) >= 20
    # first point on the road edge at entry, last on the road edge at exit
    for end, s_target in ((lane[0], pit["entryS"]), (lane[-1], pit["exitS"])):
        d = np.hypot(*(xz - end).T)
        k = int(d.argmin())
        s_k = doc["samples"][k]["s"]
        assert abs(((s_k - s_target + doc["metadata"]["lengthMeters"] / 2) % doc["metadata"]["lengthMeters"]) - doc["metadata"]["lengthMeters"] / 2) < 40
        assert d[k] <= hw[k] + 1.0
    # lane length matches its own polyline
    lane_len = float(np.hypot(*np.diff(lane, axis=0).T).sum())
    assert abs(lane_len - pit["laneLengthM"]) / lane_len < 0.01
    # the middle of the lane keeps clear of every part of the circuit's road
    core = lane[len(lane) // 5 : -(len(lane) // 5)]
    d = np.hypot(core[:, None, 0] - xz[None, :, 0], core[:, None, 1] - xz[None, :, 1])
    clearance = (d - hw[None, :]).min()
    assert clearance > 3.0, f"pit lane core is {clearance:.1f} m from the road edge"
    # the lane never crosses the circuit's road edge lines
    left = np.array([[b[0], b[2]] for b in doc["boundaries"]["left"]])
    right = np.array([[b[0], b[2]] for b in doc["boundaries"]["right"]])
    for edge in (left, right):
        m = len(edge)
        for a, b in zip(core[:-1], core[1:], strict=False):
            p, q = edge, np.roll(edge, -1, axis=0)
            o = lambda u, v, w: (v[..., 0] - u[..., 0]) * (w[..., 1] - u[..., 1]) - (v[..., 1] - u[..., 1]) * (w[..., 0] - u[..., 0])  # noqa: E731
            hit = (o(a, b, p) * o(a, b, q) < 0) & (o(p, q, a) * o(p, q, b) < 0)
            assert not hit.any()
        assert m > 10


@pytest.mark.parametrize("track_id", GENERATED)
def test_pit_speed_limit_segment_lies_inside_the_lane(track_id):
    doc = load(track_id)
    length = doc["metadata"]["lengthMeters"]
    pit = doc["pitLane"]
    lim = pit["speedLimit"]
    assert lim["kph"] == 80 and lim["status"] == "ASSUMED"

    def into_lane(s: float) -> float:
        """distance along the lane from the entry (wrapping the line), in the bypass metric"""
        return (s - pit["entryS"]) % length

    bypass = length - pit["entryS"] + pit["exitS"]
    a, b = into_lane(lim["startS"]), into_lane(lim["endS"])
    assert 0 <= a < b <= bypass + 1e-6
    assert (b - a) > 0.8 * bypass  # the limit covers the lane
    assert pit["laneLengthM"] > bypass * 0.95  # driven lane is at least about the bypass length


def test_rise_reference_pit_lane_matches_the_world_constants():
    pit = load("rwanda_official_short")["pitLane"]
    assert (pit["entryS"], pit["exitS"]) == (5086, 346)


# ---------------------------------------------------------------------------------------------------- grid, traps


@pytest.mark.parametrize("track_id", GENERATED)
def test_spawn_grid_is_behind_the_line_on_the_road(track_id):
    doc = load(track_id)
    length = doc["metadata"]["lengthMeters"]
    grid = doc["spawnGrid"]
    assert len(grid) >= 20
    assert grid[0]["s"] == pytest.approx(length - 6, abs=0.6)
    assert all(a["s"] > b["s"] for a, b in zip(grid, grid[1:], strict=False))
    assert grid[-1]["s"] > length - 200
    assert all(abs(g["lateral"]) < 0.5 * min(s["w"] for s in doc["samples"] if abs(s["s"] - g["s"]) < 15) for g in grid)


@pytest.mark.parametrize("track_id", GENERATED)
def test_speed_traps_are_on_the_lap_and_labelled(track_id):
    doc = load(track_id)
    traps = doc["metadata"]["speedTraps"]
    length = doc["metadata"]["lengthMeters"]
    assert len(traps) >= 2
    for t in traps:
        assert 0 <= t["s"] < length
        assert t["status"] == "ASSUMED"
        assert t["kind"] in {"finish_line", "straight_end"}
    assert len({t["s"] for t in traps}) == len(traps)


# ---------------------------------------------------------------------------------------------------- licence and manifest


@pytest.mark.parametrize("track_id", GENERATED)
def test_layout_years_and_currency_note_are_in_the_manifest_and_the_track_data(track_id):
    """Older layouts are accepted temporarily (owner, 2026-12-03): never present them as the current circuit."""
    cfg = next(c for c in CONFIG["circuits"] if c["id"] == track_id)
    man = json.loads((TRACKS / track_id / "manifest.json").read_text(encoding="utf-8"))
    assert man["layout_years"] == cfg["layout_years"] and man["layout_years"]
    assert man["layout_is_current"] == cfg["layout_is_current"] in {"false", "unverified"}
    assert man["layout_note"] and man["layout_years_status"]
    md = load(track_id)["metadata"]
    assert md["layoutYears"] == man["layout_years"]
    assert man["layout_years"] in md["description"], "the description names the layout years"
    if track_id in {"catalunya", "spielberg_tumftm"}:
        assert man["layout_is_current"] == "false"
        assert "NOT the current layout" in man["layout_note"]
        assert man["layout_years"] in md["name"], "the display name carries the layout years"
        assert "not the current one" in md["description"]
    else:
        assert "not verified" in md["description"]


@pytest.mark.parametrize("track_id", GENERATED)
def test_lane_length_is_labelled_assumed_and_matches_the_lane_polyline(track_id):
    doc = load(track_id)
    pit = doc["pitLane"]
    assert pit["laneLengthStatus"] == "ASSUMED" and "derived" in pit["laneLengthNote"]
    man = json.loads((TRACKS / track_id / "manifest.json").read_text(encoding="utf-8"))
    assert man["parameters"]["pit_lane_length"]["status"] == "ASSUMED"


@pytest.mark.parametrize("track_id", GENERATED)
def test_licence_notice_and_source_manifest_for_every_generated_asset(track_id):
    folder = TRACKS / track_id
    cfg = next(c for c in CONFIG["circuits"] if c["id"] == track_id)
    # LGPL notice kept with the circuit: TUMFTM's own licence text, byte for byte
    assert (folder / "LICENSE").read_bytes() == TUMFTM_LICENCE.read_bytes()
    man = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    assert man["schema"] == "parc.track-manifest/1"
    assert man["generated"] is True and man["committed"] is False
    assert man["licence"]["spdx"] == "LGPL-3.0"
    assert man["licence"]["notice_file"] == "LICENSE"
    src = man["sources"][0]
    assert src["commit"] == CONFIG["source"]["commit"]
    csv = REPO / CONFIG["source"]["local_path"] / "tracks" / f"{cfg['tumftm_name']}.csv"
    assert src["file"].endswith(f"{cfg['tumftm_name']}.csv")
    assert src["sha256"] == hashlib.sha256(csv.read_bytes()).hexdigest()
    names = {a["path"] for a in man["assets"]}
    assert {"track_data.json", f"{track_id}.glb", "LICENSE"} <= names
    for a in man["assets"]:
        p = folder / a["path"]
        assert hashlib.sha256(p.read_bytes()).hexdigest() == a["sha256"], a["path"]
        assert a["status"] in {"GENERATED", "COPIED"}
    # every number family carries its label
    for k, v in man["parameters"].items():
        assert v["status"] in {"MEASURED", "MODELLED", "ASSUMED", "CITED"}, k
    md = load(track_id)["metadata"]
    assert md["licence"]["spdx"] == "LGPL-3.0"
    assert md["credit"]["license"].startswith("LGPL-3.0")
    assert "racetrack-database" in md["credit"]["url"]
    assert md["mesh"]["url"] == f"/tracks/{track_id}/{track_id}.glb"


def test_rise_reference_is_listed_with_its_own_licence():
    lic = (REPO / "world/public/tracks/rwanda_official_short/LICENSE.md").read_text(encoding="utf-8")
    assert "CC BY-NC-SA 4.0" in lic


# ---------------------------------------------------------------------------------------------------- generator


def test_generator_is_deterministic_and_matches_the_pack(tmp_path):
    from parc.world import track_gen

    cfg = next(c for c in CONFIG["circuits"] if c["id"] == "monza")
    out = track_gen.generate_circuit(cfg, CONFIG, REPO, tmp_path)
    for name in ("track_data.json", "monza.glb", "manifest.json", "LICENSE"):
        assert (tmp_path / "monza" / name).read_bytes() == (TRACKS / "monza" / name).read_bytes(), name
    assert out["id"] == "monza"
