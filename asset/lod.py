"""Levels of detail: a chain of collapse-decimated copies, and the measures validate.lod_issues uses.

LODs are named <base>_LOD0, <base>_LOD1, ... so Unity builds an LOD Group when one FBX holds them all. Collapse
decimation keeps UVs, material slots and custom normals, and on the proof assets stays closed, outward and
reproducible (PLAN-v0.5.md, section 1). Planar dissolve is not used: it added deviation for little gain.
"""
import math

import bmesh
import bpy
from mathutils.bvhtree import BVHTree

from . import geometry as geo

RATIO = "woo_lod_ratio"  # custom property on LOD1 and later: the ratio of LOD0's triangles it was asked for


def _check_ratios(ratios):
    ratios = list(ratios)
    if not ratios:
        raise ValueError("at least one ratio is needed")
    for r in ratios:
        if isinstance(r, bool) or not isinstance(r, (int, float)) or not 0 < r < 1:
            raise ValueError(f"every ratio must be between 0 and 1 exclusive, got {r!r}")
    if any(b >= a for a, b in zip(ratios, ratios[1:])):
        raise ValueError(f"ratios must strictly decrease, got {ratios}")
    return ratios


def lod_chain(obj, ratios=(0.5, 0.25), collection=None):
    """[LOD0, LOD1, ...]: obj itself renamed <name>_LOD0, then one copy per ratio, collapse-decimated to that ratio
    of LOD0's triangles, modifiers applied and triangulated, in collection (default: obj's first collection).
    Raises ValueError, before anything changes, unless the ratios lie in (0, 1) and strictly decrease."""
    ratios = _check_ratios(ratios)
    base = obj.name
    target = collection or (obj.users_collection[0] if obj.users_collection else bpy.context.scene.collection)
    obj.name = f"{base}_LOD0"
    chain = [obj]
    for i, ratio in enumerate(ratios, start=1):
        copy = obj.copy()
        copy.data = obj.data.copy()
        copy.name = f"{base}_LOD{i}"
        target.objects.link(copy)
        decimate = copy.modifiers.new("Decimate", "DECIMATE")
        decimate.decimate_type = "COLLAPSE"
        decimate.ratio = ratio
        decimate.use_collapse_triangulate = True
        geo.apply_modifiers(copy)
        geo.triangulate(copy)
        copy[RATIO] = float(ratio)
        chain.append(copy)
    return chain


def _world_bmesh(obj):
    bm = bmesh.new()
    bm.from_object(obj, bpy.context.evaluated_depsgraph_get())
    bm.transform(obj.matrix_world)
    bm.normal_update()
    return bm


def deviation(source, lod):
    """The largest distance in metres between the two surfaces, both ways: each mesh's vertices and face centres
    onto the nearest point of the other."""
    meshes = [_world_bmesh(source), _world_bmesh(lod)]
    try:
        trees = [BVHTree.FromBMesh(bm) for bm in meshes]
        worst = 0.0
        for bm, tree in ((meshes[0], trees[1]), (meshes[1], trees[0])):
            points = [v.co for v in bm.verts] + [f.calc_center_median() for f in bm.faces]
            for p in points:
                hit = tree.find_nearest(p)
                if hit[0] is not None:
                    worst = max(worst, hit[3])
        return worst
    finally:
        for bm in meshes:
            bm.free()


def normal_deviation(source, lod, percentile=0.95):
    """The area-weighted percentile of the angle in degrees between each lod face and the source face nearest its
    centre. A percentile, not a maximum: where parts overlap the nearest face can be an inside one."""
    src, low = _world_bmesh(source), _world_bmesh(lod)
    try:
        tree = BVHTree.FromBMesh(src)
        rows = []
        for f in low.faces:
            hit = tree.find_nearest(f.calc_center_median())
            if hit[0] is not None and f.normal.length > 0:
                rows.append((math.degrees(f.normal.angle(hit[1], 0.0)), f.calc_area()))
        rows.sort()
        total = sum(a for _, a in rows)
        reached = 0.0
        for angle, area in rows:
            reached += area
            if reached >= percentile * total:
                return angle
        return rows[-1][0] if rows else 0.0
    finally:
        src.free()
        low.free()


THIN = "woo_lod_thin"  # vertex group of thin faces' vertices: inverted, it stops collapse decimation moving them
SEARCH_STEPS = 7  # bisection steps for a part's lowest ratio: 1/128 apart
TOLERANCE = 0.1  # triangles a LOD may have above its budget: validate.lod_issues' default


def thin_faces(obj, thickness):
    """Indices of the faces whose own mesh lies within thickness metres straight behind them, facing back: the two
    sides of a leaf, rail or banner, which collapse decimation folds into each other when they share one shell."""
    bm = _world_bmesh(obj)
    try:
        tree = BVHTree.FromBMesh(bm)
        found = []
        for f in bm.faces:
            n = f.normal
            if n.length == 0:
                continue
            hit = tree.ray_cast(f.calc_center_median() - n * 1e-6, -n, thickness)
            if hit[0] is not None and hit[1].dot(n) < -0.5:
                found.append(f.index)
        return found
    finally:
        bm.free()


def _protect(part, thin):
    """Put the vertices of thin faces in THIN, so collapse decimation leaves those faces as they are: a sheet
    thinner than its decimation error comes out with its sides crossed (the Great Tree Hall's leaves)."""
    keep = {v for f in part.data.polygons if f.index in thin for v in f.vertices}
    part.vertex_groups.new(name=THIN).add(sorted(keep), 1.0, "REPLACE")


def _decimated(obj, ratio, name, collection):
    copy = obj.copy()
    copy.data = obj.data.copy()
    copy.name = name
    collection.objects.link(copy)
    decimate = copy.modifiers.new("Decimate", "DECIMATE")
    decimate.decimate_type = "COLLAPSE"
    decimate.ratio = ratio
    decimate.use_collapse_triangulate = True
    if THIN in copy.vertex_groups:
        decimate.vertex_group, decimate.invert_vertex_group = THIN, True
    geo.apply_modifiers(copy)
    geo.triangulate(copy)
    if THIN in copy.vertex_groups:
        copy.vertex_groups.remove(copy.vertex_groups[THIN])
    return copy


def _triangles(obj):
    return sum(len(p.vertices) - 2 for p in obj.data.polygons)


def _remove(obj):
    mesh = obj.data
    bpy.data.objects.remove(obj)
    if mesh.users == 0:
        bpy.data.meshes.remove(mesh)


def _meets(source, lod, max_deviation, max_angle):
    gap, angle = deviation(source, lod), normal_deviation(source, lod)
    return gap <= max_deviation and angle <= max_angle, gap, angle


def _lowest_ratio(part, max_deviation, max_angle, collection):
    """The lowest ratio, to 1/128, whose decimation of part meets both targets measured against part itself."""
    low, high = 0.0, 1.0
    for _ in range(SEARCH_STEPS):
        middle = (low + high) / 2
        trial = _decimated(part, middle, f"{part.name}_trial", collection)
        ok = _meets(part, trial, max_deviation, max_angle)[0]
        _remove(trial)
        low, high = (low, middle) if ok else (middle, high)
    return high


def _fill(lowest, counts, budget):
    """Per-part ratios max(lowest, s), s the largest uniform ratio whose triangles fit budget (0 when none does)."""
    low, high = 0.0, 1.0
    for _ in range(30):
        middle = (low + high) / 2
        fits = sum(max(m, middle) * c for m, c in zip(lowest, counts)) <= budget
        low, high = (middle, high) if fits else (low, middle)
    return [max(m, low) for m in lowest]


def adaptive_chain(obj, contract, ratios=(0.5, 0.25), collection=None):
    """(lods, report): like lod_chain, but each connected shell (repair.components) is collapse-decimated by its
    own ratio; thin faces (thin_faces, contract["lod_thin"]: a leaf's two sides) are kept as they are, the rest of
    the shell takes the cut; no shell goes below the lowest ratio (bisection) at which it stays within
    contract["lod_max_deviation"] and contract["lod_max_normal_angle"] degrees of itself. Lengths are fractions of
    LOD0's bounding-box diagonal. Above those ratios each LOD's budget (ratio of LOD0's triangles) is spread evenly.
    Deterministic; LOD0 is obj, renamed, otherwise unchanged. report: one row per LOD after
    LOD0, {name, ratio, triangles, deviation (m), normal_angle, max_deviation (m), max_normal_angle, met, parts:
    [{faces, thin_faces, lowest_ratio, ratio}]}; met is False when a target is missed or the triangles pass the budget
    by more than TOLERANCE: the shells' lowest ratios and kept thin faces win over the budget (lod_issues reports
    it). Raises ValueError, before anything changes, on bad ratios or a contract without the lod keys."""
    ratios = _check_ratios(ratios)
    missing = [k for k in ("lod_max_deviation", "lod_max_normal_angle", "lod_thin") if k not in contract]
    if missing:
        raise ValueError(f"the contract has no {missing}")
    target = collection or (obj.users_collection[0] if obj.users_collection else bpy.context.scene.collection)
    size = obj.dimensions.length
    max_dev, max_angle = contract["lod_max_deviation"] * size, contract["lod_max_normal_angle"]
    from . import repair

    parts, rows = repair.components(obj)["parts"], []
    for part in parts:
        thin = set(thin_faces(part, contract["lod_thin"] * size))
        _protect(part, thin)
        rows.append({"faces": len(part.data.polygons), "thin_faces": len(thin), "triangles": _triangles(part),
                     "lowest_ratio": _lowest_ratio(part, max_dev, max_angle, target)})
    base = obj.name
    obj.name = f"{base}_LOD0"
    lods, report = [obj], []
    lowest, counts = [r["lowest_ratio"] for r in rows], [r.pop("triangles") for r in rows]
    for i, ratio in enumerate(ratios, start=1):
        budget = ratio * _triangles(obj)
        shares = _fill(lowest, counts, budget)
        pieces = [_decimated(p, s, f"{base}_LOD{i}", target) for p, s in zip(parts, shares)]
        if len(pieces) > 1:
            with bpy.context.temp_override(active_object=pieces[0], object=pieces[0], selected_objects=pieces,
                                           selected_editable_objects=pieces):
                bpy.ops.object.join()
        lod = pieces[0]
        lod.name = f"{base}_LOD{i}"
        lod[RATIO] = float(ratio)
        ok, gap, angle = _meets(obj, lod, max_dev, max_angle)
        triangles = _triangles(lod)
        report.append({"name": lod.name, "ratio": float(ratio), "triangles": triangles, "deviation": gap,
                       "normal_angle": angle, "max_deviation": max_dev, "max_normal_angle": max_angle,
                       "met": ok and triangles <= budget * (1 + TOLERANCE),
                       "parts": [{**r, "ratio": s} for r, s in zip(rows, shares)]})
        lods.append(lod)
    for part in parts:
        _remove(part)
    return lods, report


def screen_heights(count, first=0.6, factor=0.5):
    """Unity LOD Group relative screen heights, one per LOD: first, first * factor, ...; below the last the
    object is culled."""
    return [round(first * factor ** i, 6) for i in range(count)]
