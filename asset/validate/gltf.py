"""GLB checks against the mesh it was exported from."""
import struct
from pathlib import Path

from mathutils import Vector

from .mesh import _depsgraph, _local_bounds, _mesh


def _read_glb(path):
    """(json, binary chunk) of a GLB file."""
    import json
    import struct

    raw = Path(path).read_bytes()
    if len(raw) < 20:
        raise ValueError(f"{Path(path).name} is not a glTF 2.0 binary")
    magic, version, _length = struct.unpack_from("<4sII", raw, 0)
    if magic != b"glTF" or version != 2:
        raise ValueError(f"{Path(path).name} is not a glTF 2.0 binary")
    size, _kind = struct.unpack_from("<I4s", raw, 12)
    data = json.loads(raw[20:20 + size])
    binary = b""
    offset = 20 + size
    if offset + 8 <= len(raw):
        bsize, bkind = struct.unpack_from("<I4s", raw, offset)
        if bkind == b"BIN\x00":
            binary = raw[offset + 8:offset + 8 + bsize]
    return data, binary


def _accessor(data, binary, index):
    """An accessor's values: a list of tuples, or of numbers for scalars."""
    import struct

    acc = data["accessors"][index]
    view = data["bufferViews"][acc["bufferView"]]
    width = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[acc["type"]]
    code, size = {5121: ("B", 1), 5123: ("H", 2), 5125: ("I", 4), 5126: ("f", 4)}[acc["componentType"]]
    stride = view.get("byteStride") or size * width
    start = view.get("byteOffset", 0) + acc.get("byteOffset", 0)
    values = [struct.unpack_from(f"<{width}{code}", binary, start + i * stride) for i in range(acc["count"])]
    return [v[0] for v in values] if width == 1 else values


def _triangles_per_material(obj):
    mesh = _mesh(obj)
    try:
        mesh.calc_loop_triangles()
        counts = {}
        for tri in mesh.loop_triangles:
            slot = obj.material_slots[tri.material_index].material \
                if tri.material_index < len(obj.material_slots) else None
            key = slot.name if slot else None
            counts[key] = counts.get(key, 0) + 1
        return counts, bool(mesh.uv_layers)
    finally:
        obj.evaluated_get(_depsgraph()).to_mesh_clear()


def gltf_issues(path, obj, tolerance=1e-4):
    """Read a GLB back (no import) and compare it with obj: glTF 2.0; a mesh node named like obj with an identity
    transform; the same triangles per material; bounds equal to Blender's under (x, y, z) -> (x, z, -y); NORMAL on
    every primitive, unit length and facing the way each triangle winds; TEXCOORD_0 when obj has UVs."""
    try:
        data, binary = _read_glb(path)
    except (OSError, ValueError) as error:
        return [str(error)]
    try:
        return _gltf_issues(data, binary, obj, tolerance)
    except (KeyError, IndexError, TypeError, struct.error) as error:
        return [f"{Path(path).name} is malformed: {error!r}"]


def _gltf_issues(data, binary, obj, tolerance):
    node = next((n for n in data.get("nodes", []) if n.get("name") == obj.name and "mesh" in n), None)
    if node is None:
        return [f"no mesh node named {obj.name}"]
    issues = []
    identity = {"translation": [0, 0, 0], "rotation": [0, 0, 0, 1], "scale": [1, 1, 1]}
    moved = [k for k, v in identity.items() if k in node and any(abs(a - b) > 1e-6 for a, b in zip(node[k], v))]
    if "matrix" in node or moved:
        issues.append(f"node {obj.name} has a transform ({', '.join(moved) or 'matrix'}), expected identity")
    want, has_uv = _triangles_per_material(obj)
    materials = [m.get("name") for m in data.get("materials", [])]
    got, points, flipped, bad_length = {}, [], 0, 0
    for prim in data["meshes"][node["mesh"]]["primitives"]:
        attributes = prim.get("attributes", {})
        name = materials[prim["material"]] if "material" in prim else None
        positions = _accessor(data, binary, attributes["POSITION"])
        indices = _accessor(data, binary, prim["indices"]) if "indices" in prim else list(range(len(positions)))
        if indices and max(indices) >= len(positions):
            issues.append(f"the {name} primitive indexes past its {len(positions)} vertices")
            continue
        got[name] = got.get(name, 0) + len(indices) // 3
        points += positions
        if "NORMAL" not in attributes:
            issues.append(f"the {name} primitive has no NORMAL")
        else:
            normals = [Vector(n) for n in _accessor(data, binary, attributes["NORMAL"])]
            bad_length += sum(abs(n.length - 1.0) > 1e-3 for n in normals)
            for i in range(0, len(indices) - 2, 3):
                corner = indices[i:i + 3]
                a, b, c = (Vector(positions[k]) for k in corner)
                face = (b - a).cross(c - a)
                if face.length > 1e-12 and face.dot(normals[corner[0]] + normals[corner[1]] + normals[corner[2]]) < 0:
                    flipped += 1
        if has_uv and "TEXCOORD_0" not in attributes:
            issues.append(f"the {name} primitive has no TEXCOORD_0")
    if got != want:
        issues.append(f"triangles per material are {got} in the file, {want} in Blender")
    if bad_length:
        issues.append(f"{bad_length} normals are not unit length")
    if flipped:
        issues.append(f"{flipped} triangles have normals facing against their winding")
    if points:
        lo, hi = _local_bounds(obj)
        want_box = [lo.x, lo.z, -hi.y, hi.x, hi.z, -lo.y]
        got_box = [min(p[i] for p in points) for i in range(3)] + [max(p[i] for p in points) for i in range(3)]
        if any(abs(a - b) > tolerance for a, b in zip(got_box, want_box)):
            issues.append(f"bounds {[round(v, 5) for v in got_box]} in the file, expected "
                          f"{[round(v, 5) for v in want_box]} (Blender x, z, -y; min then max)")
    return issues
