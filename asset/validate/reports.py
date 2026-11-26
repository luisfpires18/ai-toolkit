"""Combined reports: asset_report, LOD deviation, draw calls and memory budgets."""
import bpy

from .intersection import DEFAULT_INTERSECTION_LIMIT, self_intersection_issues
from .manifests import _number
from .mesh import (
    _depsgraph, _mesh, bounds_issues, budget_issues, interior_face_issues, material_issues, mesh_issues, ngon_issues,
    shell_issues, transform_issues, triangle_count,
)
from .uvs import uv_issues


def asset_report(obj, bounds=None, tolerance=0.001, materials=(), max_triangles=None, closed=True,
                 shells=None, interior_faces=True, self_intersection=False, max_ngon=None,
                 intersection_limit=DEFAULT_INTERSECTION_LIMIT):
    """Every mesh check in one dict {check: [issues]}; see passed().

    The geometry checks Phase 3 added are opt-in to different degrees, because what counts as a fault depends on
    what the asset is:

    - `interior_faces` is on, since a face sealed inside a mesh is wrong whatever the asset.
    - `shells` takes the number of pieces the build expects, and is skipped when it is not given: a row of
      rivets is many pieces on purpose.
    - `self_intersection` is **off** by default. It is right for a carved solid and wrong for an asset built
      from parts that overlap where they join: the v0.1 hammer reports 178 crossing pairs because its head
      surrounds its handle. Turning it on is the build saying it made one solid, not several pushed together.
    - `max_ngon` is skipped unless given, since an n-gon is a problem for some engines and not others.
    """
    report = {"mesh": mesh_issues(obj, closed), "transforms": transform_issues(obj),
              "materials": material_issues(obj, materials), "uvs": uv_issues(obj)}
    if bounds:
        report["bounds"] = bounds_issues(obj, *bounds, tolerance)
    if max_triangles:
        report["triangles"] = budget_issues(obj, max_triangles)
    if interior_faces:
        report["interior_faces"] = interior_face_issues(obj)
    if shells is not None:
        report["shells"] = shell_issues(obj, shells)
    if self_intersection:
        report["self_intersection"] = self_intersection_issues(obj, limit=intersection_limit)
    if max_ngon is not None:
        report["ngons"] = ngon_issues(obj, max_ngon)
    return report


def passed(report):
    return not any(report.values())


def lod_issues(lods, max_deviation, max_normal_angle=20.0, tolerance=0.1):
    """A LOD chain from lod.lod_chain, LOD0 first, each LOD checked against LOD0: names <base>_LOD<n> in order;
    mesh_issues; triangles at most tolerance above the ratio's target and fewer than the LOD before; shape deviation
    within max_deviation metres; normal deviation (95th percentile) within max_normal_angle degrees; every material
    slot kept and, if LOD0's faces use it, still used; every UV layer kept, passing uv_issues where LOD0 does."""
    from .. import lod as lod_module

    if not lods:
        return ["no LODs"]
    first = lods[0]
    base = first.name[:-len("_LOD0")] if first.name.endswith("_LOD0") else None
    issues = [] if base else [f"{first.name} is not named <base>_LOD0"]
    triangles = [triangle_count(o) for o in lods]
    slots = [s.material.name if s.material else None for s in first.material_slots]
    used = {p.material_index for p in first.data.polygons}
    layers = [layer.name for layer in first.data.uv_layers]
    uvs_clean = layers and not uv_issues(first)
    for i, obj in enumerate(lods[1:], start=1):
        label = obj.name
        if base and obj.name != f"{base}_LOD{i}":
            issues.append(f"{obj.name} should be named {base}_LOD{i}")
        issues += [f"{label}: {issue}" for issue in mesh_issues(obj)]
        ratio = obj.get(lod_module.RATIO)
        if not _number(ratio) or not 0 < ratio < 1:
            issues.append(f"{label}: no valid {lod_module.RATIO} (a ratio in (0, 1)), so its triangle target is unknown")
        elif triangles[i] > triangles[0] * ratio * (1 + tolerance):
            issues.append(f"{label}: {triangles[i]} triangles, over {ratio:g} of LOD0's {triangles[0]} by more than "
                          f"{tolerance:.0%}")
        if triangles[i] >= triangles[i - 1]:
            issues.append(f"{label}: {triangles[i]} triangles, not fewer than the {triangles[i - 1]} before it")
        gap = lod_module.deviation(first, obj)
        if gap > max_deviation:
            issues.append(f"{label}: surface deviates {gap * 1000:.2f} mm from LOD0, over {max_deviation * 1000:.2f}")
        angle = lod_module.normal_deviation(first, obj)
        if angle > max_normal_angle:
            issues.append(f"{label}: normals deviate {angle:.1f} degrees (95th percentile), over {max_normal_angle:g}")
        mine = [s.material.name if s.material else None for s in obj.material_slots]
        if mine != slots:
            issues.append(f"{label}: material slots {mine}, LOD0 has {slots}")
        else:
            lost = sorted(slots[k] or str(k) for k in used - {p.material_index for p in obj.data.polygons})
            if lost:
                issues.append(f"{label}: no face uses {lost} any more")
        if [layer.name for layer in obj.data.uv_layers] != layers:
            issues.append(f"{label}: UV layers {[layer.name for layer in obj.data.uv_layers]}, LOD0 has {layers}")
        elif uvs_clean:
            issues += [f"{label}: {issue}" for issue in uv_issues(obj)]
    return issues


def draw_calls(objects):
    """Draw calls an engine issues for the objects, one per material each object's faces use (an object whose
    faces use no material slot counts one). Batching objects that share materials lowers it."""
    total = 0
    for obj in objects:
        mesh = _mesh(obj)
        try:
            materials = {obj.material_slots[p.material_index].material if p.material_index < len(obj.material_slots)
                         else None for p in mesh.polygons}
        finally:
            obj.evaluated_get(_depsgraph()).to_mesh_clear()
        total += max(1, len(materials))
    return total


# Bytes per pixel of the block-compressed formats Unity picks on desktop for each kind of map.
COMPRESSED_BPP = {"normal": 1.0, "roughness": 0.5, "metallic": 0.5, "ao": 0.5}  # BC5; BC4; others BC7 at 1.0
MIPS = 4.0 / 3.0  # a full mip chain adds a third


def texture_memory(textures):
    """Estimated GPU memory of textures [(path, kind)] in bytes, each with a full mip chain: {"uncompressed":
    RGBA8, "compressed": BC7 for colour, BC5 for normal maps, BC4 for single-channel data}. Estimates only: the
    engine and platform decide the real format."""
    totals = {"uncompressed": 0.0, "compressed": 0.0}
    for path, kind in textures:
        image = bpy.data.images.load(str(path), check_existing=False)
        try:
            width, height = image.size
        finally:
            bpy.data.images.remove(image)
        totals["uncompressed"] += width * height * 4 * MIPS
        totals["compressed"] += width * height * COMPRESSED_BPP.get(kind, 1.0) * MIPS
    return {k: int(round(v)) for k, v in totals.items()}


def budget(objects, textures=()):
    """An asset's cost: triangles, draw calls and estimated texture memory in MiB (both estimates)."""
    memory = texture_memory(textures)
    return {"triangles": sum(triangle_count(o) for o in objects), "draw_calls": draw_calls(objects),
            "texture_mib_uncompressed": round(memory["uncompressed"] / 2 ** 20, 3),
            "texture_mib_compressed": round(memory["compressed"] / 2 ** 20, 3)}


def budget_report(objects, textures=(), max_triangles=None, max_draw_calls=None, max_texture_mib=None):
    """{check: [issues]} against the budgets given (None skips one), read by passed(). The texture budget is
    checked against the compressed estimate, which is what ships."""
    cost = budget(objects, textures)
    report = {}
    for key, limit, actual, unit in (("triangles", max_triangles, cost["triangles"], "triangles"),
                                     ("draw_calls", max_draw_calls, cost["draw_calls"], "draw calls"),
                                     ("texture_memory", max_texture_mib, cost["texture_mib_compressed"],
                                      "MiB of compressed texture (estimated)")):
        if limit is not None:
            report[key] = [f"{actual:g} {unit}, over the budget of {limit:g}"] if actual > limit else []
    return report
