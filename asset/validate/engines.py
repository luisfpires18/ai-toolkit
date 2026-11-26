"""Engine naming rules for Unreal and Godot."""
import bmesh
import bpy

from .mesh import _depsgraph, mesh_issues


UNREAL_BAD_CHARACTERS = set(" .,/\\:*?\"<>|'#%")
GODOT_HINTS = ("-colonly", "-convcolonly", "-convcol", "-col", "-navmesh", "-noimp", "-occonly", "-occ", "-rigid",
               "-vehicle", "-wheel")


def unreal_issues(obj):
    """Unreal import rules: object and material names without characters Unreal refuses or rewrites; a UV layer
    (its lightmap generation needs one); every UCX_<name>_<nn> collision object closed and convex."""
    issues = []
    names = [obj.name] + [s.material.name for s in obj.material_slots if s.material]
    bad = [n for n in names if set(n) & UNREAL_BAD_CHARACTERS]
    if bad:
        issues.append(f"names Unreal refuses or rewrites: {bad}")
    if obj.type == "MESH" and not obj.data.uv_layers:
        issues.append(f"{obj.name} has no UV layer")
    for hull in [o for o in bpy.data.objects if o.name.startswith(f"UCX_{obj.name}_")]:
        if hull.type != "MESH":
            issues.append(f"{hull.name} is not a mesh")
            continue
        topology = mesh_issues(hull)
        if topology:
            issues.append(f"{hull.name} is not a closed mesh: {topology}")
        bm = bmesh.new()
        bm.from_object(hull, _depsgraph())
        try:
            bm.normal_update()
            concave = any((v.co - f.calc_center_median()).dot(f.normal) > 1e-5 for f in bm.faces for v in bm.verts)
        finally:
            bm.free()
        if concave:
            issues.append(f"{hull.name} is not convex")
    return issues


def godot_issues(obj, allow=()):
    """Godot import hints: an object or material name ending in -col, -noimp, -navmesh and the like makes Godot turn
    the mesh into collision, a navmesh or nothing. Reported unless the hint is in allow."""
    found = []
    for n in [obj.name] + [s.material.name for s in obj.material_slots if s.material]:
        hint = next((h for h in GODOT_HINTS if n.lower().endswith(h)), None)
        if hint and hint not in allow:
            found.append(f"{n} ({hint})")
    return [f"names ending in Godot import hints: {found}"] if found else []
