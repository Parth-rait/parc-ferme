"""W4 track generator: TUMFTM racetrack-database centreline -> World track pack.

Reads `data/sources/tumftm/<commit>/tracks/<Name>.csv` (x, y, width right, width left; LGPL-3.0) and writes
`world/public/tracks/<id>/` with `track_data.json` (the schema the World loads, see
world/public/tracks/rwanda_official_short/track_data.json), `<id>.glb` (the collider and surface meshes the World's
car reads), TUMFTM's `LICENSE` copied unchanged, and `manifest.json` (sources, labelled parameters, asset hashes).

Generated packs are not committed (CLAUDE.md data rules). No TUMFTM code is used: the geometry here is our own
reimplementation (resampling, curvature, corner detection, pit lane by rule); only the CSV data is read.

Frame: World X = TUMFTM x, World Z = -TUMFTM y, world Y up. This keeps the circuit's handedness, so TUMFTM's
`w_tr_right` lies on the World's right, (-t.z, 0, t.x). A TUMFTM line that runs clockwise on the map is clockwise
(right turns positive) in the World.

Every number is labelled in `manifest.json` parameters: MEASURED (read from the source), MODELLED (computed by a
stated rule or model), ASSUMED (a chosen input) or CITED (official length).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import shutil
from pathlib import Path

import numpy as np

from parc.world.track_glb import MeshNode, write_glb

GENERATOR = "parc.world.track_gen/1"
LAT_PROFILE = [-12, -8, -5, -2.5, 0, 2.5, 5, 8, 12]
WALL_HEIGHT_M = 1.5
ROAD_COLLIDER_MARGIN_M = 1.6  # TrackColliderQuery.ts: road collider is road +- (half width + 1.6 m)
TERRAIN_EXTRA_M = 12.0
TERRAIN_Y = -0.10
PIT_Y = 0.002
RAMP_MAX_M = 80.0


# --------------------------------------------------------------------------------------------- helpers


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_tumftm(path: Path) -> np.ndarray:
    rows = [
        [float(v) for v in line.split(",")]
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.startswith("#")
    ]
    return np.array(rows, dtype=float)


def _catmull(points: np.ndarray, u: np.ndarray) -> np.ndarray:
    """Closed uniform Catmull-Rom through `points` (N, D) at parameters u (index units, wraps)."""
    n = len(points)
    i = np.floor(u).astype(int)
    t = (u - i)[:, None]
    p0, p1, p2, p3 = (points[(i + k) % n] for k in (-1, 0, 1, 2))
    return 0.5 * (
        2 * p1 + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t**2 + (-p0 + 3 * p1 - 3 * p2 + p3) * t**3
    )


def _right_normals(xz: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Unit tangents and right normals (-t.z, t.x), central differences on a closed polyline."""
    d = np.roll(xz, -1, axis=0) - np.roll(xz, 1, axis=0)
    t = d / np.hypot(d[:, 0], d[:, 1])[:, None]
    return t, np.stack([-t[:, 1], t[:, 0]], axis=1)


def _smooth(a: np.ndarray, k: int) -> np.ndarray:
    """Circular moving average of odd width k."""
    if k <= 1:
        return a.copy()
    h = k // 2
    return sum(np.roll(a, j) for j in range(-h, h + 1)) / k


def _signed_curvature(xz: np.ndarray) -> np.ndarray:
    """1/m, positive for a right turn (clockwise seen from above): heading change between the two adjacent steps."""
    d_in = xz - np.roll(xz, 1, axis=0)
    d_out = np.roll(xz, -1, axis=0) - xz
    cross = d_in[:, 0] * d_out[:, 1] - d_in[:, 1] * d_out[:, 0]
    dot = (d_in * d_out).sum(axis=1)
    ang = np.arctan2(cross, dot)
    run = 0.5 * (np.hypot(*d_in.T) + np.hypot(*d_out.T))
    return ang / run


def _at(arr: np.ndarray, s: float, ds: float) -> np.ndarray:
    """Linear interpolation of a per-sample array at lap distance s (wraps)."""
    n = len(arr)
    x = (s / ds) % n
    i = int(math.floor(x))
    f = x - i
    return arr[i % n] * (1 - f) + arr[(i + 1) % n] * f


def _smoothstep(x: np.ndarray) -> np.ndarray:
    x = np.clip(x, 0.0, 1.0)
    return x * x * (3 - 2 * x)


# --------------------------------------------------------------------------------------------- geometry


def resample_circuit(raw: np.ndarray, spacing: float, start_index: int) -> dict:
    """Road midline and width at equal arc length. TUMFTM's centreline is not the road's middle when its right and
    left widths differ (README.md:42), so each point is moved by (w_right - w_left)/2 to the right and the road width
    is the sum."""
    xz = np.stack([raw[:, 0], -raw[:, 1]], axis=1)
    wr, wl = raw[:, 2], raw[:, 3]
    _, nrm = _right_normals(xz)
    mid = xz + nrm * ((wr - wl) / 2)[:, None]
    data = np.concatenate([mid, (wr + wl)[:, None]], axis=1)
    n = len(data)
    sub = 24
    u = start_index + np.arange(n * sub) / sub
    dense = _catmull(data, u)
    chord = np.hypot(*(np.roll(dense[:, :2], -1, axis=0) - dense[:, :2]).T)
    cum = np.concatenate([[0.0], np.cumsum(chord)])
    total = cum[-1]
    count = int(round(total / spacing))
    target = np.arange(count) * (total / count)
    idx = np.clip(np.searchsorted(cum, target, side="right") - 1, 0, len(dense) - 1)
    f = (target - cum[idx]) / np.maximum(chord[idx], 1e-9)
    nxt = dense[(idx + 1) % len(dense)]
    pts = dense[idx] * (1 - f)[:, None] + nxt * f[:, None]
    pts[:, :2] = np.round(pts[:, :2], 3)
    xz_s = pts[:, :2]
    length = float(np.hypot(*(np.roll(xz_s, -1, axis=0) - xz_s).T).sum())
    return {
        "xz": xz_s,
        "width": np.round(pts[:, 2], 3),
        "length": length,
        "ds": length / count,
        "raw_length_m": float(np.hypot(*(np.roll(xz, -1, axis=0) - xz).T).sum()),
    }


def detect_corners(kappa: np.ndarray, ds: float) -> list[dict]:
    """Corners from the smoothed signed curvature: a run of one sign above 1/450 per m, extended while it stays above
    1/1500, runs of one sign closer than 30 m merged, kept when they turn 20 degrees or more (MODELLED, our rule)."""
    n = len(kappa)
    k = _smooth(kappa, 5)
    enter, stay = 1 / 450, 1 / 1500
    runs: list[list] = []
    i0 = int(np.argmin(np.abs(k)))  # start on a straight so no corner straddles the array end
    seen = 0
    i = i0
    while seen < n:
        j = i % n
        if abs(k[j]) > enter:
            sg = 1 if k[j] > 0 else -1
            a = seen
            b = seen
            # extend backwards while still turning the same way
            back = 0
            while a - back - 1 >= 0 and k[(i0 + a - back - 1) % n] * sg > stay:
                back += 1
            while b + 1 < n and k[(i0 + b + 1) % n] * sg > stay:
                b += 1
            runs.append([sg, a - back, b])
            seen = b + 1
            i = i0 + seen
        else:
            seen += 1
            i = i0 + seen
    merged: list[list] = []
    for r in runs:
        if merged and merged[-1][0] == r[0] and (r[1] - merged[-1][2]) * ds < 30:
            merged[-1][2] = r[2]
        else:
            merged.append(r)
    out = []
    for sg, a, b in merged:
        ids = np.array([(i0 + x) % n for x in range(a, b + 1)])
        ang = float(abs(np.sum(kappa[ids]) * ds))
        if math.degrees(ang) < 20:
            continue
        kk = np.abs(k[ids]) * (np.sign(k[ids]) == sg)
        apex = int(ids[int(np.argmax(kk))])
        out.append(
            {
                "sign": sg,
                "ids": ids,
                "angle_deg": round(math.degrees(ang)),
                "radius_m": round(1 / float(kk.max())),
                "apex": apex,
            }
        )
    out.sort(key=lambda c: c["apex"])
    return out


def speed_profile(kappa: np.ndarray, ds: float, a_lat: float, accel: float, brake: float, vmax: float) -> np.ndarray:
    """MODELLED speed profile (m/s): cornering limit sqrt(a_lat/|k|), capped at vmax, forward and backward passes."""
    n = len(kappa)
    v = np.minimum(vmax, np.sqrt(a_lat / np.maximum(_smooth(np.abs(kappa), 5), 1e-6)))
    for _ in range(2):
        for i in range(2 * n):
            j = i % n
            nxt = (j + 1) % n
            v[nxt] = min(v[nxt], math.sqrt(v[j] ** 2 + 2 * accel * ds))
        for i in range(2 * n):
            j = (-i) % n
            prv = (j - 1) % n
            v[prv] = min(v[prv], math.sqrt(v[j] ** 2 + 2 * brake * ds))
    return v


def _wall_clearance(xz: np.ndarray, hw: np.ndarray, ds: float) -> np.ndarray:
    """Per sample, the distance to the nearest centreline point of a part of the lap more than 150 m away along it."""
    n = len(xz)
    sep = np.hypot(xz[:, None, 0] - xz[None, :, 0], xz[:, None, 1] - xz[None, :, 1])
    idx = np.arange(n)
    ring = np.minimum(np.abs(idx[:, None] - idx[None, :]), n - np.abs(idx[:, None] - idx[None, :]))
    sep = np.where(ring * ds > 150.0, sep, np.inf)
    return sep.min(axis=1)


def project_raceline(race: np.ndarray, xz: np.ndarray, nrm: np.ndarray) -> np.ndarray:
    """Signed lateral offset (+ right) of TUMFTM's minimum-curvature line from the road midline, per sample."""
    q = np.stack([race[:, 0], -race[:, 1]], axis=1)
    out = np.zeros(len(xz))
    for i in range(len(xz)):
        d = np.hypot(q[:, 0] - xz[i, 0], q[:, 1] - xz[i, 1])
        k = int(d.argmin())
        out[i] = float((q[k] - xz[i]) @ nrm[i])
    return out


# --------------------------------------------------------------------------------------------- pack


def _rows(strip_a: np.ndarray, strip_b: np.ndarray, skip: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray]:
    """Triangles for a closed strip between two per-sample polylines a (left) and b (right), upward normals.
    `skip[i]` True leaves the quad between sample i and i+1 out."""
    n = len(strip_a)
    verts = np.concatenate([strip_a, strip_b])
    tris = []
    for i in range(n):
        if skip is not None and skip[i]:
            continue
        j = (i + 1) % n
        tris.append([i, n + i, j])
        tris.append([n + i, n + j, j])
    return verts, np.array(tris, dtype=np.uint32).reshape(-1)


def _strip(xz, nrm, off_a, off_b, y, skip=None):
    n = len(xz)
    a = np.zeros((n, 3))
    b = np.zeros((n, 3))
    a[:, 0], a[:, 2] = (xz + nrm * off_a[:, None]).T
    b[:, 0], b[:, 2] = (xz + nrm * off_b[:, None]).T
    a[:, 1] = b[:, 1] = y
    return _rows(a, b, skip)


def _merge(parts):
    verts, idx, base = [], [], 0
    for v, t in parts:
        if len(t) == 0:
            continue
        verts.append(v)
        idx.append(t + base)
        base += len(v)
    return np.concatenate(verts), np.concatenate(idx)


def _wall(xz, nrm, off, side, skip):
    """Vertical quads at lateral offset `off` (+ right). Faces the road: left wall winds one way, right the other."""
    n = len(xz)
    bot = np.zeros((n, 3))
    bot[:, 0], bot[:, 2] = (xz + nrm * off[:, None]).T
    top = bot.copy()
    top[:, 1] = WALL_HEIGHT_M
    verts = np.concatenate([bot, top])
    tris = []
    for i in range(n):
        if skip is not None and skip[i]:
            continue
        j = (i + 1) % n
        if side == "left":
            tris += [[i, j, n + i], [j, n + j, n + i]]
        else:
            tris += [[i, n + i, j], [j, n + i, n + j]]
    return verts, np.array(tris, dtype=np.uint32).reshape(-1)


def build_circuit(cfg: dict, config: dict, repo: Path) -> dict:
    """The track pack contents for one circuit as python objects (no file writes)."""
    dflt = config["defaults"]
    src_dir = repo / config["source"]["local_path"]
    csv = src_dir / "tracks" / f"{cfg['tumftm_name']}.csv"
    raceline_csv = src_dir / "racelines" / f"{cfg['tumftm_name']}.csv"
    raw = load_tumftm(csv)
    spacing = dflt["target_spacing_m"]["value"]
    res = resample_circuit(raw, spacing, int(cfg.get("start_index", 0)))
    xz, width, length, ds = res["xz"], res["width"], res["length"], res["ds"]
    floor = dflt["min_total_width_m"]["value"]
    if floor:
        width = np.maximum(width, floor)
    n = len(xz)
    hw = width / 2
    tan, nrm = _right_normals(xz)
    kappa = _signed_curvature(xz)
    ks = _smooth(kappa, 5)
    direction = "clockwise" if np.sum(kappa) > 0 else "anticlockwise"

    # racing line: TUMFTM's minimum-curvature raceline, as an offset from the road midline, kept inside the road
    ro = project_raceline(load_tumftm(raceline_csv), xz, nrm)
    ro = np.clip(_smooth(ro, 5), -(hw - 1.3), hw - 1.3)

    # corners, sectors
    corners = detect_corners(kappa, ds)
    turn_of = np.zeros(n, dtype=int)
    for num, c in enumerate(corners, 1):
        c["number"] = num
        turn_of[c["ids"]] = num
    fr = dflt["sector_fractions"]["value"]
    sector_ends = [round(fr[0] * length, 1), round(fr[1] * length, 1), round(length, 3)]  # last = lengthMeters exactly (race-control hook)
    s_arr = np.arange(n) * ds
    sec = np.where(s_arr < sector_ends[0], 1, np.where(s_arr < sector_ends[1], 2, 3))

    # modelled speed
    v = speed_profile(kappa, ds, a_lat=35.0, accel=9.0, brake=40.0, vmax=97.0)
    v_next = np.roll(v, -1)
    brk = (v_next < v - 0.05).astype(int)
    gas = np.where(brk == 1, 0.0, 1.0)

    # kerbs and run-off by rule
    ro_dflt = dflt["run_off_m"]
    kw = dflt["kerb_width_m"]["value"]
    kerb_l = (ks < -1 / 350).astype(int)
    kerb_r = (ks > 1 / 350).astype(int)
    r_left = np.full(n, ro_dflt["value"])
    r_right = np.full(n, ro_dflt["value"])
    r_left[ks > 1 / 500] = ro_dflt["outside_corner_m"]
    r_right[ks < -1 / 500] = ro_dflt["outside_corner_m"]
    # lap parts close to each other leave no room for run-off and walls
    sep = _wall_clearance(xz, hw, ds)
    room = 0.5 * sep - hw - 0.6
    r_left = np.clip(np.minimum(r_left, room), 0.5, None)
    r_right = np.clip(np.minimum(r_right, room), 0.5, None)

    # pit lane by rule beside the timing straight
    pit_cfg = dflt["pit_lane"]
    side = cfg.get("pit_side", pit_cfg["side"])
    sgn = 1.0 if side == "right" else -1.0
    thr = 1 / 600
    kabs = np.abs(ks)
    back_run = 0
    while back_run < n and kabs[n - 1 - back_run] < thr:
        back_run += 1
    fwd_run = 0
    while fwd_run < n and kabs[fwd_run] < thr:
        fwd_run += 1
    back_m, fwd_m = back_run * ds, fwd_run * ds
    lane_back = float(cfg.get("pit_entry_back_m", min(max(back_m - 20, 120.0), 300.0)))
    lane_fwd = float(cfg.get("pit_exit_fwd_m", min(max(fwd_m - 30, 120.0), 400.0)))
    entry_s = float(round(length - lane_back))
    exit_s = float(round(lane_fwd))
    bypass = length - entry_s + exit_s
    ramp = min(RAMP_MAX_M, 0.15 * bypass)
    in_pit = ((s_arr >= entry_s - 30) | (s_arr <= exit_s + 30))
    rp = r_right if side == "right" else r_left
    rp[in_pit] = np.minimum(rp[in_pit], 3.0)
    lane_w = pit_cfg["width_m"]
    lane_pts = []
    n_lane = int(math.ceil(bypass / 5.0))
    for k in range(n_lane + 1):
        u = entry_s + k * bypass / n_lane
        edge = float(_at(hw, u, ds)) + 0.2
        plateau = float(_at(hw, u, ds)) + float(_at(rp, u, ds)) + 0.1 + 2.0 + lane_w / 2
        into = u - entry_s
        w = min(float(_smoothstep(np.array(into / ramp))), float(_smoothstep(np.array((bypass - into) / ramp))))
        d = edge + (plateau - edge) * w
        pos = _at(xz, u, ds)  # linear interpolation of the (curved) centreline is fine at 5 m
        nv = _at(nrm, u, ds)
        nv = nv / np.linalg.norm(nv)
        q = pos + sgn * nv * d
        lane_pts.append([round(float(q[0]), 2), 0.0, round(float(q[1]), 2)])
    lane = np.array(lane_pts)
    lane_len = float(np.hypot(*np.diff(lane[:, [0, 2]], axis=0).T).sum())

    # walls: on the pit side a gap on the entry and exit ramps
    wl_off = hw + r_left + 0.1
    wr_off = hw + r_right + 0.1
    gap = np.zeros(n, dtype=bool)
    for i in range(n):
        s = s_arr[i]
        if entry_s - ds <= s <= entry_s + ramp or (exit_s - ramp - ds <= s <= exit_s + ds):
            gap[i] = True

    samples = []
    for i in range(n):
        p = [round(float(xz[i, 0]), 3), 0, round(float(xz[i, 1]), 3)]
        rp3 = [
            round(float(xz[i, 0] + nrm[i, 0] * ro[i]), 3),
            0,
            round(float(xz[i, 1] + nrm[i, 1] * ro[i]), 3),
        ]
        samples.append(
            {
                "s": round(i * ds, 3),
                "p": p,
                "r": rp3,
                "t": [round(float(tan[i, 0]), 5), 0, round(float(tan[i, 1]), 5)],
                "yProf": [0] * 9,
                "ro": round(float(ro[i]), 3),
                "w": round(float(width[i]), 3),
                "b": 0,
                "g": 1,
                "v": round(float(v[i] * 3.6), 1),
                "gas": float(gas[i]),
                "brk": int(brk[i]),
                "sec": int(sec[i]),
                "turn": int(turn_of[i]),
                "zone": "main_straight",
                "kL": int(kerb_l[i]),
                "kR": int(kerb_r[i]),
                "rL": round(float(r_left[i]), 2),
                "rR": round(float(r_right[i]), 2),
                "gL": 0,
                "gR": 0,
                "wL": round(float(hw[i] + r_left[i] + 0.1), 2),
                "wR": round(float(hw[i] + r_right[i] + 0.1), 2),
                "roGt3": round(float(ro[i]), 3),
            }
        )

    def gate(s: float) -> dict:
        pos = _at(xz, s, ds)
        nv = _at(nrm, s, ds)
        nv = nv / np.linalg.norm(nv)
        t = _at(tan, s, ds)
        t = t / np.linalg.norm(t)
        h = float(_at(hw, s, ds))
        return {
            "s": round(s, 1),
            "left": [round(float(pos[0] - nv[0] * h), 3), 0, round(float(pos[1] - nv[1] * h), 3)],
            "right": [round(float(pos[0] + nv[0] * h), 3), 0, round(float(pos[1] + nv[1] * h), 3)],
            "normal": [round(float(t[0]), 5), 0, round(float(t[1]), 5)],
        }

    sectors = []
    starts = [0.0, sector_ends[0], sector_ends[1]]
    for k in range(3):
        sectors.append({"id": k + 1, "startS": starts[k], "endS": sector_ends[k], "gate": gate(starts[k])})
    checkpoints = [{"id": k, **gate(round(k * length / 20, 1))} for k in range(20)]

    g = dflt["grid"]
    grid = []
    for slot in range(1, g["slots"] + 1):
        s = length - g["first_behind_m"] - g["spacing_m"] * (slot - 1)
        lat = g["lateral_m"] * (1 if slot % 2 == 1 else -1)
        pos = _at(xz, s, ds)
        nv = _at(nrm, s, ds)
        nv = nv / np.linalg.norm(nv)
        t = _at(tan, s, ds)
        t = t / np.linalg.norm(t)
        q = pos + nv * lat
        grid.append(
            {
                "slot": slot,
                "s": round(s, 1),
                "lateral": lat,
                "position": [round(float(q[0]), 3), 0, round(float(q[1]), 3)],
                "yawRad": round(math.atan2(float(t[0]), float(t[1])), 4),
                "forward": [round(float(t[0]), 5), 0, round(float(t[1]), 5)],
            }
        )

    turns = []
    for c in corners:
        vapex = min(97.0, math.sqrt(35.0 * c["radius_m"]))
        s_ap = round(float(s_arr[c["apex"]]))
        sector = int(sec[c["apex"]])
        direction_t = "right" if c["sign"] > 0 else "left"
        turns.append(
            {
                "number": c["number"],
                "name": f"Turn {c['number']}",
                "complexName": f"Turn {c['number']}",
                "sector": sector,
                "elevationM": 0,
                "bankingDeg": 0,
                "apexSpeedKmh": round(vapex * 3.6),
                "gear": int(min(8, max(1, round(vapex * 3.6 / 40)))),
                "direction": direction_t,
                "radiusM": c["radius_m"],
                "angleDeg": c["angle_deg"],
                "description": f"{direction_t.capitalize()}-hander, {c['angle_deg']} degrees at R about {c['radius_m']} m, "
                f"apex speed {round(vapex * 3.6)} km/h (MODELLED, detected from the centreline curvature).",
                "sApprox": s_ap,
            }
        )

    # speed traps: the finish line and the two highest-speed points at least 500 m apart (MODELLED, ASSUMED placement)
    traps = [{"id": "trap_finish", "kind": "finish_line", "s": 0.0, "status": "ASSUMED"}]
    order = np.argsort(-v)
    chosen: list[int] = []
    for i in order:
        s_i = i * ds
        if all(min(abs(s_i - j * ds), length - abs(s_i - j * ds)) > 500 for j in chosen) and 100 < s_i < length - 100:
            chosen.append(int(i))
        if len(chosen) == 2:
            break
    for k, i in enumerate(sorted(chosen), 1):
        traps.append(
            {
                "id": f"trap_{k}",
                "kind": "straight_end",
                "s": round(float(i * ds), 1),
                "modelledSpeedKmh": round(float(v[i] * 3.6)),
                "status": "ASSUMED",
            }
        )

    pit_lane = {
        "entryS": entry_s,
        "exitS": exit_s,
        "widthM": lane_w,
        "centerline": lane.tolist(),
        "laneLengthM": round(lane_len, 1),
        "laneLengthStatus": "ASSUMED",
        "laneLengthNote": (
            "ASSUMED, derived: the summed length of the ASSUMED lane centreline polyline (road-side offset blended by the entry and exit ramps, "
            "5 m steps), which is a little shorter or longer than the s-distance entry..exit; pit-stop.ts reads it as pitLane.laneLengthM "
            "(without it the lane is trackLength - entryS + exitS)."
        ),
        "side": side,
        "sideStatus": "ASSUMED",
        "speedLimit": {
            "kph": pit_cfg["speed_limit_kph"],
            "startS": entry_s,
            "endS": exit_s,
            "status": "ASSUMED",
            "note": pit_cfg["note"],
        },
        "geometryStatus": "ASSUMED",
        "geometryNote": "placed by rule beside the timing straight (TUMFTM has no pit data); entry and exit positions, lane offset and ramps are ASSUMED, APPROXIMATE. No boxes.",
        "straightRunBeforeLineM": round(back_m, 1),
        "straightRunAfterLineM": round(fwd_m, 1),
    }

    boundaries = {
        "spacingM": round(2 * ds, 2),
        "left": [
            [round(float(xz[i, 0] - nrm[i, 0] * hw[i]), 2), 0, round(float(xz[i, 1] - nrm[i, 1] * hw[i]), 2)]
            for i in range(0, n, 2)
        ],
        "right": [
            [round(float(xz[i, 0] + nrm[i, 0] * hw[i]), 2), 0, round(float(xz[i, 1] + nrm[i, 1] * hw[i]), 2)]
            for i in range(0, n, 2)
        ],
        "wallLeft": [
            [round(float(xz[i, 0] - nrm[i, 0] * wl_off[i]), 2), 0, round(float(xz[i, 1] - nrm[i, 1] * wl_off[i]), 2)]
            for i in range(0, n, 2)
        ],
        "wallRight": [
            [round(float(xz[i, 0] + nrm[i, 0] * wr_off[i]), 2), 0, round(float(xz[i, 1] + nrm[i, 1] * wr_off[i]), 2)]
            for i in range(0, n, 2)
        ],
    }

    # the one TV camera: beside the timing line, looking along the straight
    c0 = _at(xz, 0.0, ds)
    n0 = _at(nrm, 0.0, ds)
    n0 = n0 / np.linalg.norm(n0)
    t0 = _at(tan, 0.0, ds)
    t0 = t0 / np.linalg.norm(t0)
    cam_pos = c0 + n0 * (float(_at(hw, 0.0, ds)) + 12)
    cameras = [
        {
            "name": "TV 1",
            "position": [round(float(cam_pos[0]), 3), 12, round(float(cam_pos[1]), 3)],
            "forward": [round(float(-n0[0] * 0.3 + t0[0]), 5), -0.15, round(float(-n0[1] * 0.3 + t0[1]), 5)],
            "up": [0, 1, 0],
            "minFov": 12,
            "maxFov": 48,
            "inPoint": 0,
            "outPoint": 1,
        }
    ]

    tid = cfg["id"]
    credit_url = config["source"]["url"]
    metadata = {
        "name": f"{cfg['name']} — {cfg['layout']}",
        "shortName": cfg["short_name"],
        "description": (
            f"{direction.capitalize()} {length / 1000:.3f} km circuit generated by Parc Fermé from the TUMFTM racetrack-database "
            f"({cfg['tumftm_name']}.csv, LGPL-3.0). Flat (no elevation, no banking), kerbs and run-off by rule, pit lane by rule: all APPROXIMATE."
            + _layout_sentence(cfg)
        ),
        "country": cfg["country"],
        "city": cfg["city"],
        "lengthMeters": round(length, 3),
        "officialLengthM": cfg["official_length_m"],
        "officialLengthStatus": cfg["official_status"],
        "officialLengthSource": cfg["official_source"],
        "officialLengthLayoutNote": cfg["layout_note"],
        "layoutYears": cfg["layout_years"],
        "layoutYearsStatus": cfg["layout_years_status"],
        "layoutIsCurrent": cfg["layout_is_current"],
        "layoutCurrencyNote": cfg["layout_currency_note"],
        "widthMeters": f"{width.min():.1f}m-{width.max():.1f}m",
        "pitboxes": 20,
        "direction": direction,
        "geotags": [],
        "author": "Parc Fermé track generator (parc.world.track_gen) from TUM FTM racetrack-database",
        "originOffset": [0, 0, 0],
        "latProfileOffsets": LAT_PROFILE,
        "sampleSpacingM": round(ds, 3),
        "elevationRangeM": [0, 0],
        "baseAltitudeM": cfg["base_altitude_m"],
        "elevation": {
            "flat_elevation": True,
            "banking": 0,
            "note": dflt["elevation"]["note"],
            "status": "ASSUMED",
        },
        "kerbsRunoff": {
            "status": "ASSUMED",
            "note": "APPROXIMATE: inside-apex kerbs and asphalt run-off placed by rule, no gravel traps, walls at the run-off edge. "
            + dflt["run_off_m"]["note"],
        },
        "timingLine": {
            "tumftmStartIndex": int(cfg.get("start_index", 0)),
            "status": "ASSUMED",
            "note": "s = 0 is TUMFTM sample index start_index; the real start/finish line position is not in the source",
        },
        "speedTraps": traps,
        "surfaces": {"roadGrip": 1, "tarmacGrip": 0.75, "kerbGrip": 0.96},
        "mesh": {
            "url": f"/tracks/{tid}/{tid}.glb",
            "scenery": [],
            "road": "Track_Asphalt_Road",
            "kerbs": "Track_Kerbs",
            "runoff": "Track_Runoff_Paint",
            "startLights": [],
            "colliders": ["Track_Collider_Road", "Track_Collider_Wall_Left", "Track_Collider_Wall_Right"],
        },
        "licence": {
            "spdx": "LGPL-3.0",
            "notice_file": "LICENSE",
            "source": "TUMFTM racetrack-database",
            "commit": config["source"]["commit"],
            "generated": True,
            "committed": False,
        },
        "credit": {
            "title": f"{cfg['name']} (generated from TUMFTM racetrack-database {cfg['tumftm_name']}.csv)",
            "author": "TUM Institute of Automotive Technology (TUMFTM)",
            "url": credit_url,
            "short": None,
            "license": "LGPL-3.0 (data); generated geometry is approximate",
            "licenseUrl": "https://www.gnu.org/licenses/lgpl-3.0.html",
        },
        "generator": {"name": GENERATOR, "frame": "X = TUMFTM x, Z = -TUMFTM y, Y up"},
    }

    doc = {
        "metadata": metadata,
        "drsZones": [],
        "cameras": cameras,
        "turns": turns,
        "sectors": sectors,
        "checkpoints": checkpoints,
        "spawnGrid": grid,
        "pitLane": pit_lane,
        "boundaries": boundaries,
        "samples": samples,
    }

    # ---- meshes
    kerb_skip_l = ~((kerb_l == 1) & (np.roll(kerb_l, -1) == 1))
    kerb_skip_r = ~((kerb_r == 1) & (np.roll(kerb_r, -1) == 1))
    s_uv = s_arr
    inner_l = hw + kw * kerb_l
    inner_r = hw + kw * kerb_r
    zero = np.zeros(n)
    road = _strip(xz, nrm, -hw, hw, 0.0)
    collider = _merge([_strip(xz, nrm, -(hw + ROAD_COLLIDER_MARGIN_M), zero, 0.0), _strip(xz, nrm, zero, hw + ROAD_COLLIDER_MARGIN_M, 0.0)])
    kerbs_v, kerbs_i = _merge(
        [_strip(xz, nrm, -(hw + kw), -hw, 0.0, kerb_skip_l), _strip(xz, nrm, hw, hw + kw, 0.0, kerb_skip_r)]
    )
    # kerb UV: u along the lap in 6 m repeats, v across the strip
    uv = np.zeros((len(kerbs_v), 2))
    half = len(kerbs_v) // 2
    for blk in range(2):
        base = blk * 2 * n
        uv[base : base + n, 0] = s_uv / 6.0
        uv[base + n : base + 2 * n, 0] = s_uv / 6.0
        uv[base + n : base + 2 * n, 1] = 1.0
    del half
    runoff = _merge(
        [
            _strip(xz, nrm, -(hw + r_left + 0.0), -inner_l, 0.0),
            _strip(xz, nrm, inner_r, hw + r_right, 0.0),
        ]
    )
    # pit lane strip: along its own polyline, built as a ribbon of width lane_w
    lp = lane[:, [0, 2]]
    ld = np.gradient(lp, axis=0)
    ld = ld / np.hypot(ld[:, 0], ld[:, 1])[:, None]
    ln = np.stack([-ld[:, 1], ld[:, 0]], axis=1)
    a = np.zeros((len(lp), 3))
    b = np.zeros((len(lp), 3))
    a[:, 0], a[:, 2] = (lp - ln * lane_w / 2).T
    b[:, 0], b[:, 2] = (lp + ln * lane_w / 2).T
    a[:, 1] = b[:, 1] = PIT_Y
    m = len(lp)
    tri = []
    for i in range(m - 1):
        tri += [[i, m + i, i + 1], [m + i, m + i + 1, i + 1]]
    pit_v, pit_i = np.concatenate([a, b]), np.array(tri, dtype=np.uint32).reshape(-1)
    terrain = _strip(xz, nrm, -(wl_off + TERRAIN_EXTRA_M), wr_off + TERRAIN_EXTRA_M, TERRAIN_Y)
    wall_l = _wall(xz, nrm, -wl_off, "left", None)
    wall_r = _wall(xz, nrm, wr_off, "right", gap if side == "right" else None)
    if side == "left":
        wall_l = _wall(xz, nrm, -wl_off, "left", gap)

    nodes = [
        MeshNode("Track_Collider_Road", *collider, extras={"collider": "road"}),
        MeshNode("Track_Asphalt_Road", *road, extras={"surface": "road", "grip": 1}),
        MeshNode("Track_Kerbs", kerbs_v, kerbs_i, extras={"surface": "kerb", "grip": 0.96, "uvScaleM": 6}, uv=uv),
        MeshNode("Track_Runoff_Paint", *runoff, extras={"surface": "runoff", "grip": 0.75}),
        MeshNode("Track_Pitlane", pit_v, pit_i, extras={"surface": "pitlane", "grip": 0.97}),
        MeshNode("Terrain", *terrain, extras={"surface": "grass"}),
        MeshNode("Track_Collider_Wall_Left", *wall_l, extras={"collider": "wall"}),
        MeshNode("Track_Collider_Wall_Right", *wall_r, extras={"collider": "wall"}),
    ]
    stats = {
        "samples": n,
        "length_m": round(length, 3),
        "raw_polyline_length_m": round(res["raw_length_m"], 1),
        "corners": len(turns),
        "direction": direction,
        "straight_run_before_line_m": round(back_m, 1),
        "straight_run_after_line_m": round(fwd_m, 1),
        "pit_entry_s": entry_s,
        "pit_exit_s": exit_s,
        "pit_lane_length_m": round(lane_len, 1),
        "width_min_m": round(float(width.min()), 2),
        "width_max_m": round(float(width.max()), 2),
        "raceline_offset_max_m": round(float(np.abs(ro).max()), 2),
    }
    return {
        "doc": doc,
        "nodes": nodes,
        "csv": csv,
        "raceline_csv": raceline_csv,
        "stats": stats,
    }


def _layout_sentence(cfg: dict) -> str:
    """The layout years for the description: always stated, and flagged when it is an older layout."""
    years = cfg["layout_years"]
    if cfg["layout_is_current"] == "false":
        return f" Layout: {years} (an older layout, not the current one)."
    return f" Layout years: {years}; currency of the geometry not verified."


def _params(cfg: dict, config: dict, stats: dict) -> dict:
    d = config["defaults"]
    return {
        "centreline": {"status": "MEASURED", "note": "TUMFTM centreline (smoothed OpenStreetMap GPS), resampled to equal arc length by closed Catmull-Rom; road midline = centreline moved (w_right - w_left)/2 to the right"},
        "road_width": {"status": "MEASURED", "note": "TUMFTM w_tr_right + w_tr_left (satellite image processing, README.md:35-42; accuracy varies by venue)"},
        "lap_length": {"status": "MODELLED", "value": stats["length_m"], "note": "closed polyline length of the resampled midline"},
        "official_length": {"status": "CITED", "value": cfg["official_length_m"], "source": cfg["official_source"], "note": "secondary source"},
        "sample_spacing": {"status": "ASSUMED", "value": d["target_spacing_m"]["value"]},
        "timing_line": {"status": "ASSUMED", "value": int(cfg.get("start_index", 0)), "note": "TUMFTM start index; real position not in source"},
        "racing_line_offsets": {"status": "MEASURED", "note": "TUMFTM minimum-curvature raceline, projected onto the midline and clamped 1.3 m inside the road edges; same line for the GT3 field"},
        "speed_profile_v_gas_brk": {"status": "MODELLED", "note": "cornering limit sqrt(35/|k|) m/s, 9 m/s2 acceleration, 40 m/s2 braking, cap 349 km/h; fills `v`, `gas`, `brk` only, the World computes its own speed profile"},
        "corners": {"status": "MODELLED", "note": "detected from smoothed curvature (R below 450 m, 20 degrees or more); names are 'Turn N', not official"},
        "sectors": {"status": "ASSUMED", "value": d["sector_fractions"]["value"], "note": d["sector_fractions"]["note"]},
        "kerbs_runoff_walls": {"status": "ASSUMED", "note": d["run_off_m"]["note"] + " " + d["kerb_width_m"]["note"]},
        "elevation_banking": {"status": "ASSUMED", "note": d["elevation"]["note"]},
        "pit_lane": {"status": "ASSUMED", "note": d["pit_lane"]["note"]},
        "pit_lane_length": {"status": "ASSUMED", "note": "pitLane.laneLengthM = summed length of the ASSUMED lane centreline polyline (derived), read by pit-stop.ts"},
        "pit_speed_limit_kph": {"status": "ASSUMED", "value": d["pit_lane"]["speed_limit_kph"]},
        "speed_traps": {"status": "ASSUMED", "note": "finish line plus the two highest MODELLED speeds at least 500 m apart"},
        "base_altitude": {"status": "ASSUMED", "value": cfg["base_altitude_m"], "note": cfg["base_altitude_status"]},
        "grid": {"status": "ASSUMED", "value": d["grid"]},
    }


def generate_circuit(cfg: dict, config: dict, repo: Path, out_root: Path) -> dict:
    """Write one circuit's pack to `out_root/<id>/`. Deterministic: the same inputs give the same bytes."""
    built = build_circuit(cfg, config, repo)
    tid = cfg["id"]
    folder = out_root / tid
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "track_data.json").write_text(json.dumps(built["doc"], separators=(",", ":")), encoding="utf-8")
    (folder / f"{tid}.glb").write_bytes(write_glb(built["nodes"], GENERATOR))
    licence_src = repo / config["source"]["licence_file"]
    shutil.copyfile(licence_src, folder / "LICENSE")
    assets = []
    for name, status in (("track_data.json", "GENERATED"), (f"{tid}.glb", "GENERATED"), ("LICENSE", "COPIED")):
        assets.append({"path": name, "sha256": sha256_file(folder / name), "status": status})
    csv = built["csv"]
    rel = lambda p: str(p.relative_to(repo))  # noqa: E731
    manifest = {
        "schema": "parc.track-manifest/1",
        "id": tid,
        "generator": GENERATOR,
        "generated": True,
        "committed": False,
        "note": "Generated from TUMFTM data; not committed (CLAUDE.md data rules). Regenerate with `python -m parc.world.track_gen`.",
        "licence": {
            "spdx": "LGPL-3.0",
            "notice_file": "LICENSE",
            "holder": "TUM Institute of Automotive Technology",
            "note": "TUMFTM's licence text is kept unchanged with the circuit. The geometry is derived data, approximate; no TUMFTM code is used.",
        },
        "sources": [
            {"file": rel(csv), "sha256": sha256_file(csv), "commit": config["source"]["commit"], "role": "centreline and widths", "licence": "LGPL-3.0"},
            {"file": rel(built["raceline_csv"]), "sha256": sha256_file(built["raceline_csv"]), "commit": config["source"]["commit"], "role": "racing-line offsets", "licence": "LGPL-3.0"},
        ],
        "layout_years": cfg["layout_years"],
        "layout_years_status": cfg["layout_years_status"],
        "layout_is_current": cfg["layout_is_current"],
        "layout_note": cfg["layout_currency_note"],
        "config": {"file": "config/world/w4_circuits.json", "circuit": cfg["id"]},
        "parameters": _params(cfg, config, built["stats"]),
        "stats": built["stats"],
        "assets": assets,
    }
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return {"id": tid, "folder": str(folder), "stats": built["stats"]}


def generate_all(repo: Path, out_root: Path, only: list[str] | None = None) -> list[dict]:
    config = json.loads((repo / "config/world/w4_circuits.json").read_text(encoding="utf-8"))
    out = []
    for cfg in config["circuits"]:
        if cfg["enabled"] and (not only or cfg["id"] in only):
            out.append(generate_circuit(cfg, config, repo, out_root))
    return out


def main() -> None:
    repo = Path(__file__).resolve().parents[3]
    ap = argparse.ArgumentParser(description="Generate the W4 F1 track packs from the pinned TUMFTM data")
    ap.add_argument("--out", default=str(repo / "world/public/tracks"))
    ap.add_argument("--id", action="append", help="only this circuit id (repeatable)")
    a = ap.parse_args()
    for r in generate_all(repo, Path(a.out), a.id):
        print(json.dumps({r["id"]: r["stats"]}))


if __name__ == "__main__":
    main()
