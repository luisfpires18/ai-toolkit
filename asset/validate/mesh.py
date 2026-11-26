"""Mesh, transform, bounds, material and topology checks, plus triangle counts and fingerprints."""
import hashlib
import math

import bmesh
import bpy
from mathutils import Vector

from ..materials import principled


def _depsgraph():
    return bpy.context.evaluated_depsgraph_get()


def _mesh(obj):
    """Evaluated mesh copy; free it with obj.evaluated_get(depsgraph).to_mesh_clear()."""
    return obj.evaluated_get(_depsgraph()).to_mesh()


def _local_bounds(obj):
    corners = [Vector(c) for c in obj.evaluated_get(_depsgraph()).bound_box]
    return (Vector([min(c[i] for c in corners) for i in range(3)]),
            Vector([max(c[i] for c in corners) for i in range(3)]))


def mesh_issues(obj, closed=True):
    """Topology: open or non-manifold edges (when closed), mixed winding, inside-out normals, loose or duplicate
    vertices, zero-area faces."""
    bm = bmesh.new()
    bm.from_object(obj, _depsgraph())
    try:
        found = {
            "non-manifold or open edges": sum(not e.is_manifold for e in bm.edges) if closed else 0,
            "edges between faces of opposite winding": sum(e.is_manifold and not e.is_contiguous for e in bm.edges),
            "loose vertices": sum(not v.link_faces for v in bm.verts),
            "loose edges": sum(not e.link_faces for e in bm.edges),
            "zero-area faces": sum(f.calc_area() < 1e-12 for f in bm.faces),
            "duplicate vertices": len(bmesh.ops.find_doubles(bm, verts=bm.verts, dist=1e-6)["targetmap"]),
        }
        issues = [f"{n} {what}" for what, n in found.items() if n]
        if closed and bm.faces and bm.calc_volume(signed=True) <= 0:
            issues.append("normals point inward (volume is not positive)")
        return issues
    finally:
        bm.free()


def transform_issues(obj):
    """Rotation, scale and location applied (identity transform, no parent), so engines import what was modelled."""
    issues = [f"parented to {obj.parent.name}"] if obj.parent else []
    matrix = obj.evaluated_get(_depsgraph()).matrix_world
    if matrix.determinant() < 0:
        issues.append("mirrored (negative scale)")
    if matrix.to_quaternion().angle > 1e-5:
        issues.append(f"unapplied rotation of {math.degrees(matrix.to_quaternion().angle):.3f} degrees")
    if (matrix.to_scale() - Vector((1.0, 1.0, 1.0))).length > 1e-5:
        issues.append(f"unapplied scale {tuple(round(s, 5) for s in matrix.to_scale())}")
    if matrix.translation.length > 1e-6:
        issues.append(f"origin at {tuple(round(t, 5) for t in matrix.translation)}, not the world origin")
    return issues


def bounds_issues(obj, lo, hi, tolerance=0.001):
    """Local bounding box must span lo..hi (metres): this pins the dimensions and where the pivot sits."""
    got_lo, got_hi = _local_bounds(obj)
    issues = []
    for label, want, got in (("min", lo, got_lo), ("max", hi, got_hi)):
        for axis, w, g in zip("XYZ", want, got):
            if abs(w - g) > tolerance:
                issues.append(f"bounds {label} {axis} is {g:.4f} m, expected {w:.4f} ± {tolerance} m")
    return issues


def pbr_issues(mat):
    """Physically plausible Principled values (the ones exporters read): metallic 0 or 1, metals at least as bright
    as measured metals, non-metal albedo inside sRGB 30-240 (linear luminance 0.013-0.87), roughness above 0.02."""
    bsdf = principled(mat)
    if bsdf is None:
        return ["no Principled BSDF"]
    r, g, b, _ = bsdf.inputs["Base Color"].default_value
    metallic, roughness = bsdf.inputs["Metallic"].default_value, bsdf.inputs["Roughness"].default_value
    luminance = 0.2126 * r + 0.7152 * g + 0.0722 * b
    issues = []
    if 0.05 < metallic < 0.95:
        issues.append(f"metallic {metallic:.2f}: use 0 or 1")
    elif metallic >= 0.95 and luminance < 0.45:
        issues.append(f"metal base colour luminance {luminance:.3f}: measured metals are 0.45 or more")
    elif metallic <= 0.05 and not 0.013 <= luminance <= 0.87:
        issues.append(f"albedo luminance {luminance:.3f} outside 0.013-0.87")
    if roughness < 0.02:
        issues.append(f"roughness {roughness:.3f}: a perfect mirror")
    return issues


def material_issues(obj, required=()):
    """Every slot holds a material and is used, faces only use existing slots, required names exist, and each
    material passes pbr_issues."""
    slots = [s.material for s in obj.material_slots]
    if not slots:
        return ["no materials"]
    mesh = _mesh(obj)
    used = {p.material_index for p in mesh.polygons}
    obj.evaluated_get(_depsgraph()).to_mesh_clear()
    issues = [f"slot {i} is empty" for i, m in enumerate(slots) if m is None]
    issues += [f"faces use slot {i}, which does not exist" for i in sorted(used) if i >= len(slots)]
    issues += [f"slot {i} ({slots[i].name if slots[i] else 'empty'}) is unused"
               for i in range(len(slots)) if i not in used]
    names = {m.name for m in slots if m}
    issues += [f"missing material {name}" for name in required if name not in names]
    issues += [f"{m.name}: {problem}" for m in dict.fromkeys(m for m in slots if m) for problem in pbr_issues(m)]
    return issues


def shell_count(obj):
    """How many separate pieces of surface the mesh is in. A row of rivets is many; a carved plate should be one."""
    bm = bmesh.new()
    bm.from_object(obj, _depsgraph())
    try:
        seen, shells = set(), 0
        for face in bm.faces:
            if face.index in seen:
                continue
            shells += 1
            queue = [face]
            seen.add(face.index)
            while queue:  # walk the faces reachable across shared edges
                current = queue.pop()
                for edge in current.edges:
                    for linked in edge.link_faces:
                        if linked.index not in seen:
                            seen.add(linked.index)
                            queue.append(linked)
        return shells
    finally:
        bm.free()


def shell_issues(obj, expected=None):
    """How many pieces the mesh is in, against what the build expects. A carve that splits a part in two, or
    leaves a crumb behind, shows up here and nowhere else."""
    count = shell_count(obj)
    if expected is None:
        return []
    return [] if count == expected else [f"{count} separate pieces, expected {expected}"]


def interior_face_issues(obj):
    """Faces sealed inside the mesh, the classic leftover of a boolean or of welding two solids together.

    An interior face is one whose every edge has more than two faces on it: the surface closes over itself there.
    Nothing outside can see it, it renders as nothing, and it breaks an engine's normals and lightmaps.
    """
    bm = bmesh.new()
    bm.from_object(obj, _depsgraph())
    try:
        interior = [face for face in bm.faces
                    if face.edges and all(len(edge.link_faces) > 2 for edge in face.edges)]
        return [f"{len(interior)} faces are sealed inside the mesh"] if interior else []
    finally:
        bm.free()


def ngon_issues(obj, max_sides=4):
    """Polygons with more sides than an engine or a bevel copes with. A boolean leaves them routinely."""
    mesh = _mesh(obj)
    try:
        ngons = [p.index for p in mesh.polygons if len(p.vertices) > max_sides]
        if not ngons:
            return []
        worst = max(len(mesh.polygons[i].vertices) for i in ngons)
        return [f"{len(ngons)} polygons have more than {max_sides} sides, the largest {worst}"]
    finally:
        obj.evaluated_get(_depsgraph()).to_mesh_clear()


def triangle_count(obj):
    mesh = _mesh(obj)
    mesh.calc_loop_triangles()
    count = len(mesh.loop_triangles)
    obj.evaluated_get(_depsgraph()).to_mesh_clear()
    return count


def budget_issues(obj, max_triangles):
    count = triangle_count(obj)
    return [f"{count} triangles, budget {max_triangles}"] if count > max_triangles else []


def fingerprint(obj, decimals=5):
    """SHA-256 of the evaluated mesh: vertex positions rounded to decimals, faces and material indices.
    Equal across runs when the build is reproducible (FBX and .blend bytes are not: they hold timestamps)."""
    mesh = _mesh(obj)
    digest = hashlib.sha256()
    for v in mesh.vertices:
        digest.update(" ".join(f"{round(c, decimals) + 0.0:.{decimals}f}" for c in v.co).encode())
    for p in mesh.polygons:
        digest.update(f"{p.material_index}:{tuple(p.vertices)}".encode())
    obj.evaluated_get(_depsgraph()).to_mesh_clear()
    return digest.hexdigest()


def stats(obj):
    """Facts for reports: triangles, vertices, bounds, dimensions, materials and fingerprint."""
    lo, hi = _local_bounds(obj)
    mesh = _mesh(obj)
    vertices = len(mesh.vertices)
    obj.evaluated_get(_depsgraph()).to_mesh_clear()
    return {"triangles": triangle_count(obj), "vertices": vertices,
            "bounds": [[round(c, 5) for c in lo], [round(c, 5) for c in hi]],
            "dimensions": [round(c, 5) for c in hi - lo],
            "materials": [s.material.name for s in obj.material_slots if s.material],
            "fingerprint": fingerprint(obj)}


def triangle_quality_issues(obj, min_angle=1.0):
    """Polygons that are not triangles, and triangles with an inner angle under min_angle degrees: slivers shade
    badly and cost rasterisation for no visible area. Reads the evaluated mesh."""
    mesh = _mesh(obj)
    try:
        mesh.calc_loop_triangles()
        polygons = sum(len(p.vertices) != 3 for p in mesh.polygons)
        slivers = 0
        for tri in mesh.loop_triangles:
            a, b, c = (mesh.vertices[i].co for i in tri.vertices)
            angles = []
            for p, q, r in ((a, b, c), (b, c, a), (c, a, b)):
                u, v = q - p, r - p
                angles.append(math.degrees(u.angle(v, 0.0)) if u.length and v.length else 0.0)
            slivers += min(angles) < min_angle
    finally:
        obj.evaluated_get(_depsgraph()).to_mesh_clear()
    issues = [f"{polygons} polygons are not triangles"] if polygons else []
    return issues + ([f"{slivers} triangles have an angle under {min_angle:g} degrees"] if slivers else [])
