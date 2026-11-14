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


def screen_heights(count, first=0.6, factor=0.5):
    """Unity LOD Group relative screen heights, one per LOD: first, first * factor, ...; below the last the
    object is culled."""
    return [round(first * factor ** i, 6) for i in range(count)]
