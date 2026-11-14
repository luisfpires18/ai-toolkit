"""Skeletons from plain values, bone collections, and binding a mesh to an armature with clean weights.

Bones are plain dicts (bone(), chain(), mirror()) so a build script states its skeleton as data. armature() refuses
the inputs Blender would silently "fix" (a duplicate name renamed to .001, a connected head moved to its parent's
tail). bind() leaves every vertex with at most max_influences weights that sum to 1, which validate.skin_issues
checks. Tested on Blender 5.2.3 (README.md).
"""
import bpy
from mathutils import Vector

MIN_LENGTH = 1e-4  # metres; Blender deletes a zero-length bone when it leaves edit mode
MIN_WEIGHT = 1e-4  # bind() drops weights below this before limiting and normalizing
_FIELDS = ("name", "head", "tail", "parent", "roll", "connect", "deform", "collection")


def bone(name, head, tail, parent=None, roll=0.0, connect=False, deform=True, collection=None):
    """One bone as a plain dict; armature() reads only these keys. head and tail are in the armature's space."""
    return {"name": name, "head": tuple(head), "tail": tuple(tail), "parent": parent, "roll": float(roll),
            "connect": connect, "deform": deform, "collection": collection}


def chain(names, points, parent=None, **fields):
    """Bones through points, each connected to the one before; the first hangs from parent (unconnected).
    fields (roll, deform, collection) apply to every bone."""
    if len(points) != len(names) + 1:
        raise ValueError(f"a chain of {len(names)} bones needs {len(names) + 1} points, got {len(points)}")
    bones, previous = [], parent
    for i, name in enumerate(names):
        bones.append(bone(name, points[i], points[i + 1], parent=previous, connect=i > 0, **fields))
        previous = name
    return bones


def _twin(name):
    return name[:-2] + ".R" if name and name.endswith(".L") else name


def mirror(bones, axis="X"):
    """bones plus a .R twin of every bone named *.L, mirrored across the plane through the origin normal to axis.
    A twin's parent is the twin of the original's parent, so a .L chain under a centre bone mirrors whole."""
    index = "XYZ".index(axis)

    def flip(point):
        return tuple(-c if i == index else c for i, c in enumerate(point))

    twins = [{**b, "name": _twin(b["name"]), "head": flip(b["head"]), "tail": flip(b["tail"]),
              "parent": _twin(b["parent"]), "roll": -b["roll"]}
             for b in bones if b["name"].endswith(".L")]
    return [*bones, *twins]


def _check(bones):
    seen = {}
    for b in bones:
        unknown = set(b) - set(_FIELDS)
        if unknown:
            raise ValueError(f"bone {b.get('name')!r}: unknown keys {sorted(unknown)}")
        name = b["name"]
        if name in seen:
            raise ValueError(f"duplicate bone name {name!r}")
        if (Vector(b["tail"]) - Vector(b["head"])).length < MIN_LENGTH:
            raise ValueError(f"bone {name!r} is shorter than {MIN_LENGTH} m")
        parent = b.get("parent")
        if parent is not None and parent not in seen:
            raise ValueError(f"bone {name!r}: parent {parent!r} is unknown or comes after it")
        if b.get("connect"):
            if parent is None:
                raise ValueError(f"bone {name!r} is connected but has no parent")
            if (Vector(b["head"]) - Vector(seen[parent]["tail"])).length > 1e-6:
                raise ValueError(f"bone {name!r} is connected but its head is not {parent!r}'s tail")
        seen[name] = b


def armature(name, bones, collection=None):
    """A new armature object named name, at the origin, from bone dicts in parent-before-child order.

    Raises ValueError on a duplicate name, an unknown or later parent, a bone shorter than MIN_LENGTH, or a
    connected bone whose head is not its parent's tail. A bone's "collection" puts it in that bone collection.
    """
    bones = list(bones)
    _check(bones)
    data = bpy.data.armatures.new(name)
    obj = bpy.data.objects.new(name, data)
    (collection or bpy.context.scene.collection).objects.link(obj)
    previous = bpy.context.view_layer.objects.active
    bpy.context.view_layer.objects.active = obj
    try:
        with bpy.context.temp_override(active_object=obj, object=obj, selected_objects=[obj]):
            bpy.ops.object.mode_set(mode="EDIT")
            edit = data.edit_bones
            for b in bones:
                e = edit.new(b["name"])
                e.head, e.tail, e.roll = b["head"], b["tail"], b.get("roll", 0.0)
                e.use_deform = b.get("deform", True)
                if b.get("parent"):
                    e.parent = edit[b["parent"]]
                    e.use_connect = bool(b.get("connect"))
            bpy.ops.object.mode_set(mode="OBJECT")
    finally:
        bpy.context.view_layer.objects.active = previous
    groups = {}
    for b in bones:
        if b.get("collection"):
            groups.setdefault(b["collection"], []).append(b["name"])
    organize(obj, groups)
    return obj


def organize(arm, groups):
    """Put bones in bone collections: {collection name: [bone names]}. Creates missing collections; a bone may sit
    in several. Raises ValueError on an unknown bone name, before changing anything."""
    bones = arm.data.bones
    unknown = sorted({n for names in groups.values() for n in names if n not in bones})
    if unknown:
        raise ValueError(f"unknown bones {unknown}")
    for title, names in groups.items():
        target = arm.data.collections.get(title) or arm.data.collections.new(title)
        for n in names:
            target.assign(bones[n])
    return arm


def skeleton(arm, decimals=5):
    """[(name, parent, head, tail, roll, deform)] in bone order, rounded, for manifests and fingerprints.
    roll is the edit-mode roll recovered from the rest matrix."""
    rows = []
    for b in arm.data.bones:
        roll = bpy.types.Bone.AxisRollFromMatrix(b.matrix_local.to_3x3())[1]
        rows.append((b.name, b.parent.name if b.parent else None,
                     tuple(round(c, decimals) for c in b.head_local), tuple(round(c, decimals) for c in b.tail_local),
                     round(roll, decimals), b.use_deform))
    return rows


def weights(mesh):
    """[{group name: weight}] per vertex, for tests and digests."""
    names = {g.index: g.name for g in mesh.vertex_groups}
    return [{names[g.group]: g.weight for g in v.groups} for v in mesh.data.vertices]


def _auto(mesh, arm):
    previous = bpy.context.view_layer.objects.active
    selected = list(bpy.context.selected_objects)
    for o in selected:
        o.select_set(False)
    mesh.select_set(True)
    arm.select_set(True)
    bpy.context.view_layer.objects.active = arm
    try:
        result = bpy.ops.object.parent_set(type="ARMATURE_AUTO")
    finally:
        mesh.select_set(False)
        arm.select_set(False)
        for o in selected:
            o.select_set(True)
        bpy.context.view_layer.objects.active = previous
    if result != {"FINISHED"}:
        raise RuntimeError(f"automatic weights for {mesh.name} failed: {result}")


def _scripted(mesh, arm, assign):
    deform = {b.name for b in arm.data.bones if b.use_deform}
    world = mesh.matrix_world
    groups = {}
    for v in mesh.data.vertices:
        for name, w in assign(world @ v.co).items():
            if name not in deform:
                raise ValueError(f"weights name {name!r}, which is not a deform bone of {arm.name}")
            if w > 0:
                if name not in groups:
                    groups[name] = mesh.vertex_groups.get(name) or mesh.vertex_groups.new(name=name)
                groups[name].add([v.index], float(w), "REPLACE")
    matrix = mesh.matrix_world.copy()
    mesh.parent = arm
    mesh.matrix_parent_inverse = arm.matrix_world.inverted()
    mesh.matrix_world = matrix
    modifier = mesh.modifiers.new("Armature", "ARMATURE")
    modifier.object = arm


def _snapshot(mesh):
    return {"parent": mesh.parent, "inverse": mesh.matrix_parent_inverse.copy(), "world": mesh.matrix_world.copy(),
            "modifiers": [m.name for m in mesh.modifiers], "groups": weights(mesh),
            "names": [g.name for g in mesh.vertex_groups]}


def _restore(mesh, before):
    """Undo a failed bind: modifiers and vertex groups it added, weights it changed, the parent it set."""
    for m in [m for m in mesh.modifiers if m.name not in before["modifiers"]]:
        mesh.modifiers.remove(m)
    for g in [g for g in mesh.vertex_groups if g.name not in before["names"]]:
        mesh.vertex_groups.remove(g)
    everything = list(range(len(mesh.data.vertices)))
    for g in mesh.vertex_groups:
        g.remove(everything)
    for i, row in enumerate(before["groups"]):
        for name, w in row.items():
            mesh.vertex_groups[name].add([i], w, "REPLACE")
    mesh.parent = before["parent"]
    mesh.matrix_parent_inverse = before["inverse"]
    mesh.matrix_world = before["world"]


def _limit(mesh, arm, max_influences):
    deform = {b.name for b in arm.data.bones if b.use_deform}
    groups = {g.index: g for g in mesh.vertex_groups if g.name in deform}
    empty = 0
    for v in mesh.data.vertices:
        current = [(g.weight, g.group) for g in v.groups if g.group in groups]
        kept = sorted((p for p in current if p[0] >= MIN_WEIGHT), reverse=True)[:max_influences]
        total = sum(w for w, _ in kept)
        if not total:
            empty += 1
        for _, index in current:
            groups[index].remove([v.index])
        for w, index in kept:
            groups[index].add([v.index], w / total, "REPLACE")
    if empty:
        raise RuntimeError(f"{empty} vertices of {mesh.name} have no weight after binding")


def bind(mesh, arm, weights="AUTO", max_influences=4):
    """Parent mesh to arm (keeping its world transform), add one Armature modifier and weight every vertex.

    weights="AUTO" uses Blender's automatic (bone heat) weights; a callable(world_co) -> {bone name: weight} sets
    scripted weights, for rigid parts that heat weighting would blend across a gap. Afterwards weights below
    MIN_WEIGHT are dropped, each vertex keeps its max_influences largest and they are scaled to sum to 1.
    Raises ValueError on a bad max_influences or weights, or a mesh that already has an Armature modifier, and
    RuntimeError when a vertex is left unweighted; a failed bind restores the mesh as it was.
    """
    if isinstance(max_influences, bool) or not isinstance(max_influences, int) or max_influences < 1:
        raise ValueError(f"max_influences must be a whole number of at least 1, got {max_influences!r}")
    if any(m.type == "ARMATURE" for m in mesh.modifiers):
        raise ValueError(f"{mesh.name} already has an Armature modifier")
    if weights != "AUTO" and not callable(weights):
        raise ValueError(f"weights must be 'AUTO' or a callable, got {weights!r}")
    before = _snapshot(mesh)
    try:
        if weights == "AUTO":
            _auto(mesh, arm)
        else:
            _scripted(mesh, arm, weights)
        _limit(mesh, arm, max_influences)
    except Exception:
        _restore(mesh, before)
        raise
    return mesh
