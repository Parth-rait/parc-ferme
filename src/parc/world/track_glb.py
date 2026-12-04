"""A minimal glTF 2.0 binary (GLB) writer for the World's collider and surface meshes.

The World's headless reader (world/scripts/lib/glb-geometry.ts) and the car's ground query
(world/src/lib/sim/f12026-car/TrackColliderQuery.ts) read these nodes by name and by `userData` (glTF node `extras`):
`Track_Collider_Road` (`collider: 'road'`), `Track_Collider_Wall_*` (`collider: 'wall'`) and visual surfaces tagged with
`surface` and `grip`. Each mesh here is one scene-root node with positions (float32 VEC3) and triangle indices (uint32).
Written by us from the glTF specification; no code from the World or from TUMFTM.
"""

from __future__ import annotations

import json
import struct
from dataclasses import dataclass, field

import numpy as np


@dataclass
class MeshNode:
    name: str
    positions: np.ndarray  # (N, 3) world coordinates, metres
    indices: np.ndarray  # (M,) vertex indices, three per triangle
    extras: dict = field(default_factory=dict)
    uv: np.ndarray | None = None  # (N, 2), only the kerbs use it (serration ripple)


def _pad(b: bytes, fill: bytes = b"\0") -> bytes:
    return b + fill * ((4 - len(b) % 4) % 4)


def write_glb(nodes: list[MeshNode], generator: str) -> bytes:
    """GLB bytes for `nodes`; the same input gives the same bytes."""
    bin_parts: list[bytes] = []
    views: list[dict] = []
    accessors: list[dict] = []
    meshes: list[dict] = []
    gltf_nodes: list[dict] = []
    offset = 0

    def add_view(data: bytes, target: int) -> int:
        nonlocal offset
        data = _pad(data)
        views.append({"buffer": 0, "byteOffset": offset, "byteLength": len(data), "target": target})
        bin_parts.append(data)
        offset += len(data)
        return len(views) - 1

    for node in nodes:
        pos = np.ascontiguousarray(node.positions, dtype="<f4")
        idx = np.ascontiguousarray(node.indices, dtype="<u4")
        if pos.ndim != 2 or pos.shape[1] != 3 or len(idx) % 3 != 0 or len(idx) == 0:
            raise ValueError(f"{node.name}: bad mesh")
        if idx.max() >= len(pos):
            raise ValueError(f"{node.name}: index out of range")
        attrs = {}
        v = add_view(pos.tobytes(), 34962)
        accessors.append(
            {
                "bufferView": v,
                "componentType": 5126,
                "count": int(len(pos)),
                "type": "VEC3",
                "min": [float(x) for x in pos.min(axis=0)],
                "max": [float(x) for x in pos.max(axis=0)],
            }
        )
        attrs["POSITION"] = len(accessors) - 1
        if node.uv is not None:
            uv = np.ascontiguousarray(node.uv, dtype="<f4")
            v = add_view(uv.tobytes(), 34962)
            accessors.append({"bufferView": v, "componentType": 5126, "count": int(len(uv)), "type": "VEC2"})
            attrs["TEXCOORD_0"] = len(accessors) - 1
        v = add_view(idx.tobytes(), 34963)
        accessors.append({"bufferView": v, "componentType": 5125, "count": int(len(idx)), "type": "SCALAR"})
        meshes.append({"name": node.name, "primitives": [{"attributes": attrs, "indices": len(accessors) - 1, "mode": 4}]})
        gltf_nodes.append({"name": node.name, "mesh": len(meshes) - 1, "extras": node.extras})

    binary = b"".join(bin_parts)
    doc = {
        "asset": {"version": "2.0", "generator": generator},
        "scene": 0,
        "scenes": [{"nodes": list(range(len(gltf_nodes)))}],
        "nodes": gltf_nodes,
        "meshes": meshes,
        "accessors": accessors,
        "bufferViews": views,
        "buffers": [{"byteLength": len(binary)}],
    }
    js = _pad(json.dumps(doc, separators=(",", ":"), sort_keys=True).encode("utf-8"), b" ")
    total = 12 + 8 + len(js) + 8 + len(binary)
    return (
        struct.pack("<4sII", b"glTF", 2, total)
        + struct.pack("<II", len(js), 0x4E4F534A)
        + js
        + struct.pack("<II", len(binary), 0x004E4942)
        + binary
    )


def read_glb_nodes(data: bytes) -> dict[str, dict]:
    """Node names with their extras and triangle counts, to check a written file without the World."""
    magic, version, length = struct.unpack_from("<4sII", data, 0)
    if magic != b"glTF" or version != 2 or length != len(data):
        raise ValueError("not a GLB 2.0 file")
    jlen = struct.unpack_from("<I", data, 12)[0]
    doc = json.loads(data[20 : 20 + jlen])
    out = {}
    for n in doc["nodes"]:
        prim = doc["meshes"][n["mesh"]]["primitives"][0]
        out[n["name"]] = {
            "extras": n.get("extras", {}),
            "triangles": doc["accessors"][prim["indices"]]["count"] // 3,
            "vertices": doc["accessors"][prim["attributes"]["POSITION"]]["count"],
        }
    return out
