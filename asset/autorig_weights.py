"""Skin weights for an auto-rigged humanoid: preflight, Blender bone heat, and weight transfer from a donor mesh.

weigh(mesh, arm, donor) runs preflight() first and FAILs before any weighting on a fused surface: parts welded together
in a second place (genus over 0, validate.fused_surface_issues after repair.split_overshared_edges on a copy) give heat
weighting a bridge to bleed across. Open edges are reported, not refused. Then bone heat (ARMATURE_AUTO); Blender
leaves every vertex of a bone it could not solve unweighted (Bastion: 5,724 of 6,174 vertices on a fused, open
surface; here: degenerate faces). Over max_unweighted of the vertices unweighted, the weights come from the donor
instead: a mesh already skinned to bones of the same names, through a DataTransfer modifier (nearest face,
interpolated) in world space. Still over, the result is FAIL and the mesh is as it was. Vertices left unweighted at or
under the limit take the weights of the nearest weighted vertex. Finally rig.bind's limits apply: at most
max_influences weights per vertex, summing to 1, so validate.skin_issues passes. Tested on Blender 5.2.3 (README.md).
"""
import bpy
from mathutils import kdtree

from . import repair, rig, validate

MAX_UNWEIGHTED = 0.01  # fraction of the vertices bone heat or the donor may leave unweighted


def preflight(mesh):
    """{"fused": [issues], "open": [issues]}: fused refuses weighting, open is reported. The mesh is not changed."""
    copy = mesh.copy()
    copy.data = mesh.data.copy()
    bpy.context.scene.collection.objects.link(copy)  # the fused check reads the evaluated mesh
    try:
        repair.split_overshared_edges(copy)
        fused = validate.fused_surface_issues(copy)
    finally:
        data = copy.data
        bpy.data.objects.remove(copy)
        bpy.data.meshes.remove(data)
    return {"fused": fused, "open": [i for i in validate.mesh_issues(mesh) if "open edges" in i]}


def unweighted(mesh, arm):
    """Vertex indices with no weight of at least rig.MIN_WEIGHT on a deform bone of arm."""
    deform = {b.name for b in arm.data.bones if b.use_deform}
    names = {g.index: g.name for g in mesh.vertex_groups}
    return [v.index for v in mesh.data.vertices
            if not any(names[g.group] in deform and g.weight >= rig.MIN_WEIGHT for g in v.groups)]


def _transfer(mesh, arm, donor):
    for g in donor.vertex_groups:
        if g.name not in mesh.vertex_groups:
            mesh.vertex_groups.new(name=g.name)
    modifier = mesh.modifiers.new("Donor weights", "DATA_TRANSFER")
    modifier.object = donor
    modifier.use_object_transform = True
    modifier.use_vert_data = True
    modifier.data_types_verts = {"VGROUP_WEIGHTS"}
    modifier.vert_mapping = "POLYINTERP_NEAREST"
    modifier.layers_vgroup_select_src = "ALL"
    modifier.layers_vgroup_select_dst = "NAME"
    with bpy.context.temp_override(object=mesh, active_object=mesh, selected_objects=[mesh]):
        bpy.ops.object.modifier_apply(modifier=modifier.name)
    matrix = mesh.matrix_world.copy()  # parent and modifier as rig.bind's scripted weights do
    mesh.parent = arm
    mesh.matrix_parent_inverse = arm.matrix_world.inverted()
    mesh.matrix_world = matrix
    mesh.modifiers.new("Armature", "ARMATURE").object = arm


def _fill(mesh, arm, empty):
    """Give each vertex in empty the weights of the nearest weighted vertex; returns how many were filled."""
    if not empty:
        return 0
    rows = rig.weights(mesh)
    skip = set(empty)
    tree = kdtree.KDTree(len(rows) - len(skip))
    for v in mesh.data.vertices:
        if v.index not in skip:
            tree.insert(v.co, v.index)
    tree.balance()
    for i in empty:
        _, nearest, _ = tree.find(mesh.data.vertices[i].co)
        for name, w in rows[nearest].items():
            mesh.vertex_groups[name].add([i], w, "REPLACE")
    return len(empty)


def weigh(mesh, arm, donor=None, max_unweighted=MAX_UNWEIGHTED, max_influences=4):
    """Skin mesh to arm. Returns {status "PASS"|"FAIL", method "heat"|"donor"|None, vertices, preflight,
    heat_unweighted, donor_unweighted, filled, reason}; a FAIL leaves the mesh as it was. ValueError when the mesh
    already has an Armature modifier."""
    if any(m.type == "ARMATURE" for m in mesh.modifiers):
        raise ValueError(f"{mesh.name} already has an Armature modifier")
    vertices = len(mesh.data.vertices)
    limit = max_unweighted * vertices
    report = {"status": "FAIL", "method": None, "vertices": vertices, "preflight": preflight(mesh),
              "heat_unweighted": None, "donor_unweighted": None, "filled": 0, "reason": None}
    if report["preflight"]["fused"]:
        report["reason"] = "preflight: fused surface, " + "; ".join(report["preflight"]["fused"])
        return report
    before = rig._snapshot(mesh)
    try:
        rig._auto(mesh, arm)
        empty = unweighted(mesh, arm)
        report["heat_unweighted"], report["method"] = len(empty), "heat"
        if len(empty) > limit:
            rig._restore(mesh, before)
            if donor is None:
                report["reason"] = f"bone heat left {len(empty)} of {vertices} vertices unweighted and no donor"
                return report
            _transfer(mesh, arm, donor)
            empty = unweighted(mesh, arm)
            report["donor_unweighted"], report["method"] = len(empty), "donor"
            if len(empty) > limit:
                rig._restore(mesh, before)
                report["reason"] = f"donor transfer left {len(empty)} of {vertices} vertices unweighted"
                return report
        report["filled"] = _fill(mesh, arm, empty)
        rig._limit(mesh, arm, max_influences)
    except Exception:
        rig._restore(mesh, before)
        raise
    report["status"] = "PASS"
    return report
