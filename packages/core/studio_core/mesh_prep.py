"""Local 3D mesh I/O, watertight repair, D&D scaling/basing, and Resin/FDM print export.

Runs entirely on the user's machine with NumPy and the Python standard library (0 compute units).
"""

import json
import math
import struct
import zipfile
from collections import defaultdict, deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal
from xml.sax.saxutils import escape

import numpy as np
from numpy.typing import NDArray

from studio_core.errors import StudioError
from studio_core.mesh_schema import MeshPrintReport, PrintConfig
from studio_core.models import (
    PRINT_BASE_DIAMETERS_MM,
    PRINT_SCALE_HEIGHTS_MM,
    MeshOutputMode,
    PrintBasePreset,
)
from studio_core.store import write_atomic

_GLB_MAGIC = b"glTF"
_GLB_VERSION = 2
_GLB_HEADER_MIN_BYTES = 20
_CHUNK_JSON = 0x4E4F534A
_CHUNK_BIN = 0x004E4942
_GLTF_TRIANGLES_MODE = 4
_POS_NDIM = 2
_VEC3_DIMS = 3
_EPS_NORM = 1e-12
_EPS_AREA = 1e-9
_EPS_HEIGHT = 1e-6
_MANIFOLD_EDGE_USES = 2
_MIN_LOOP_VERTS = 3
_GROUND_TOLERANCE_MM = 0.25

_RESIN_DENSITY_G_CM3 = 1.12
_FDM_PLA_DENSITY_G_CM3 = 1.24
_FDM_MINI_FILL_FACTOR = 0.38
"""Typical effective solid fraction for a miniature printed with 3 walls and 15% infill."""

_RESIN_ISLAND_RATIO = 0.005
_FDM_ISLAND_RATIO = 0.015
_RESIN_OVERHANG_DEG = 45.0
_FDM_OVERHANG_DEG = 50.0
_BASE_OVERLAP_MM = 0.35
_MAX_HOLE_LOOP = 32
_RESIN_SLENDER_HEIGHT_MM = 32.0
_RESIN_SLENDER_WIDTH_MM = 14.0
_RESIN_HOLLOW_VOLUME_CM3 = 25.0
_RESIN_HOLLOW_HEIGHT_MM = 65.0
_FDM_FINE_NOZZLE_HEIGHT_MM = 40.0
_FDM_STD_NOZZLE_MM = 0.4
_FDM_FINE_NOZZLE_MM = 0.2
_FDM_TREE_SUPPORT_OVERHANG_PCT = 12.0
_LEVEL_BOTTOM_BAND = 0.22
_LEVEL_DOWN_DOT = -0.75
_LEVEL_ALIGN_DOT = 0.99
_LEVEL_STRICT_DOT = 0.995
_LEVEL_PLANE_BAND = 0.02
_LEVEL_PLANE_PERCENTILE = 10.0
_LEVEL_MIN_AREA_RATIO = 0.15
_LEVEL_MIN_TILT_DEG = 0.5
_LEVEL_MAX_TILT_DEG = 25.0
_LEVEL_MIN_TRIS = 2
_LEVEL_ITERS = 5
_PINCH_SEPARATION_REL = 1e-5
_MAX_PINCH_EDGES = 128

_CONTENT_TYPES_XML = """<?xml version="1.0" encoding="UTF-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>
</Types>
"""

_RELS_XML = """<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>
</Relationships>
"""


@dataclass(slots=True)
class TriangleMesh:
    """An indexed triangle mesh in 3D space."""

    vertices: NDArray[np.float32]
    faces: NDArray[np.int32]

    @property
    def bounds(self) -> tuple[NDArray[np.float32], NDArray[np.float32]]:
        return self.vertices.min(axis=0), self.vertices.max(axis=0)

    @property
    def extents(self) -> NDArray[np.float32]:
        low, high = self.bounds
        return (high - low).astype(np.float32)


def merge_meshes(meshes: list[TriangleMesh]) -> TriangleMesh:
    """Concatenate several meshes into one indexed triangle mesh."""
    verts: list[NDArray[np.float32]] = []
    faces: list[NDArray[np.int32]] = []
    offset = 0
    for mesh in meshes:
        if len(mesh.vertices) == 0 or len(mesh.faces) == 0:
            continue
        verts.append(mesh.vertices.astype(np.float32, copy=False))
        faces.append(mesh.faces.astype(np.int32, copy=False) + offset)
        offset += len(mesh.vertices)
    if not verts:
        raise StudioError("The 3D mesh is empty.")
    return TriangleMesh(np.vstack(verts), np.vstack(faces))


# ---------------------------------------------------------------------------
# glTF 2.0 (.glb) reading and writing
# ---------------------------------------------------------------------------


def _parse_glb_chunks(path: Path) -> tuple[dict[str, Any], bytes]:
    data = path.read_bytes()
    if len(data) < _GLB_HEADER_MIN_BYTES or data[:4] != _GLB_MAGIC:
        raise StudioError(f"{path.name} is not a valid GLB file.")
    version, total_length = struct.unpack_from("<II", data, 4)
    if version != _GLB_VERSION or total_length > len(data):
        raise StudioError(f"{path.name} uses an unsupported GLB header.")

    json_chunk: bytes | None = None
    bin_chunk = b""
    offset = 12
    while offset + 8 <= total_length:
        chunk_len, chunk_type = struct.unpack_from("<II", data, offset)
        chunk_start = offset + 8
        chunk_end = chunk_start + chunk_len
        if chunk_end > total_length:
            break
        if chunk_type == _CHUNK_JSON:
            json_chunk = data[chunk_start:chunk_end]
        elif chunk_type == _CHUNK_BIN:
            bin_chunk = data[chunk_start:chunk_end]
        offset = chunk_end

    if json_chunk is None:
        raise StudioError(f"{path.name} has no glTF JSON payload.")
    return json.loads(json_chunk.decode("utf-8")), bin_chunk


def _extract_gltf_meshes(gltf: dict[str, Any], bin_chunk: bytes) -> list[TriangleMesh]:
    meshes_json: list[dict[str, Any]] = gltf.get("meshes", [])
    nodes: list[dict[str, Any]] = gltf.get("nodes", [])
    extracted: list[TriangleMesh] = []
    if nodes:
        world_matrices = _node_world_matrices(gltf, nodes)
        for node_idx, node in enumerate(nodes):
            mesh_idx = node.get("mesh")
            if mesh_idx is None or not (0 <= mesh_idx < len(meshes_json)):
                continue
            mat = world_matrices[node_idx]
            for prim in meshes_json[mesh_idx].get("primitives", []):
                mesh = _read_primitive(gltf, bin_chunk, prim, mat)
                if mesh is not None:
                    extracted.append(mesh)
        return extracted

    identity = np.eye(4, dtype=np.float64)
    for mesh_obj in meshes_json:
        for prim in mesh_obj.get("primitives", []):
            mesh = _read_primitive(gltf, bin_chunk, prim, identity)
            if mesh is not None:
                extracted.append(mesh)
    return extracted


def read_glb(path: Path) -> TriangleMesh:
    """Extract all triangle geometry from a binary glTF 2.0 (.glb) file."""
    gltf, bin_chunk = _parse_glb_chunks(path)
    if not gltf.get("meshes"):
        raise StudioError(f"{path.name} contains no 3D meshes.")
    extracted = _extract_gltf_meshes(gltf, bin_chunk)
    if not extracted:
        raise StudioError(f"{path.name} contains no triangle primitives.")
    return merge_meshes(extracted)


def _node_world_matrices(
    gltf: dict[str, Any], nodes: list[dict[str, Any]]
) -> list[NDArray[np.float64]]:
    count = len(nodes)
    local = [_node_local_matrix(node) for node in nodes]
    world = [np.eye(4, dtype=np.float64) for _ in range(count)]
    children_set: set[int] = set()
    for node in nodes:
        for child in node.get("children", []):
            children_set.add(int(child))

    roots: list[int] = []
    scenes = gltf.get("scenes", [])
    scene_idx = gltf.get("scene", 0)
    if scenes and 0 <= scene_idx < len(scenes):
        roots = [int(i) for i in scenes[scene_idx].get("nodes", [])]
    if not roots:
        roots = [i for i in range(count) if i not in children_set]

    visited: set[int] = set()

    def walk(idx: int, parent: NDArray[np.float64]) -> None:
        if idx in visited or not (0 <= idx < count):
            return
        visited.add(idx)
        mat = parent @ local[idx]
        world[idx] = mat
        for child in nodes[idx].get("children", []):
            walk(int(child), mat)

    identity = np.eye(4, dtype=np.float64)
    for root in roots:
        walk(root, identity)
    for idx in range(count):
        if idx not in visited:
            walk(idx, identity)
    return world


def _node_local_matrix(node: dict[str, Any]) -> NDArray[np.float64]:
    if "matrix" in node:
        return np.array(node["matrix"], dtype=np.float64).reshape((4, 4), order="F")
    translation = np.eye(4, dtype=np.float64)
    if "translation" in node:
        translation[:3, 3] = node["translation"]
    rotation = np.eye(4, dtype=np.float64)
    if "rotation" in node:
        qx, qy, qz, qw = (float(v) for v in node["rotation"])
        rotation[:3, :3] = np.array(
            [
                [1 - 2 * (qy * qy + qz * qz), 2 * (qx * qy - qz * qw), 2 * (qx * qz + qy * qw)],
                [2 * (qx * qy + qz * qw), 1 - 2 * (qx * qx + qz * qz), 2 * (qy * qz - qx * qw)],
                [2 * (qx * qz - qy * qw), 2 * (qy * qz + qx * qw), 1 - 2 * (qx * qx + qy * qy)],
            ],
            dtype=np.float64,
        )
    scale = np.eye(4, dtype=np.float64)
    if "scale" in node:
        sx, sy, sz = (float(v) for v in node["scale"])
        scale[0, 0], scale[1, 1], scale[2, 2] = sx, sy, sz
    return translation @ rotation @ scale


def _read_accessor(
    gltf: dict[str, Any], bin_chunk: bytes, accessor_idx: int
) -> NDArray[np.generic]:
    acc = gltf["accessors"][accessor_idx]
    bv_idx = acc.get("bufferView")
    if bv_idx is None:
        raise StudioError("Sparse-only glTF accessors without bufferView are not supported.")
    bv = gltf["bufferViews"][bv_idx]
    comp_map: dict[int, tuple[str, int]] = {
        5120: ("<i1", 1),
        5121: ("<u1", 1),
        5122: ("<i2", 2),
        5123: ("<u2", 2),
        5125: ("<u4", 4),
        5126: ("<f4", 4),
    }
    type_counts: dict[str, int] = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}
    dtype_str, comp_size = comp_map[int(acc["componentType"])]
    num_comp = type_counts[str(acc["type"])]
    count = int(acc["count"])
    base_offset = int(bv.get("byteOffset", 0)) + int(acc.get("byteOffset", 0))
    elem_bytes = comp_size * num_comp
    stride = int(bv.get("byteStride") or elem_bytes)

    dtype = np.dtype(dtype_str)
    if stride == elem_bytes:
        raw = np.frombuffer(bin_chunk, dtype=dtype, count=count * num_comp, offset=base_offset)
        arr = raw.reshape((count, num_comp)) if num_comp > 1 else raw
        return arr.copy()

    out = np.empty((count, num_comp), dtype=dtype)
    for row in range(count):
        pos = base_offset + row * stride
        out[row] = np.frombuffer(bin_chunk, dtype=dtype, count=num_comp, offset=pos)
    return out if num_comp > 1 else out[:, 0]


def _read_primitive(
    gltf: dict[str, Any],
    bin_chunk: bytes,
    prim: dict[str, Any],
    transform: NDArray[np.float64],
) -> TriangleMesh | None:
    if prim.get("mode", _GLTF_TRIANGLES_MODE) != _GLTF_TRIANGLES_MODE:
        return None
    attrs = prim.get("attributes", {})
    if "POSITION" not in attrs:
        return None
    positions = _read_accessor(gltf, bin_chunk, int(attrs["POSITION"])).astype(np.float64)
    if positions.ndim != _POS_NDIM or positions.shape[1] != _VEC3_DIMS or len(positions) == 0:
        return None

    homog = np.hstack([positions, np.ones((len(positions), 1), dtype=np.float64)])
    transformed = (homog @ transform.T)[:, :3].astype(np.float32)

    if "indices" in prim:
        idx = _read_accessor(gltf, bin_chunk, int(prim["indices"])).astype(np.int32).reshape(-1)
    else:
        idx = np.arange(len(transformed), dtype=np.int32)
    tri_count = len(idx) // 3
    if tri_count == 0:
        return None
    faces = idx[: tri_count * 3].reshape((tri_count, 3))
    if np.linalg.det(transform[:3, :3]) < 0:
        faces = faces[:, [0, 2, 1]]
    return TriangleMesh(transformed, faces)


def _compute_vertex_normals(mesh: TriangleMesh) -> NDArray[np.float32]:
    v0 = mesh.vertices[mesh.faces[:, 0]]
    v1 = mesh.vertices[mesh.faces[:, 1]]
    v2 = mesh.vertices[mesh.faces[:, 2]]
    face_normals = np.cross(v1 - v0, v2 - v0)
    normals = np.zeros_like(mesh.vertices, dtype=np.float64)
    np.add.at(normals, mesh.faces[:, 0], face_normals)
    np.add.at(normals, mesh.faces[:, 1], face_normals)
    np.add.at(normals, mesh.faces[:, 2], face_normals)
    lengths = np.linalg.norm(normals, axis=1, keepdims=True)
    safe = np.where(lengths > _EPS_NORM, lengths, 1.0)
    normals = normals / safe
    zero_mask = lengths[:, 0] <= _EPS_NORM
    normals[zero_mask] = np.array([0.0, 1.0, 0.0], dtype=np.float64)
    return normals.astype(np.float32)


def write_glb(
    mesh: TriangleMesh,
    path: Path,
    *,
    color: tuple[float, float, float] = (0.76, 0.74, 0.70),
    metallic: float = 0.05,
    roughness: float = 0.55,
) -> None:
    """Serialize a TriangleMesh to a standards-compliant glTF 2.0 binary (.glb)."""
    verts = np.ascontiguousarray(mesh.vertices, dtype="<f4")
    normals = np.ascontiguousarray(_compute_vertex_normals(mesh), dtype="<f4")
    faces = np.ascontiguousarray(mesh.faces, dtype="<u4")

    pos_bytes = verts.tobytes()
    norm_bytes = normals.tobytes()
    idx_bytes = faces.tobytes()

    norm_offset = len(pos_bytes)
    idx_offset = norm_offset + len(norm_bytes)
    bin_payload = pos_bytes + norm_bytes + idx_bytes
    bin_pad = (-len(bin_payload)) % 4
    bin_chunk = bin_payload + (b"\x00" * bin_pad)

    vmin = [float(x) for x in verts.min(axis=0)]
    vmax = [float(x) for x in verts.max(axis=0)]

    gltf = {
        "asset": {"version": "2.0", "generator": "Unspent Studio 3D"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0, "name": "Model"}],
        "materials": [
            {
                "name": "Surface",
                "pbrMetallicRoughness": {
                    "baseColorFactor": [color[0], color[1], color[2], 1.0],
                    "metallicFactor": metallic,
                    "roughnessFactor": roughness,
                },
            }
        ],
        "meshes": [
            {
                "name": "Model",
                "primitives": [
                    {
                        "attributes": {"POSITION": 0, "NORMAL": 1},
                        "indices": 2,
                        "material": 0,
                        "mode": _GLTF_TRIANGLES_MODE,
                    }
                ],
            }
        ],
        "buffers": [{"byteLength": len(bin_chunk)}],
        "bufferViews": [
            {"buffer": 0, "byteOffset": 0, "byteLength": len(pos_bytes), "target": 34962},
            {
                "buffer": 0,
                "byteOffset": norm_offset,
                "byteLength": len(norm_bytes),
                "target": 34962,
            },
            {"buffer": 0, "byteOffset": idx_offset, "byteLength": len(idx_bytes), "target": 34963},
        ],
        "accessors": [
            {
                "bufferView": 0,
                "componentType": 5126,
                "count": len(verts),
                "type": "VEC3",
                "min": vmin,
                "max": vmax,
            },
            {
                "bufferView": 1,
                "componentType": 5126,
                "count": len(normals),
                "type": "VEC3",
            },
            {
                "bufferView": 2,
                "componentType": 5125,
                "count": int(faces.size),
                "type": "SCALAR",
            },
        ],
    }

    json_raw = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
    json_pad = (-len(json_raw)) % 4
    json_chunk = json_raw + (b" " * json_pad)

    total_length = 12 + 8 + len(json_chunk) + 8 + len(bin_chunk)
    header = struct.pack("<4sII", _GLB_MAGIC, _GLB_VERSION, total_length)
    out = (
        header
        + struct.pack("<II", len(json_chunk), _CHUNK_JSON)
        + json_chunk
        + struct.pack("<II", len(bin_chunk), _CHUNK_BIN)
        + bin_chunk
    )
    write_atomic(path, out)


# ---------------------------------------------------------------------------
# Slicer exports: binary STL & millimeter 3MF
# ---------------------------------------------------------------------------


def write_stl(mesh: TriangleMesh, path: Path) -> None:
    """Write a binary STL file (coordinates in millimeters, Z-up)."""
    tris = mesh.vertices[mesh.faces].astype(np.float32, copy=False)
    v0, v1, v2 = tris[:, 0], tris[:, 1], tris[:, 2]
    normals = np.cross(v1 - v0, v2 - v0)
    lens = np.linalg.norm(normals, axis=1, keepdims=True)
    normals = np.where(lens > _EPS_NORM, normals / np.where(lens > _EPS_NORM, lens, 1.0), 0.0)

    stl_dtype = np.dtype(
        [
            ("normal", "<f4", (3,)),
            ("v0", "<f4", (3,)),
            ("v1", "<f4", (3,)),
            ("v2", "<f4", (3,)),
            ("attr", "<u2"),
        ]
    )
    records = np.zeros(len(tris), dtype=stl_dtype)
    records["normal"] = normals
    records["v0"] = v0
    records["v1"] = v1
    records["v2"] = v2

    header = b"Unspent Studio 3D Print (units: mm)".ljust(80, b"\x00")[:80]
    payload = header + struct.pack("<I", len(tris)) + records.tobytes()
    write_atomic(path, payload)


def write_3mf(mesh: TriangleMesh, path: Path, *, title: str = "Unspent 3D Model") -> None:
    """Write a valid 3MF Core Specification package with explicit millimeter units."""
    verts = mesh.vertices
    faces = mesh.faces
    v_lines = [
        f'        <vertex x="{x:.4f}" y="{y:.4f}" z="{z:.4f}"/>' for x, y, z in verts.tolist()
    ]
    t_lines = [f'        <triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in faces.tolist()]
    safe_title = escape(title)
    model_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<model unit="millimeter" xml:lang="en-US" '
        'xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">\n'
        f'  <metadata name="Title">{safe_title}</metadata>\n'
        '  <metadata name="Application">Unspent Studio</metadata>\n'
        "  <resources>\n"
        '    <object id="1" type="model">\n'
        "      <mesh>\n"
        "        <vertices>\n" + "\n".join(v_lines) + "\n        </vertices>\n"
        "        <triangles>\n" + "\n".join(t_lines) + "\n        </triangles>\n"
        "      </mesh>\n"
        "    </object>\n"
        "  </resources>\n"
        "  <build>\n"
        '    <item objectid="1"/>\n'
        "  </build>\n"
        "</model>\n"
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".3mf.tmp")
    try:
        with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("[Content_Types].xml", _CONTENT_TYPES_XML)
            archive.writestr("_rels/.rels", _RELS_XML)
            archive.writestr("3D/3dmodel.model", model_xml)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


# ---------------------------------------------------------------------------
# Watertight repair, tabletop base generation & Resin / FDM print preparation
# ---------------------------------------------------------------------------


def _weld_and_clean(mesh: TriangleMesh) -> TriangleMesh:
    verts = mesh.vertices.astype(np.float64)
    faces = mesh.faces.astype(np.int32)
    diag = float(np.linalg.norm(verts.max(axis=0) - verts.min(axis=0)))
    tol = max(diag * 1e-5, 1e-7)
    quantized = np.round(verts / tol).astype(np.int64)
    _, unique_idx, inverse = np.unique(quantized, axis=0, return_index=True, return_inverse=True)
    new_verts = verts[unique_idx].astype(np.float32)
    new_faces = inverse[faces].astype(np.int32)

    valid = (
        (new_faces[:, 0] != new_faces[:, 1])
        & (new_faces[:, 1] != new_faces[:, 2])
        & (new_faces[:, 0] != new_faces[:, 2])
    )
    new_faces = new_faces[valid]
    if len(new_faces) == 0:
        raise StudioError("The mesh has no valid triangles after cleaning.")

    v0 = new_verts[new_faces[:, 0]]
    v1 = new_verts[new_faces[:, 1]]
    v2 = new_verts[new_faces[:, 2]]
    areas = 0.5 * np.linalg.norm(np.cross(v1 - v0, v2 - v0), axis=1)
    area_tol = max(diag * diag * 1e-12, 1e-14)
    new_faces = new_faces[areas > area_tol]
    if len(new_faces) == 0:
        raise StudioError("Every triangle in the mesh had zero area.")

    # Compact to only referenced vertices.
    used, compacted = np.unique(new_faces.reshape(-1), return_inverse=True)
    return TriangleMesh(new_verts[used], compacted.reshape((-1, 3)).astype(np.int32))


def _prune_small_islands(mesh: TriangleMesh, min_face_ratio: float) -> tuple[TriangleMesh, int]:
    """Drop tiny disconnected shells that would float in resin or fail on FDM."""
    n_verts = len(mesh.vertices)
    adj: list[list[int]] = [[] for _ in range(n_verts)]
    for a, b, c in mesh.faces.tolist():
        adj[a].extend((b, c))
        adj[b].extend((a, c))
        adj[c].extend((a, b))

    comp = np.full(n_verts, -1, dtype=np.int32)
    comp_id = 0
    for start in range(n_verts):
        if comp[start] != -1:
            continue
        queue: deque[int] = deque([start])
        comp[start] = comp_id
        while queue:
            u = queue.popleft()
            for v in adj[u]:
                if comp[v] == -1:
                    comp[v] = comp_id
                    queue.append(v)
        comp_id += 1

    if comp_id <= 1:
        return mesh, 0

    face_comp = comp[mesh.faces[:, 0]]
    counts = np.bincount(face_comp, minlength=comp_id)
    largest = int(counts.max())
    threshold = max(4, int(largest * min_face_ratio))
    keep_comps = {i for i, c in enumerate(counts.tolist()) if c >= threshold}
    keep_comps.add(int(counts.argmax()))
    removed = comp_id - len(keep_comps)
    if removed == 0:
        return mesh, 0

    mask = np.isin(face_comp, list(keep_comps))
    kept_faces = mesh.faces[mask]
    used, compacted = np.unique(kept_faces.reshape(-1), return_inverse=True)
    return TriangleMesh(mesh.vertices[used], compacted.reshape((-1, 3)).astype(np.int32)), removed


def _signed_volume(mesh: TriangleMesh) -> float:
    tris = mesh.vertices[mesh.faces].astype(np.float64)
    return float(np.sum(np.einsum("ij,ij->i", tris[:, 0], np.cross(tris[:, 1], tris[:, 2]))) / 6.0)


def _edge_stats(mesh: TriangleMesh) -> tuple[int, int]:
    """Return (open_boundary_edges, non_manifold_edges)."""
    f = mesh.faces
    e01 = np.sort(f[:, [0, 1]], axis=1)
    e12 = np.sort(f[:, [1, 2]], axis=1)
    e20 = np.sort(f[:, [2, 0]], axis=1)
    edges = np.vstack([e01, e12, e20])
    _, counts = np.unique(edges, axis=0, return_counts=True)
    open_edges = int(np.sum(counts == 1))
    non_manifold = int(np.sum(counts > _MANIFOLD_EDGE_USES))
    return open_edges, non_manifold


def _boundary_adjacency(mesh: TriangleMesh) -> dict[int, list[int]]:
    directed: dict[tuple[int, int], int] = defaultdict(int)
    for a, b, c in mesh.faces.tolist():
        directed[(a, b)] += 1
        directed[(b, c)] += 1
        directed[(c, a)] += 1

    next_map: dict[int, list[int]] = defaultdict(list)
    for (u, v), count in directed.items():
        if count == 1 and directed.get((v, u), 0) == 0:
            # Reverse edge to walk the hole boundary in outward winding order.
            next_map[v].append(u)
    return next_map


def _trace_hole_loop(
    start_v: int,
    first_next: int,
    next_map: dict[int, list[int]],
    visited_edges: set[tuple[int, int]],
) -> list[int] | None:
    loop = [start_v]
    curr = first_next
    visited_edges.add((start_v, first_next))
    while len(loop) <= _MAX_HOLE_LOOP:
        if curr == start_v:
            return loop if len(loop) >= _MIN_LOOP_VERTS else None
        loop.append(curr)
        candidates = [nxt for nxt in next_map.get(curr, []) if (curr, nxt) not in visited_edges]
        if not candidates:
            return None
        nxt = candidates[0]
        visited_edges.add((curr, nxt))
        curr = nxt
    return None


def _fill_small_holes(mesh: TriangleMesh) -> TriangleMesh:
    """Close small open boundary loops using fan triangulation around each loop centroid."""
    next_map = _boundary_adjacency(mesh)
    if not next_map:
        return mesh

    visited_edges: set[tuple[int, int]] = set()
    extra_verts: list[NDArray[np.float32]] = []
    extra_faces: list[tuple[int, int, int]] = []
    next_vert_idx = len(mesh.vertices)

    for start_v, targets in list(next_map.items()):
        for first_next in targets:
            if (start_v, first_next) in visited_edges:
                continue
            loop = _trace_hole_loop(start_v, first_next, next_map, visited_edges)
            if loop is None:
                continue
            center = mesh.vertices[loop].mean(axis=0).astype(np.float32)
            extra_verts.append(center)
            c_idx = next_vert_idx
            next_vert_idx += 1
            for i in range(len(loop)):
                extra_faces.append((loop[i], loop[(i + 1) % len(loop)], c_idx))

    if not extra_faces:
        return mesh
    all_verts = np.vstack([mesh.vertices, np.vstack(extra_verts)])
    all_faces = np.vstack([mesh.faces, np.array(extra_faces, dtype=np.int32)])
    return TriangleMesh(all_verts, all_faces)


def _y_up_to_z_up(mesh: TriangleMesh) -> TriangleMesh:
    """Convert glTF Y-up coordinates into slicer Z-up coordinates (det = +1)."""
    v = mesh.vertices
    rotated = np.column_stack([v[:, 0], -v[:, 2], v[:, 1]]).astype(np.float32)
    return TriangleMesh(rotated, mesh.faces.copy())


def _z_up_to_y_up(mesh: TriangleMesh) -> TriangleMesh:
    """Convert slicer Z-up coordinates back to glTF Y-up for browser 3D viewing."""
    v = mesh.vertices
    rotated = np.column_stack([v[:, 0], v[:, 2], -v[:, 1]]).astype(np.float32)
    return TriangleMesh(rotated, mesh.faces.copy())


def make_beveled_base(
    diameter_mm: float, height_mm: float = 3.0, *, segments: int = 64
) -> TriangleMesh:
    """Generate a watertight beveled tabletop D&D base sitting flat on Z = 0."""
    r_bottom = diameter_mm / 2.0
    bevel = min(0.65, r_bottom * 0.08)
    r_top = max(1.0, r_bottom - bevel)
    angles = np.linspace(0.0, 2.0 * math.pi, segments, endpoint=False)
    cos_a = np.cos(angles)
    sin_a = np.sin(angles)

    bottom_ring = np.column_stack([r_bottom * cos_a, r_bottom * sin_a, np.zeros(segments)])
    top_ring = np.column_stack([r_top * cos_a, r_top * sin_a, np.full(segments, height_mm)])
    center_bottom = np.array([[0.0, 0.0, 0.0]])
    center_top = np.array([[0.0, 0.0, height_mm]])
    verts = np.vstack([bottom_ring, top_ring, center_bottom, center_top]).astype(np.float32)

    cb = 2 * segments
    ct = 2 * segments + 1
    faces: list[tuple[int, int, int]] = []
    for i in range(segments):
        nxt = (i + 1) % segments
        b0, b1 = i, nxt
        t0, t1 = segments + i, segments + nxt
        # Bottom cap (outward normal = -Z)
        faces.append((cb, b1, b0))
        # Top cap (outward normal = +Z)
        faces.append((ct, t0, t1))
        # Beveled side wall (outward normal)
        faces.append((b0, b1, t1))
        faces.append((b0, t1, t0))
    return TriangleMesh(verts, np.array(faces, dtype=np.int32))


def _overhang_percent(mesh: TriangleMesh, threshold_deg: float) -> float:
    """Share of non-base surface area exceeding the overhang angle relative to Z-up."""
    tris = mesh.vertices[mesh.faces].astype(np.float64)
    v0, v1, v2 = tris[:, 0], tris[:, 1], tris[:, 2]
    cross = np.cross(v1 - v0, v2 - v0)
    areas = 0.5 * np.linalg.norm(cross, axis=1)
    total_area = float(areas.sum())
    if total_area <= _EPS_AREA:
        return 0.0
    nz = np.where(
        areas > _EPS_NORM, cross[:, 2] / (2.0 * np.where(areas > _EPS_NORM, areas, 1.0)), 0.0
    )
    min_z = tris[:, :, 2].min(axis=1)
    elevated = min_z > _GROUND_TOLERANCE_MM
    limit = -math.cos(math.radians(threshold_deg))
    overhang_area = float(areas[elevated & (nz < limit)].sum())
    return round(min(100.0, overhang_area / total_area * 100.0), 1)


def _edge_fan_components(
    faces: NDArray[np.int32], vid: int, cut_edge: tuple[int, int]
) -> list[list[int]]:
    """Split faces around `vid` into edge-connected fans when `cut_edge` is severed."""
    inc = [int(fi) for fi in np.flatnonzero((faces == vid).any(axis=1))]
    edge_to_faces: dict[tuple[int, int], list[int]] = defaultdict(list)
    for fi in inc:
        for raw_other in faces[fi]:
            other = int(raw_other)
            if other == vid:
                continue
            key = (vid, other) if vid < other else (other, vid)
            if key != cut_edge:
                edge_to_faces[key].append(fi)
    adj: dict[int, list[int]] = {fi: [] for fi in inc}
    for shared in edge_to_faces.values():
        if len(shared) == _MANIFOLD_EDGE_USES:
            adj[shared[0]].append(shared[1])
            adj[shared[1]].append(shared[0])
    seen: set[int] = set()
    components: list[list[int]] = []
    for start in inc:
        if start in seen:
            continue
        comp: list[int] = []
        queue = deque([start])
        seen.add(start)
        while queue:
            cur = queue.popleft()
            comp.append(cur)
            for nb in adj[cur]:
                if nb not in seen:
                    seen.add(nb)
                    queue.append(nb)
        components.append(comp)
    return components


def _sheet_average_normal(
    verts: NDArray[np.float32], faces: NDArray[np.int32], face_ids: list[int]
) -> NDArray[np.float64]:
    tris = verts[faces[face_ids]].astype(np.float64)
    normal = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0]).sum(axis=0)
    length = float(np.linalg.norm(normal))
    return np.asarray(normal / length, dtype=np.float64) if length > _EPS_NORM else np.zeros(3)


def _split_one_pinched_edge(
    verts_list: list[NDArray[np.float32]],
    verts_arr: NDArray[np.float32],
    faces: NDArray[np.int32],
    edge: tuple[int, int],
    nudge: float,
) -> bool:
    a, b = edge
    inc_edge = {
        int(fi) for fi in np.flatnonzero(((faces == a).any(axis=1)) & ((faces == b).any(axis=1)))
    }
    if len(inc_edge) <= _MANIFOLD_EDGE_USES:
        return False
    fans_a = sorted(_edge_fan_components(faces, a, edge), key=len, reverse=True)
    fans_b = _edge_fan_components(faces, b, edge)
    b_by_pair: dict[frozenset[int], list[int]] = {}
    for fan in fans_b:
        pair = frozenset(fan) & inc_edge
        if len(pair) == _MANIFOLD_EDGE_USES and pair not in b_by_pair:
            b_by_pair[pair] = fan

    changed = False
    for fan_a in fans_a[1:]:
        pair = frozenset(fan_a) & inc_edge
        fan_b = b_by_pair.get(pair)
        if fan_b is None:
            continue
        na = _sheet_average_normal(verts_arr, faces, fan_a)
        nb = _sheet_average_normal(verts_arr, faces, fan_b)
        a_new = len(verts_list)
        b_new = a_new + 1
        verts_list.append((verts_list[a].astype(np.float64) - na * nudge).astype(np.float32))
        verts_list.append((verts_list[b].astype(np.float64) - nb * nudge).astype(np.float32))
        for fi in fan_a:
            faces[fi, faces[fi] == a] = a_new
        for fi in fan_b:
            faces[fi, faces[fi] == b] = b_new
        changed = True
    return changed


def _split_pinched_edges(mesh: TriangleMesh) -> TriangleMesh:
    """Separate pinched Dual Contouring edges where two manifold sheets graze along one edge."""
    edges = np.vstack([mesh.faces[:, [0, 1]], mesh.faces[:, [1, 2]], mesh.faces[:, [2, 0]]])
    edges.sort(axis=1)
    unique_edges, counts = np.unique(edges, axis=0, return_counts=True)
    bad_edges = unique_edges[counts > _MANIFOLD_EDGE_USES]
    if len(bad_edges) == 0 or len(bad_edges) > _MAX_PINCH_EDGES:
        return mesh

    low, high = mesh.bounds
    diag = float(np.linalg.norm(high.astype(np.float64) - low.astype(np.float64)))
    nudge = max(diag * _PINCH_SEPARATION_REL, _EPS_HEIGHT)
    verts_list = [row.copy() for row in mesh.vertices]
    faces = mesh.faces.copy()
    changed = False
    for raw_a, raw_b in bad_edges:
        edge = (int(raw_a), int(raw_b))
        verts_arr = np.asarray(verts_list, dtype=np.float32)
        if _split_one_pinched_edge(verts_list, verts_arr, faces, edge, nudge):
            changed = True
    if not changed:
        return mesh
    candidate = TriangleMesh(np.asarray(verts_list, dtype=np.float32), faces)
    open_before, non_before = _edge_stats(mesh)
    open_after, non_after = _edge_stats(candidate)
    if open_after <= open_before and non_after < non_before:
        return candidate
    return mesh


def _clean_and_orient(
    source_glb: Path, printer: Literal["resin", "fdm"], config: PrintConfig
) -> tuple[TriangleMesh, int]:
    mesh = _y_up_to_z_up(_weld_and_clean(read_glb(source_glb)))
    removed_islands = 0
    if config.remove_floating_islands:
        ratio = _FDM_ISLAND_RATIO if printer == "fdm" else _RESIN_ISLAND_RATIO
        mesh, removed_islands = _prune_small_islands(mesh, ratio)
    if _signed_volume(mesh) < 0:
        mesh = TriangleMesh(mesh.vertices, mesh.faces[:, [0, 2, 1]].copy())
    open_before, non_manifold_before = _edge_stats(mesh)
    if open_before > 0:
        mesh = _fill_small_holes(mesh)
        _, non_manifold_before = _edge_stats(mesh)
    if non_manifold_before > 0:
        mesh = _split_pinched_edges(mesh)
    return mesh, removed_islands


def _refine_dominant_normal(
    down_normals: NDArray[np.float64], down_areas: NDArray[np.float64]
) -> NDArray[np.float64] | None:
    """Iteratively refine the area-weighted dominant normal of downward bottom faces."""
    w_norm = (down_normals * down_areas[:, None]).sum(axis=0)
    w_len = float(np.linalg.norm(w_norm))
    if w_len <= _EPS_NORM:
        return None
    w_norm = np.asarray(w_norm / w_len, dtype=np.float64)
    for _ in range(_LEVEL_ITERS):
        inliers = (down_normals @ w_norm) > _LEVEL_ALIGN_DOT
        if int(inliers.sum()) < _LEVEL_MIN_TRIS:
            break
        candidate = (down_normals[inliers] * down_areas[inliers, None]).sum(axis=0)
        c_len = float(np.linalg.norm(candidate))
        if c_len <= _EPS_NORM:
            break
        w_norm = np.asarray(candidate / c_len, dtype=np.float64)
    return w_norm


def _detect_bottom_plane_normal(mesh: TriangleMesh) -> NDArray[np.float64] | None:
    """Return the dominant outward normal of a flat sculpted base near the bottom, if any."""
    verts = mesh.vertices.astype(np.float64)
    low, high = verts.min(axis=0), verts.max(axis=0)
    ext = high - low
    height, bbox_xy_area = float(ext[2]), float(ext[0] * ext[1])
    if height <= _EPS_HEIGHT or bbox_xy_area <= _EPS_AREA:
        return None

    tris = verts[mesh.faces]
    v0, v1, v2 = tris[:, 0], tris[:, 1], tris[:, 2]
    cross = np.cross(v1 - v0, v2 - v0)
    areas = 0.5 * np.linalg.norm(cross, axis=1)
    safe_denom = np.where(areas > _EPS_NORM, 2.0 * areas, 1.0)
    normals = cross / safe_denom[:, None]
    centers = (v0 + v1 + v2) / 3.0

    band_z = float(low[2]) + height * _LEVEL_BOTTOM_BAND
    down_idx = np.flatnonzero(
        (areas > _EPS_NORM) & (centers[:, 2] <= band_z) & (normals[:, 2] < _LEVEL_DOWN_DOT)
    )
    if len(down_idx) < _LEVEL_MIN_TRIS:
        return None

    w_norm = _refine_dominant_normal(normals[down_idx], areas[down_idx])
    if w_norm is None:
        return None

    strict_idx = down_idx[(normals[down_idx] @ w_norm) > _LEVEL_STRICT_DOT]
    if len(strict_idx) < _LEVEL_MIN_TRIS:
        return None
    proj = centers[strict_idx] @ (-w_norm)
    ref = float(np.percentile(proj, _LEVEL_PLANE_PERCENTILE))
    flat_idx = strict_idx[np.abs(proj - ref) <= height * _LEVEL_PLANE_BAND]
    if len(flat_idx) < _LEVEL_MIN_TRIS or float(areas[flat_idx].sum()) < (
        bbox_xy_area * _LEVEL_MIN_AREA_RATIO
    ):
        return None
    flat_norm = (normals[flat_idx] * areas[flat_idx, None]).sum(axis=0)
    f_len = float(np.linalg.norm(flat_norm))
    return np.asarray(flat_norm / f_len, dtype=np.float64) if f_len > _EPS_NORM else None


def _rotation_to_z_up(src_up: NDArray[np.float64]) -> NDArray[np.float64]:
    """Build the minimal 3x3 Rodrigues rotation aligning unit vector `src_up` to +Z."""
    dst = np.array([0.0, 0.0, 1.0], dtype=np.float64)
    axis = np.cross(src_up, dst)
    s = float(np.linalg.norm(axis))
    c = float(np.dot(src_up, dst))
    if s <= _EPS_NORM:
        return np.eye(3, dtype=np.float64)
    u = axis / s
    skew = np.array(
        [[0.0, -u[2], u[1]], [u[2], 0.0, -u[0]], [-u[1], u[0], 0.0]],
        dtype=np.float64,
    )
    return np.asarray(np.eye(3, dtype=np.float64) + s * skew + (1.0 - c) * (skew @ skew))


def _level_flat_bottom(mesh: TriangleMesh) -> TriangleMesh:
    """Level a miniature whose flat sculpted base is tilted slightly from camera elevation."""
    bottom_norm = _detect_bottom_plane_normal(mesh)
    if bottom_norm is None:
        return mesh
    src_up = -bottom_norm
    tilt_deg = math.degrees(math.acos(max(-1.0, min(1.0, float(src_up[2])))))
    if not (_LEVEL_MIN_TILT_DEG <= tilt_deg <= _LEVEL_MAX_TILT_DEG):
        return mesh
    rot = _rotation_to_z_up(src_up)
    rotated = (mesh.vertices.astype(np.float64) @ rot.T).astype(np.float32)
    return TriangleMesh(rotated, mesh.faces)


def _scale_and_base(
    mesh: TriangleMesh, printer: Literal["resin", "fdm"], config: PrintConfig
) -> tuple[TriangleMesh, NDArray[np.float32], float]:
    if config.flatten_bottom:
        mesh = _level_flat_bottom(mesh)
    target_height = PRINT_SCALE_HEIGHTS_MM.get(config.scale_preset, config.height_mm)
    low, high = mesh.bounds
    current_height = float(high[2] - low[2])
    if current_height <= _EPS_HEIGHT:
        raise StudioError("The 3D mesh has zero height and cannot be scaled.")
    verts = mesh.vertices.astype(np.float64) * (target_height / current_height)

    low_s, high_s = verts.min(axis=0), verts.max(axis=0)
    center_xy = (low_s[:2] + high_s[:2]) / 2.0
    verts[:, 0] -= center_xy[0]
    verts[:, 1] -= center_xy[1]
    verts[:, 2] -= low_s[2]

    if printer == "fdm" and config.flatten_bottom and config.base_preset is PrintBasePreset.NONE:
        verts[verts[:, 2] < _GROUND_TOLERANCE_MM, 2] = 0.0

    figurine = TriangleMesh(verts.astype(np.float32), mesh.faces)
    fig_extents = figurine.extents
    if config.base_preset is PrintBasePreset.NONE:
        return figurine, fig_extents, target_height

    diameter = PRINT_BASE_DIAMETERS_MM[config.base_preset]
    base = make_beveled_base(diameter, config.base_height_mm)
    lifted = figurine.vertices.copy()
    lifted[:, 2] += max(0.0, config.base_height_mm - _BASE_OVERLAP_MM)
    return merge_meshes([base, TriangleMesh(lifted, figurine.faces)]), fig_extents, target_height


def _diagnose_resin(
    target_height: float,
    min_xy: float,
    volume_cm3: float,
) -> tuple[Literal["low", "medium", "high"], list[str], list[str]]:
    warnings: list[str] = []
    tips: list[str] = [
        "Tilt 30-45 deg backward in Lychee/Chitubox with light supports on weapons and chin."
    ]
    if target_height <= _RESIN_SLENDER_HEIGHT_MM and min_xy < _RESIN_SLENDER_WIDTH_MM:
        thin_risk: Literal["low", "medium", "high"] = "medium"
        warnings.append(
            "At 28-32 mm scale, thin weapons, capes or ankles (< 0.8 mm) can snap during "
            "support removal."
        )
    else:
        thin_risk = "low"
    if volume_cm3 > _RESIN_HOLLOW_VOLUME_CM3 or target_height >= _RESIN_HOLLOW_HEIGHT_MM:
        tips.append(
            "Large volume: hollow to 2.0 mm walls with two drain holes at the bottom to save resin."
        )
    return thin_risk, warnings, tips


def _diagnose_fdm(
    target_height: float,
    config: PrintConfig,
    overhang_pct: float,
) -> tuple[Literal["low", "medium", "high"], float, list[str], list[str]]:
    warnings: list[str] = []
    tips: list[str] = []
    recommended_nozzle = (
        _FDM_FINE_NOZZLE_MM if target_height <= _FDM_FINE_NOZZLE_HEIGHT_MM else _FDM_STD_NOZZLE_MM
    )
    if target_height <= _FDM_FINE_NOZZLE_HEIGHT_MM and config.nozzle_mm >= _FDM_STD_NOZZLE_MM:
        thin_risk: Literal["low", "medium", "high"] = "high"
        warnings.append(
            f"At {target_height:.0f} mm height, a 0.4 mm FDM nozzle loses fine weapons and "
            "facial detail - switch to a 0.2 mm nozzle or scale to >= 50 mm."
        )
    elif target_height <= _FDM_FINE_NOZZLE_HEIGHT_MM:
        thin_risk = "medium"
        tips.append(
            "0.2 mm nozzle selected: use 0.08 mm layer height, 3 walls, and slow outer walls."
        )
    else:
        thin_risk = "low"
        layer = "0.08" if config.nozzle_mm <= _FDM_FINE_NOZZLE_MM else "0.12"
        tips.append(
            f"{config.nozzle_mm:g} mm nozzle at {layer} mm layer height with 3 walls works well "
            "at this scale."
        )
    if overhang_pct >= _FDM_TREE_SUPPORT_OVERHANG_PCT:
        tips.append("Enable Organic / Tree supports (touching build plate only) for overhangs.")
    return thin_risk, recommended_nozzle, warnings, tips


def _write_preview_glb(
    final_mesh: TriangleMesh, printer: Literal["resin", "fdm"], preview_glb_out: Path
) -> None:
    preview_mesh = _z_up_to_y_up(final_mesh)
    p_low, p_high = preview_mesh.bounds
    p_h = float(p_high[1] - p_low[1])
    if p_h > _EPS_HEIGHT:
        pv = preview_mesh.vertices.astype(np.float64)
        pv[:, 0] -= (p_low[0] + p_high[0]) / 2.0
        pv[:, 2] -= (p_low[2] + p_high[2]) / 2.0
        pv[:, 1] -= p_low[1]
        pv /= p_h
        preview_mesh = TriangleMesh(pv.astype(np.float32), preview_mesh.faces)
    preview_color = (0.64, 0.68, 0.72) if printer == "resin" else (0.80, 0.75, 0.67)
    write_glb(preview_mesh, preview_glb_out, color=preview_color, metallic=0.05, roughness=0.58)


def prepare_for_print(
    source_glb: Path,
    *,
    mode: MeshOutputMode,
    config: PrintConfig,
    stl_out: Path,
    threemf_out: Path,
    preview_glb_out: Path,
    title: str,
) -> MeshPrintReport:
    """Clean, scale, base, diagnose and export a generated GLB for Resin or FDM printing."""
    printer: Literal["resin", "fdm"] = "fdm" if mode is MeshOutputMode.PRINT_FDM else "resin"
    cleaned, removed_islands = _clean_and_orient(source_glb, printer, config)
    final_mesh, fig_extents, target_height = _scale_and_base(cleaned, printer, config)

    open_edges, non_manifold_edges = _edge_stats(final_mesh)
    watertight = open_edges == 0 and non_manifold_edges == 0
    dims = final_mesh.extents
    dimensions_mm = (round(float(dims[0]), 1), round(float(dims[1]), 1), round(float(dims[2]), 1))
    volume_cm3 = round(abs(_signed_volume(final_mesh)) / 1000.0, 2)

    if printer == "resin":
        weight_g = round(volume_cm3 * _RESIN_DENSITY_G_CM3, 1)
        overhang_pct = _overhang_percent(final_mesh, _RESIN_OVERHANG_DEG)
        thin_risk, warnings, tips = _diagnose_resin(
            target_height, float(min(fig_extents[0], fig_extents[1])), volume_cm3
        )
        recommended_nozzle: float | None = None
    else:
        weight_g = round(volume_cm3 * _FDM_PLA_DENSITY_G_CM3 * _FDM_MINI_FILL_FACTOR, 1)
        overhang_pct = _overhang_percent(final_mesh, _FDM_OVERHANG_DEG)
        thin_risk, recommended_nozzle, warnings, tips = _diagnose_fdm(
            target_height, config, overhang_pct
        )

    if not watertight:
        warnings.append(
            f"Mesh has {open_edges} open edge(s) and {non_manifold_edges} non-manifold edge(s); "
            "run your slicer's auto-repair if prompted."
        )
    if removed_islands > 0:
        tips.append(f"Removed {removed_islands} small floating island(s) automatically.")

    write_stl(final_mesh, stl_out)
    write_3mf(final_mesh, threemf_out, title=title)
    _write_preview_glb(final_mesh, printer, preview_glb_out)

    return MeshPrintReport(
        printer=printer,
        watertight=watertight,
        triangle_count=len(final_mesh.faces),
        vertex_count=len(final_mesh.vertices),
        dimensions_mm=dimensions_mm,
        volume_cm3=volume_cm3,
        estimated_weight_g=weight_g,
        open_edges=open_edges,
        non_manifold_edges=non_manifold_edges,
        removed_islands=removed_islands,
        overhang_percent=overhang_pct,
        thin_feature_risk=thin_risk,
        recommended_nozzle_mm=recommended_nozzle,
        warnings=warnings,
        tips=tips,
    )


# ---------------------------------------------------------------------------
# Procedural watertight D&D miniature placeholder (for simulated / demo mode)
# ---------------------------------------------------------------------------


def _box_mesh(
    center: tuple[float, float, float],
    size: tuple[float, float, float],
    *,
    rot_z_deg: float = 0.0,
) -> TriangleMesh:
    hx, hy, hz = size[0] / 2.0, size[1] / 2.0, size[2] / 2.0
    local = np.array(
        [
            [-hx, -hy, -hz],
            [hx, -hy, -hz],
            [hx, hy, -hz],
            [-hx, hy, -hz],
            [-hx, -hy, hz],
            [hx, -hy, hz],
            [hx, hy, hz],
            [-hx, hy, hz],
        ],
        dtype=np.float64,
    )
    if rot_z_deg:
        rad = math.radians(rot_z_deg)
        c, s = math.cos(rad), math.sin(rad)
        rot = np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])
        local = local @ rot.T
    verts = (local + np.array(center, dtype=np.float64)).astype(np.float32)
    faces = np.array(
        [
            [0, 2, 1],
            [0, 3, 2],
            [4, 5, 6],
            [4, 6, 7],
            [0, 1, 5],
            [0, 5, 4],
            [2, 3, 7],
            [2, 7, 6],
            [0, 4, 7],
            [0, 7, 3],
            [1, 2, 6],
            [1, 6, 5],
        ],
        dtype=np.int32,
    )
    return TriangleMesh(verts, faces)


def _cylinder_mesh(
    center_bottom: tuple[float, float, float],
    r_bottom: float,
    r_top: float,
    height: float,
    *,
    segments: int = 24,
) -> TriangleMesh:
    angles = np.linspace(0.0, 2.0 * math.pi, segments, endpoint=False)
    cx, cy, cz = center_bottom
    bot = np.column_stack(
        [cx + r_bottom * np.cos(angles), cy + r_bottom * np.sin(angles), np.full(segments, cz)]
    )
    top = np.column_stack(
        [cx + r_top * np.cos(angles), cy + r_top * np.sin(angles), np.full(segments, cz + height)]
    )
    verts = np.vstack([bot, top, [[cx, cy, cz]], [[cx, cy, cz + height]]]).astype(np.float32)
    cb, ct = 2 * segments, 2 * segments + 1
    faces: list[tuple[int, int, int]] = []
    for i in range(segments):
        nxt = (i + 1) % segments
        faces.append((cb, nxt, i))
        faces.append((ct, segments + i, segments + nxt))
        faces.append((i, nxt, segments + nxt))
        faces.append((i, segments + nxt, segments + i))
    return TriangleMesh(verts, np.array(faces, dtype=np.int32))


def make_placeholder_figurine(seed: int = 0) -> TriangleMesh:
    """Build a watertight stylized tabletop adventurer figurine (glTF Y-up) for simulated mode."""
    # Construct in Z-up then convert to glTF Y-up so it matches real ComfyUI SaveGLB outputs.
    stance = 0.02 * ((seed % 5) - 2)
    parts = [
        # Boots & legs (planted cleanly on Z = 0)
        _cylinder_mesh((-0.11, 0.0, 0.0), 0.085, 0.072, 0.42),
        _cylinder_mesh((0.11, 0.0, 0.0), 0.085, 0.072, 0.42),
        # Tunic & cuirass torso
        _cylinder_mesh((0.0, 0.0, 0.36), 0.19, 0.16, 0.24),
        _box_mesh((0.0, 0.0, 0.68), (0.34, 0.22, 0.30)),
        # Pauldrons (heroic scale shoulders)
        _cylinder_mesh((-0.22, 0.0, 0.70), 0.10, 0.08, 0.14),
        _cylinder_mesh((0.22, 0.0, 0.70), 0.10, 0.08, 0.14),
        # Arms
        _cylinder_mesh((-0.24, 0.02, 0.48), 0.06, 0.07, 0.26),
        _cylinder_mesh((0.24, 0.04, 0.48), 0.06, 0.07, 0.26),
        # Helmeted head & crest
        _cylinder_mesh((0.0, 0.0, 0.84), 0.11, 0.10, 0.18),
        _box_mesh((0.0, 0.0, 1.03), (0.06, 0.20, 0.09)),
        # Flowing cloak joined cleanly to the back for printability
        _box_mesh((0.0, -0.14, 0.44), (0.36, 0.08, 0.72)),
        # Kite shield on left arm
        _box_mesh((-0.30, 0.10, 0.56), (0.07, 0.24, 0.34), rot_z_deg=14.0),
        # Broadsword (heroic-scale thick blade so it stays printable!)
        _box_mesh((0.28 + stance, 0.12, 0.52), (0.16, 0.05, 0.05)),
        _box_mesh((0.28 + stance, 0.12, 0.78), (0.06, 0.035, 0.48)),
    ]
    return _z_up_to_y_up(merge_meshes(parts))


def validate_reference_image(path: Path) -> str:
    """Confirm `path` is a readable PNG/JPEG/WebP image and return its canonical extension."""
    from PIL import Image, UnidentifiedImageError  # noqa: PLC0415

    extensions = {"PNG": ".png", "JPEG": ".jpg", "WEBP": ".webp"}
    try:
        with Image.open(path) as img:
            fmt = (img.format or "").upper()
            img.verify()
    except (UnidentifiedImageError, OSError) as error:
        raise StudioError(
            f"{path.name} is not a readable image file.",
            hint="Upload a PNG, JPEG, or WebP photograph.",
        ) from error
    ext = extensions.get(fmt)
    if ext is None:
        raise StudioError(
            f"Unsupported image format '{fmt or 'unknown'}'.",
            hint="Upload a PNG, JPEG, or WebP photograph.",
        )
    return ext
