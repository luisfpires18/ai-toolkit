"""Shared repairs for generated meshes, whatever the provider, and splitting a mesh into components.

Each repair edits the object's own mesh in place (apply modifiers first: geometry.apply_modifiers) and returns a
report of what changed: {"repair": name, "status": "PASS" or "FAIL", "faces_before": n, "faces_after": n, ...}.
A repair that would delete more than max_deleted of the faces (default MAX_DELETED) changes nothing and reports
FAIL: a repair on the Bastion deleted 408 faces and tore the mesh. Which repairs run for which provider is the
recipe's choice, not this module's. Checks: validate.fused_surface_issues, validate.mesh_issues.
"""
from contextlib import contextmanager

import bmesh
import bpy

from .validate.fused import _shells, fused_surface_issues, fused_surfaces  # noqa: F401 (re-exported)

MAX_DELETED = 0.25


@contextmanager
def _edit(obj):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    try:
        yield bm
        bm.to_mesh(obj.data)
        obj.data.update()
    finally:
        bm.free()


def _report(name, before, bm, **facts):
    return {"repair": name, "status": "PASS", "faces_before": before, "faces_after": len(bm.faces), **facts}


def _refused(name, before, deleted, max_deleted, **facts):
    return {"repair": name, "status": "FAIL", "faces_before": before, "faces_after": before, **facts,
            "reason": f"would delete {deleted} of {before} faces, over the {max_deleted:.0%} limit; nothing changed"}


def _fill(bm, edges):
    """Cap the holes the open edges outline, fan the caps into triangles and wind them like their neighbours."""
    made = bmesh.ops.holes_fill(bm, edges=edges, sides=0)["faces"]
    made = bmesh.ops.triangulate(bm, faces=made, quad_method="BEAUTY", ngon_method="BEAUTY")["faces"]
    for face in made:
        if any(e.is_manifold and not e.is_contiguous for e in face.edges):
            face.normal_flip()
    return made


def split_overshared_edges(obj, max_deleted=MAX_DELETED):
    """Edges shared by 3+ faces (Great Tree Hall P2.0 had 75). Faces sealed inside the mesh (every edge 3+, what
    welding two solids leaves) are deleted; every other such edge is split so each sheet of surface keeps its own
    edge. Report adds interior_faces_deleted and edges_split."""
    with _edit(obj) as bm:
        before = len(bm.faces)
        interior = [f for f in bm.faces if all(len(e.link_faces) > 2 for e in f.edges)]
        if before and len(interior) / before > max_deleted:
            return _refused("split_overshared_edges", before, len(interior), max_deleted)
        bmesh.ops.delete(bm, geom=interior, context="FACES_ONLY")
        over = [e for e in bm.edges if len(e.link_faces) > 2]
        if over:
            region, sheets = {}, 0  # sheets: faces joined across edges with exactly two faces
            for face in bm.faces:
                if face in region:
                    continue
                region[face], queue = sheets, [face]
                while queue:
                    for edge in queue.pop().edges:
                        if len(edge.link_faces) == 2:
                            for linked in edge.link_faces:
                                if linked not in region:
                                    region[linked] = sheets
                                    queue.append(linked)
                sheets += 1
            ends = {v.co.to_tuple(6) for e in over for v in e.verts}
            bmesh.ops.split_edges(bm, edges=over)
            for sheet in range(sheets):  # weld back what the split tore inside one sheet
                verts = {v for f, r in region.items() if r == sheet for v in f.verts if v.co.to_tuple(6) in ends}
                bmesh.ops.remove_doubles(bm, verts=sorted(verts, key=lambda v: v.index), dist=1e-6)
        return _report("split_overshared_edges", before, bm, interior_faces_deleted=len(interior),
                       edges_split=len(over))


def _open_loops(bm):
    loops, seen = [], set()
    for edge in bm.edges:
        if edge in seen or len(edge.link_faces) != 1:
            continue
        seen.add(edge)
        loop, queue = [], [edge]
        while queue:
            current = queue.pop()
            loop.append(current)
            for vert in current.verts:
                for linked in vert.link_edges:
                    if linked not in seen and len(linked.link_faces) == 1:
                        seen.add(linked)
                        queue.append(linked)
        loops.append(loop)
    return loops


def fill_open_edges(obj, max_len=None):
    """Cap each hole whose outline is at most max_len metres long (None: every hole) with a fan of triangles.
    Meshy's Waystone had 174 open edges. Report adds open_edges_before/after, holes_filled, holes_skipped."""
    with _edit(obj) as bm:
        before = len(bm.faces)
        loops = _open_loops(bm)
        lengths = [sum(e.calc_length() for e in loop) for loop in loops]
        chosen = [loop for loop, length in zip(loops, lengths) if max_len is None or length <= max_len]
        open_before = sum(len(loop) for loop in loops)
        if chosen:
            _fill(bm, [e for loop in chosen for e in loop])
        return _report("fill_open_edges", before, bm, open_edges_before=open_before,
                       open_edges_after=sum(len(e.link_faces) == 1 for e in bm.edges), holes_filled=len(chosen),
                       holes_skipped=len(loops) - len(chosen))


def fix_shell_winding(obj):
    """Wind every shell consistently and outward, shell by shell (Great Tree Hall shells were inside out).
    Report adds shells, shells_fixed and faces_flipped."""
    with _edit(obj) as bm:
        before = len(bm.faces)
        shells = _shells(bm)
        was = {f: f.normal.copy() for f in bm.faces}
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
        flipped = [[f for f in shell if f.normal.dot(was[f]) < 0] for shell in shells]
        return _report("fix_shell_winding", before, bm, shells=len(shells),
                       shells_fixed=sum(bool(f) for f in flipped), faces_flipped=sum(len(f) for f in flipped))


def _plate_height(bm, tolerance):
    """Top of a ground plate: the lowest upward-facing level within the bottom 10% of the height whose faces cover
    half the footprint or more. None when there is none."""
    zs = [v.co.z for v in bm.verts]
    lo, hi = min(zs), max(zs)
    xs, ys = [v.co.x for v in bm.verts], [v.co.y for v in bm.verts]
    footprint = (max(xs) - min(xs)) * (max(ys) - min(ys))
    up = [f for f in bm.faces if f.normal.z > 0.95 and f.calc_center_median().z > lo + tolerance]
    if not up:
        return None
    level = min(f.calc_center_median().z for f in up)
    area = sum(f.calc_area() for f in up if abs(f.calc_center_median().z - level) <= tolerance)
    return level if level - lo <= 0.1 * (hi - lo) and area >= 0.5 * footprint else None


def remove_ground_plate(obj, height=None, max_deleted=MAX_DELETED, tolerance=1e-3):
    """Cut away a ground plate fused under the model (Great Tree Hall's 'floor' step) and cap the cut. height:
    where to cut, metres above the lowest point; None finds the plate's top (_plate_height). Report adds
    cut_at (metres, None when no plate) and deleted_faces."""
    with _edit(obj) as bm:
        before = len(bm.faces)
        if not bm.verts:
            return _report("remove_ground_plate", before, bm, cut_at=None, deleted_faces=0)
        lo = min(v.co.z for v in bm.verts)
        top = lo + height if height is not None else _plate_height(bm, tolerance)
        if top is None:
            return _report("remove_ground_plate", before, bm, cut_at=None, deleted_faces=0)
        cut = top + (tolerance if height is None else 0.0)
        deleted = sum(all(v.co.z < cut for v in f.verts) for f in bm.faces)
        if before and deleted / before > max_deleted:
            return _refused("remove_ground_plate", before, deleted, max_deleted, cut_at=round(cut, 6))
        geom = bm.verts[:] + bm.edges[:] + bm.faces[:]
        made = bmesh.ops.bisect_plane(bm, geom=geom, dist=1e-6, plane_co=(0, 0, cut), plane_no=(0, 0, 1),
                                      clear_inner=True)["geom_cut"]
        rim = [e for e in made if isinstance(e, bmesh.types.BMEdge) and e.is_valid and len(e.link_faces) == 1]
        _fill(bm, rim)
        return _report("remove_ground_plate", before, bm, cut_at=round(cut, 6), deleted_faces=deleted)


def flatten_depth(obj, axis=None, factor=0.5):
    """Scale the mesh along one axis about its bounds centre (swords came out too deep). axis: "X", "Y" or "Z";
    None takes the thinnest. Report adds axis, factor, depth_before and depth_after (metres)."""
    with _edit(obj) as bm:
        before = len(bm.faces)
        spans = [(max(v.co[i] for v in bm.verts) - min(v.co[i] for v in bm.verts), i) for i in range(3)]
        i = "XYZ".index(axis.upper()) if axis else min(spans)[1]
        centre = (max(v.co[i] for v in bm.verts) + min(v.co[i] for v in bm.verts)) / 2
        for v in bm.verts:
            v.co[i] = centre + (v.co[i] - centre) * factor
        return _report("flatten_depth", before, bm, axis="XYZ"[i], factor=factor, depth_before=round(spans[i][0], 6),
                       depth_after=round(spans[i][0] * factor, 6))


def _extract(obj, keep, name):
    part = obj.copy()
    part.data = obj.data.copy()
    part.name = part.data.name = name
    for collection in obj.users_collection:
        collection.objects.link(part)
    with _edit(part) as bm:
        bm.faces.ensure_lookup_table()
        bmesh.ops.delete(bm, geom=[f for f in bm.faces if f.index not in keep], context="FACES")
    return part


def components(obj, method="shells", segments=None):
    """Split the mesh into parts, leaving obj as it is. method "shells": one part per connected shell. "segments":
    a provider's segmentation, either face-index groups (faces in no group become one last part) or the separate
    mesh objects it returned, taken as they are. Returns {"method", "parts": [objects], "faces": [counts],
    "unassigned": n}. Raises ValueError on an unknown method, a bad index or a face in two groups."""
    if method == "segments" and segments and all(isinstance(s, bpy.types.Object) for s in segments):
        if any(s.type != "MESH" for s in segments):
            raise ValueError("every segment object must be a mesh")
        return {"method": method, "parts": list(segments), "faces": [len(s.data.polygons) for s in segments],
                "unassigned": 0}
    count = len(obj.data.polygons)
    if method == "shells":
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        groups = [[f.index for f in shell] for shell in _shells(bm)]
        bm.free()
    elif method == "segments":
        groups = [sorted(set(group)) for group in segments or []]
        flat = [i for group in groups for i in group]
        if any(not 0 <= i < count for i in flat) or len(flat) != len(set(flat)):
            raise ValueError(f"segments must be disjoint face indices of {obj.name} (0-{count - 1})")
        rest = sorted(set(range(count)) - set(flat))
        groups += [rest] if rest else []
    else:
        raise ValueError(f"unknown method {method!r}: use 'shells' or 'segments'")
    parts = [_extract(obj, set(group), f"{obj.name}_part{n:02d}") for n, group in enumerate(groups)]
    return {"method": method, "parts": parts, "faces": [len(g) for g in groups],
            "unassigned": len(rest) if method == "segments" else 0}
