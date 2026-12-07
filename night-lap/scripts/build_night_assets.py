"""Build the night-lap assets for the portal from the two Sketchfab models on disk.

Run once by a person, after placing the two downloads (both CC BY 4.0, Dave Love):

    .venv/bin/python -I night-lap/scripts/build_night_assets.py \
        --track ~/Desktop/shanghai_international_circuit_2018_layout \
        --car ~/Desktop/car/public

It writes:
  night-lap/src/data/shanghai.json            centre line of the Grand Prix lap (committed)
  night-lap/.model-cache/track-raw.glb         the parts of the circuit the night scene keeps (not committed)
  night-lap/.model-cache/car-src/              the FW19 glTF with its tobacco wordmarks painted out (not committed)

night-lap/scripts/build_night_models.sh runs this, then packs both into public/models/night/ with gltf-transform.

The centre line is found, not drawn: the road surface is rasterised, and the lap is the cheapest path along it
that stays near the middle of the road, passing waypoints that pick the Grand Prix route at each fork. The lap
length is printed; the official length is 5.451 km.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import shutil
import struct
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage, sparse
from scipy.ndimage import gaussian_filter1d
from scipy.signal import find_peaks
from scipy.sparse.csgraph import dijkstra
from scipy.spatial import cKDTree

PORTAL = Path(__file__).resolve().parents[1]

# ---------------------------------------------------------------- glTF reading
CT = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
NC = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}


def _accessor(g, bins, i):
    a = g["accessors"][i]
    bv = g["bufferViews"][a["bufferView"]]
    off = bv.get("byteOffset", 0) + a.get("byteOffset", 0)
    dt = np.dtype(CT[a["componentType"]])
    n = NC[a["type"]]
    stride = bv.get("byteStride", 0) or dt.itemsize * n
    buf = bins[bv["buffer"]]
    rows = np.lib.stride_tricks.as_strided(buf[off:], shape=(a["count"], dt.itemsize * n), strides=(stride, 1))
    return np.ascontiguousarray(rows).view(dt).reshape(a["count"], n)


def _local(n):
    if "matrix" in n:
        return np.array(n["matrix"], dtype=np.float64).reshape(4, 4).T
    m = np.eye(4)
    if "scale" in n:
        m = np.diag(list(n["scale"]) + [1.0]) @ m
    if "rotation" in n:
        x, y, z, w = n["rotation"]
        r = np.eye(4)
        r[:3, :3] = [[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]
        m = r @ m
    if "translation" in n:
        t = np.eye(4)
        t[:3, 3] = n["translation"]
        m = t @ m
    return m


def read_primitives(gltf_path: Path):
    """World-space primitives: texture id, positions, normals, uvs, triangle indices."""
    g = json.loads(gltf_path.read_text())
    bins = [np.fromfile(gltf_path.parent / b["uri"], dtype=np.uint8) for b in g["buffers"]]
    out = []

    def walk(ni, parent):
        node = g["nodes"][ni]
        w = parent @ _local(node)
        if "mesh" in node:
            for p in g["meshes"][node["mesh"]]["primitives"]:
                at = p["attributes"]
                pos = _accessor(g, bins, at["POSITION"]).astype(np.float64)
                pos = (np.c_[pos, np.ones(len(pos))] @ w.T)[:, :3]
                nrm = None
                if "NORMAL" in at:
                    nrm = _accessor(g, bins, at["NORMAL"]).astype(np.float64) @ w[:3, :3].T
                    nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-9)
                uv = _accessor(g, bins, at["TEXCOORD_0"]).astype(np.float32) if "TEXCOORD_0" in at else None
                idx = (_accessor(g, bins, p["indices"]).reshape(-1, 3) if "indices" in p
                       else np.arange(len(pos)).reshape(-1, 3)).astype(np.uint32)
                mat = g["materials"][p.get("material", 0)]
                bt = mat.get("pbrMetallicRoughness", {}).get("baseColorTexture")
                uri = g["images"][g["textures"][bt["index"]]["source"]]["uri"] if bt else None
                tex = (Path(uri).name.replace("_baseColor.png", "").replace("advert_side_a_", "")
                       if uri else "none")
                out.append(dict(tex=tex, uri=uri, pos=pos, nrm=nrm, uv=uv, idx=idx))
        for c in node.get("children", []):
            walk(c, w)

    for r in g["scenes"][g.get("scene", 0)]["nodes"]:
        walk(r, np.eye(4))
    return out


# ---------------------------------------------------------------- which parts the night keeps
# Texture ids of the Shanghai model, sorted by looking at each texture and where its meshes sit (top-down survey).
ROAD = {"22"}
KERBS = {"12"}
BARRIERS = {"44", "77", "62", "61", "45", "38"}        # armco, walls, wall tops
STANDS = {"43", "93", "87", "97", "41"}                # main grandstand roof, wing stands, garages, crowd, tower
BUILDINGS = {"50", "51", "94", "40"}                   # pit building, paddock
LIT_HOARDINGS = {"84", "4", "6", "7", "91", "3", "5", "33", "34"}   # sponsor boards; a few are lit at night

# Waypoints (world x, z) that pick the Grand Prix route at each fork; the lap starts on the main straight at x = 0
# heading west. The model also carries the short layouts and their links.
WAYPOINTS = [[-400, 452], [-515, 360], [-470, 300], [-395, 395], [-350, 300], [-460, 180], [-560, 40],
             [-595, -165], [-540, -130], [-400, 95], [-300, 125], [-220, 90], [-130, -58], [-40, -10], [40, 55],
             [95, 5], [-120, -400], [-250, -460], [-150, -530], [-30, -490], [300, 0], [500, 337], [400, 300],
             [300, 285], [100, 325]]
START = [0.0, 348.5]


def centre_line(prims, res=1.0):
    road = [p for p in prims if p["tex"] in ROAD]
    tri = np.concatenate([p["pos"][p["idx"]][:, :, [0, 2]] for p in road])
    lo = tri.reshape(-1, 2).min(0) - 20
    hi = tri.reshape(-1, 2).max(0) + 20
    w, h = ((hi - lo) / res).astype(int) + 1
    img = Image.new("L", (int(w), int(h)), 0)
    draw = ImageDraw.Draw(img)
    for t in tri:
        draw.polygon([tuple((v - lo) / res) for v in t], fill=255)
    mask = ndimage.binary_closing(np.array(img) > 0, iterations=2)
    dist = ndimage.distance_transform_edt(mask) * res
    H, W = dist.shape
    on = dist > 0.8
    idx = -np.ones(dist.shape, int)
    ys, xs = np.nonzero(on)
    idx[ys, xs] = np.arange(len(ys))
    cost = 1.0 + 60.0 / (dist[ys, xs] + 0.5) ** 2      # cheap in the middle of the road
    rows, cols, vals = [], [], []
    for dy, dx in [(0, 1), (1, 0), (1, 1), (1, -1)]:
        y2, x2 = ys + dy, xs + dx
        ok = (y2 >= 0) & (y2 < H) & (x2 >= 0) & (x2 < W)
        ok[ok] &= on[y2[ok], x2[ok]]
        a, b = idx[ys[ok], xs[ok]], idx[y2[ok], x2[ok]]
        wgt = np.hypot(dy, dx) * 0.5 * (cost[a] + cost[b])
        rows += [a, b]
        cols += [b, a]
        vals += [wgt, wgt]
    graph = sparse.csr_matrix((np.concatenate(vals), (np.concatenate(rows), np.concatenate(cols))),
                              shape=(len(ys), len(ys)))

    def node(p):
        j, i = ((np.array(p) - lo) / res).astype(int)
        for r in (6, 12, 20):
            win = dist[i - r:i + r + 1, j - r:j + r + 1]
            if win.max() > 0.8:
                k = np.unravel_index(np.argmax(win), win.shape)
                n = idx[i - r + k[0], j - r + k[1]]
                if n >= 0:
                    return n
        raise SystemExit(f"waypoint {p} is off the road")

    stops = [START] + WAYPOINTS + [START]
    pts: list[np.ndarray] = []
    for a, b in zip(stops[:-1], stops[1:]):
        s, t = node(a), node(b)
        d, pred = dijkstra(graph, indices=s, return_predecessors=True)
        if not np.isfinite(d[t]):
            raise SystemExit(f"no route from {a} to {b}")
        seq = [t]
        while seq[-1] != s:
            seq.append(pred[seq[-1]])
        seq = seq[::-1][(1 if pts else 0):]
        pts += [lo + np.array([xs[n], ys[n]]) * res for n in seq]
    P = np.array(pts)
    P = np.c_[gaussian_filter1d(P[:, 0], 6, mode="wrap"), gaussian_filter1d(P[:, 1], 6, mode="wrap")]
    seg = np.linalg.norm(np.diff(np.r_[P, P[:1]], axis=0), axis=1)
    s = np.r_[0, np.cumsum(seg)]
    u = np.arange(0, s[-1], 4.0)
    C = np.c_[np.interp(u, s, np.r_[P[:, 0], P[0, 0]]), np.interp(u, s, np.r_[P[:, 1], P[0, 1]])]
    half = np.array([dist[int((c[1] - lo[1]) / res), int((c[0] - lo[0]) / res)] for c in C])
    half = np.clip(gaussian_filter1d(half, 3, mode="wrap"), 5.5, 9.0)
    # height of the road under each point
    V = np.concatenate([p["pos"] for p in road])
    _, j = cKDTree(V[:, [0, 2]]).query(C, k=8)
    y = gaussian_filter1d(V[j, 1].mean(1), 3, mode="wrap")
    # corners, for the record
    d1 = np.gradient(C, axis=0)
    d2 = np.gradient(d1, axis=0)
    k = gaussian_filter1d((d1[:, 0] * d2[:, 1] - d1[:, 1] * d2[:, 0]) / np.linalg.norm(d1, axis=1) ** 3, 3, mode="wrap")
    peaks, _ = find_peaks(np.abs(k), height=1 / 250, distance=10)
    return C, y, half, s[-1], [(int(i * 4), float(1 / abs(k[i]))) for i in peaks]


# ---------------------------------------------------------------- GLB writing
def write_glb(path: Path, meshes: list[dict]):
    """meshes: name, pos (N,3), nrm (N,3) or None, uv (N,2) or None, idx (M,3), material dict, image bytes or None."""
    blob = bytearray()
    views, accs, gm, mats, imgs, texs, nodes = [], [], [], [], [], [], []

    def add_view(data: bytes, target=None):
        while len(blob) % 4:
            blob.append(0)
        v = {"buffer": 0, "byteOffset": len(blob), "byteLength": len(data)}
        if target:
            v["target"] = target
        blob.extend(data)
        views.append(v)
        return len(views) - 1

    def add_acc(arr: np.ndarray, kind: str, ctype: int, target: int, minmax=False):
        a = {"bufferView": add_view(arr.tobytes(), target), "componentType": ctype, "count": len(arr), "type": kind}
        if minmax:
            a["min"] = arr.min(0).tolist()
            a["max"] = arr.max(0).tolist()
        accs.append(a)
        return len(accs) - 1

    for m in meshes:
        attrs = {"POSITION": add_acc(m["pos"].astype(np.float32), "VEC3", 5126, 34962, True)}
        if m.get("nrm") is not None:
            attrs["NORMAL"] = add_acc(m["nrm"].astype(np.float32), "VEC3", 5126, 34962)
        if m.get("uv") is not None:
            attrs["TEXCOORD_0"] = add_acc(m["uv"].astype(np.float32), "VEC2", 5126, 34962)
        ind = add_acc(m["idx"].astype(np.uint32).reshape(-1), "SCALAR", 5125, 34963)
        mat = dict(m["material"])
        if m.get("image") is not None:
            imgs.append({"bufferView": add_view(m["image"]), "mimeType": "image/png"})
            texs.append({"source": len(imgs) - 1})
            mat.setdefault("pbrMetallicRoughness", {})["baseColorTexture"] = {"index": len(texs) - 1}
        mats.append(mat)
        gm.append({"name": m["name"], "primitives": [{"attributes": attrs, "indices": ind, "material": len(mats) - 1}]})
        nodes.append({"name": m["name"], "mesh": len(gm) - 1})
    while len(blob) % 4:
        blob.append(0)
    doc = {"asset": {"version": "2.0", "generator": "parc portal build_night_assets",
                     "extras": {"credit": 'Based on "Shanghai International Circuit 2018 layout" by Dave Love '
                                          "(https://sketchfab.com/Tyler_Dave), CC BY 4.0; cut down for the "
                                          "portal's night scene."}},
           "scene": 0, "scenes": [{"nodes": list(range(len(nodes)))}], "nodes": nodes, "meshes": gm,
           "materials": mats, "accessors": accs, "bufferViews": views, "buffers": [{"byteLength": len(blob)}]}
    if imgs:
        doc["images"], doc["textures"] = imgs, texs
    js = json.dumps(doc, separators=(",", ":")).encode()
    js += b" " * (-len(js) % 4)
    out = struct.pack("<III", 0x46546C67, 2, 12 + 8 + len(js) + 8 + len(blob))
    out += struct.pack("<II", len(js), 0x4E4F534A) + js + struct.pack("<II", len(blob), 0x004E4942) + bytes(blob)
    path.write_bytes(out)


def merge(prims):
    pos, nrm, idx, base = [], [], [], 0
    for p in prims:
        pos.append(p["pos"])
        nrm.append(p["nrm"] if p["nrm"] is not None else np.tile([0.0, 1.0, 0.0], (len(p["pos"]), 1)))
        idx.append(p["idx"] + base)
        base += len(p["pos"])
    return np.concatenate(pos), np.concatenate(nrm), np.concatenate(idx)


def build_track(track_dir: Path, out_dir: Path, data_dir: Path):
    prims = read_primitives(track_dir / "scene.gltf")
    C, y, half, length, corners = centre_line(prims)
    print(f"lap length {length:.0f} m (official 5451 m); {len(C)} points every 4 m")
    data = {
        "credit": 'Centre line traced from "Shanghai International Circuit 2018 layout" by Dave Love '
                  "(https://sketchfab.com/Tyler_Dave), CC BY 4.0.",
        "units": "metres, the model's world frame (y up); the lap runs from the start line on the main straight",
        "length": round(float(length), 1),
        "step": 4.0,
        "points": [[round(float(c[0]), 2), round(float(h), 2), round(float(c[1]), 2)] for c, h in zip(C, y)],
        "halfWidth": [round(float(h), 2) for h in half],
        "corners": [{"s": s, "radius": round(r)} for s, r in corners],
    }
    (data_dir / "shanghai.json").write_text(json.dumps(data, separators=(",", ":")))

    def keep(ids):
        return [p for p in prims if p["tex"] in ids]

    meshes = []
    for name, ids, mat in [
        ("road", ROAD, {"name": "road", "pbrMetallicRoughness": {"baseColorFactor": [0.03, 0.03, 0.035, 1],
                                                                  "metallicFactor": 0, "roughnessFactor": 0.55}}),
        ("kerbs", KERBS, {"name": "kerbs", "pbrMetallicRoughness": {"baseColorFactor": [0.5, 0.06, 0.06, 1],
                                                                     "metallicFactor": 0, "roughnessFactor": 0.6}}),
        ("barriers", BARRIERS, {"name": "barriers", "pbrMetallicRoughness": {"baseColorFactor": [0.08, 0.085, 0.09, 1],
                                                                              "metallicFactor": 0.3, "roughnessFactor": 0.5}}),
        ("stands", STANDS, {"name": "stands", "pbrMetallicRoughness": {"baseColorFactor": [0.05, 0.05, 0.055, 1],
                                                                        "metallicFactor": 0, "roughnessFactor": 0.8}}),
        ("buildings", BUILDINGS, {"name": "buildings", "pbrMetallicRoughness": {"baseColorFactor": [0.05, 0.05, 0.055, 1],
                                                                                 "metallicFactor": 0, "roughnessFactor": 0.8}}),
    ]:
        pos, nrm, idx = merge(keep(ids))
        meshes.append(dict(name=name, pos=pos, nrm=nrm, uv=None, idx=idx, material=mat))
    # hoardings keep their own texture, one mesh each, so the page can light a few of them
    for n, p in enumerate(keep(LIT_HOARDINGS)):
        img = Image.open(track_dir / p["uri"]).convert("RGB")
        buf = io.BytesIO()
        img.save(buf, "PNG")
        meshes.append(dict(name=f"hoarding_{p['tex']}_{n}", pos=p["pos"], nrm=p["nrm"], uv=p["uv"], idx=p["idx"],
                           image=buf.getvalue(),
                           material={"name": f"hoarding_{p['tex']}",
                                     "pbrMetallicRoughness": {"metallicFactor": 0, "roughnessFactor": 0.7}}))
    out = out_dir / "track-raw.glb"
    write_glb(out, meshes)
    tris = sum(len(m["idx"]) for m in meshes)
    print(f"track: {len(meshes)} meshes, {tris} triangles, {out.stat().st_size / 1e6:.1f} MB -> {out}")


# ---------------------------------------------------------------- the car
# Rectangles (x0, y0, x1, y1, in pixels of the 2048 px body texture) that hold the Rothmans wordmarks and badges.
# Tobacco branding is painted out; the rest of the livery stays (owner's decision, 2026-12-07).
# An optional fifth item is a pixel (x, y) to take the background colour from, where the ring around the box
# is mostly another colour.
TOBACCO = [(500, 134, 878, 224), (410, 328, 712, 382), (606, 392, 754, 468), (1126, 240, 1254, 268),
           (506, 916, 644, 964), (506, 1036, 644, 1084), (1220, 916, 1278, 1100), (606, 1566, 754, 1648),
           (406, 1656, 714, 1718, (392, 1690)), (1126, 1772, 1254, 1804), (506, 1826, 880, 1914)]


def build_car(car_dir: Path, out_dir: Path):
    dst = out_dir / "car-src"
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(car_dir, dst, ignore=shutil.ignore_patterns("index.html"))
    body = dst / "textures" / "WCCARBODY.009_baseColor.png"
    im = Image.open(body).convert("RGB")
    a = np.array(im)
    src = a.copy()
    for x0, y0, x1, y1, *hint in TOBACCO:
        # the background is the most common colour in a thin ring just outside the box (the box itself is
        # mostly lettering): quantise the ring and take the mode
        r = 6
        outer = src[max(y0 - r, 0):y1 + r, max(x0 - r, 0):x1 + r].astype(int)
        ring = np.ones(outer.shape[:2], bool)
        ring[r:r + (y1 - y0), r:r + (x1 - x0)] = False
        px = outer[ring]
        q = px // 24
        keys, counts = np.unique(q, axis=0, return_counts=True)
        mode = keys[np.argmax(counts)]
        bg = px[(q == mode).all(1)].mean(0) if not hint else src[hint[0][1], hint[0][0]].astype(float)
        if hint:
            ring &= np.linalg.norm(outer - bg, axis=2) < 40   # only background-coloured ring pixels stay fixed
        # repaint only what is not background (the lettering, the badge), by a smooth fill from the pixels
        # around it, so stripes and edges that pass under a mark carry on through it
        box = outer.astype(float)
        hole = ndimage.binary_dilation(np.linalg.norm(box - bg, axis=2) > 40, iterations=2) & ~ring
        box[hole] = bg
        for _ in range(600):
            avg = 0.25 * (np.roll(box, 1, 0) + np.roll(box, -1, 0) + np.roll(box, 1, 1) + np.roll(box, -1, 1))
            box[hole] = avg[hole]
        a[max(y0 - r, 0):y1 + r, max(x0 - r, 0):x1 + r] = box.clip(0, 255).astype(np.uint8)
    Image.fromarray(a).save(body)
    print(f"car: copied to {dst}, {len(TOBACCO)} tobacco marks painted out of {body.name}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--track", type=Path, required=True)
    ap.add_argument("--car", type=Path, required=True)
    args = ap.parse_args()
    out_dir = PORTAL / ".model-cache"
    data_dir = PORTAL / "src" / "data"
    out_dir.mkdir(parents=True, exist_ok=True)
    data_dir.mkdir(parents=True, exist_ok=True)
    build_track(args.track.expanduser(), out_dir, data_dir)
    build_car(args.car.expanduser(), out_dir)


if __name__ == "__main__":
    main()
