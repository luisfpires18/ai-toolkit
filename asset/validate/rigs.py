"""Armature, skin, clip, rigged-FBX and rig-contract checks."""
import json
import re
from pathlib import Path

import bpy
from mathutils import Vector

from ..rig import skeleton
from .mesh import mesh_issues, transform_issues


def bone_issues(arm, max_bones=None, max_depth=None, tolerance=1e-4):
    """Skeleton rules an engine import depends on: one root; names without spaces, '|' or non-ASCII characters;
    every .L bone with a .R twin mirrored across X (and the reverse); deform bones under deform parents; at least
    one deform bone, at most max_bones of them, chains at most max_depth bones deep; applied armature transforms."""
    if arm.type != "ARMATURE":
        return [f"{arm.name} is a {arm.type}, not an armature"]
    bones = arm.data.bones
    issues = []
    roots = [b.name for b in bones if not b.parent]
    if len(roots) != 1:
        issues.append(f"{len(roots)} root bones {roots}, expected one")
    bad = [b.name for b in bones if " " in b.name or "|" in b.name or not b.name.isascii()]
    if bad:
        issues.append(f"bone names with spaces, '|' or non-ASCII characters: {bad}")
    for b in bones:
        for side, other in ((".L", ".R"), (".R", ".L")):
            if not b.name.endswith(side):
                continue
            twin = bones.get(b.name[:-2] + other)
            if twin is None:
                issues.append(f"{b.name} has no {other} twin")
            elif side == ".L":
                mirrored = Vector((-b.head_local.x, b.head_local.y, b.head_local.z))
                if (twin.head_local - mirrored).length > tolerance:
                    issues.append(f"{twin.name}'s head is not the mirror of {b.name}'s across X")
    loose = [b.name for b in bones if b.use_deform and b.parent and not b.parent.use_deform]
    if loose:
        issues.append(f"deform bones under non-deform parents: {loose}")
    deform = [b for b in bones if b.use_deform]
    if not deform:
        issues.append("no deform bones")
    if max_bones is not None and len(deform) > max_bones:
        issues.append(f"{len(deform)} deform bones, over the budget of {max_bones}")
    depth = max((len(b.parent_recursive) + 1 for b in bones), default=0)
    if max_depth is not None and depth > max_depth:
        issues.append(f"a chain {depth} bones deep, over the limit of {max_depth}")
    return issues + [f"armature {t}" for t in transform_issues(arm)]


def skin_issues(mesh, arm, max_influences=4, tolerance=1e-3):
    """Skinning rules: exactly one Armature modifier, targeting arm; the mesh parented to arm; every vertex weighted,
    its weights summing to 1 within tolerance, on at most max_influences bones; no vertex group named after a missing
    or non-deform bone; no deform bone that moves no vertex."""
    modifiers = [m for m in mesh.modifiers if m.type == "ARMATURE"]
    if not modifiers:
        return [f"{mesh.name} has no Armature modifier"]
    issues = []
    if len(modifiers) > 1:
        issues.append(f"{len(modifiers)} Armature modifiers, expected one")
    if modifiers[0].object != arm:
        target = modifiers[0].object.name if modifiers[0].object else "nothing"
        issues.append(f"the Armature modifier targets {target}, not {arm.name}")
    if mesh.parent != arm:
        issues.append(f"{mesh.name} is not parented to {arm.name}")
    bones = arm.data.bones
    deform = {b.name for b in bones if b.use_deform}
    groups = {g.index: g.name for g in mesh.vertex_groups}
    missing = sorted(n for n in groups.values() if n not in bones)
    if missing:
        issues.append(f"vertex groups named after no bone: {missing}")
    static = sorted(n for n in groups.values() if n in bones and n not in deform)
    if static:
        issues.append(f"vertex groups for non-deform bones: {static}")
    unweighted = unsummed = crowded = 0
    used = set()
    for v in mesh.data.vertices:
        weights = [(groups[g.group], g.weight) for g in v.groups if groups[g.group] in deform and g.weight > 0]
        used.update(n for n, _ in weights)
        total = sum(w for _, w in weights)
        unweighted += not weights
        unsummed += bool(weights) and abs(total - 1.0) > tolerance
        crowded += len(weights) > max_influences
    for n, what in ((unweighted, "with no weight"), (unsummed, f"whose weights do not sum to 1 (within {tolerance})"),
                    (crowded, f"on more than {max_influences} bones")):
        if n:
            issues.append(f"{n} vertices {what}")
    idle = sorted(deform - used)
    if idle:
        issues.append(f"deform bones that move no vertex: {idle}")
    return issues


def _pose_distance(first, second):
    return max(((Vector(a) - Vector(b)).length for bone in first for a, b in zip(first[bone], second[bone])),
               default=0.0)


def clip_issues(arm, action, tolerance=1e-4):
    """A clip an engine imports as meant: on one of arm's NLA tracks, a name without '|' or edge spaces and used
    once, at least two whole frames, curves only for arm's pose bones, no key outside the range, and, for a loop
    clip (woo_loop), the same pose on its first and last frame within tolerance (bone heads and tails, metres)."""
    from .. import anim

    issues = []
    clips = anim.clips(arm)
    if action not in clips:
        issues.append(f"{action.name} is not on one of {arm.name}'s NLA tracks")
    name = action.name
    if not name or "|" in name or name != name.strip():
        issues.append(f"clip name {name!r} is empty, has '|' or starts or ends with a space")
    if clips.count(action) > 1:
        issues.append(f"{name} is on {clips.count(action)} NLA strips")
    start, end = action.frame_range
    if start != int(start) or end != int(end):
        issues.append(f"{name}'s frame range {start}..{end} is not whole frames")
    if end - start < 1:
        issues.append(f"{name} has fewer than two frames")
    curves = anim.fcurves(action)
    if not curves:
        issues.append(f"{name} has no curves")
    for curve in curves:
        bone = anim.bone_path(curve.data_path)
        if bone is None:
            issues.append(f"{name} animates {curve.data_path}, which is not a pose-bone transform")
        elif bone not in arm.pose.bones:
            issues.append(f"{name} animates bone {bone!r}, which {arm.name} does not have")
        outside = [p.co.x for p in curve.keyframe_points if not start - 1e-6 <= p.co.x <= end + 1e-6]
        if outside:
            issues.append(f"{name}: {curve.data_path}[{curve.array_index}] has keys outside {start:g}..{end:g}: "
                          f"{outside}")
    if action.get("woo_loop") and end > start:
        gap = _pose_distance(anim.pose_at(arm, action, start), anim.pose_at(arm, action, end))
        if gap > tolerance:
            issues.append(f"loop clip {name} ends {gap:.5f} m away from its first pose")
    return issues


def _base(name):
    """An object or action name without the .001 suffix Blender adds on a clash."""
    return re.sub(r"\.\d{3}$", "", name)


def fbx_rig_issues(path, arm, meshes, frame_step=1, tolerance=1e-4):
    """Import a rig FBX and compare it with arm, meshes and arm's clips: bone names, parents
    and rest heads (tails are not stored for leaf bones), every clip as <armature>|<clip> with the same frame range,
    and every mesh's deformed vertices at every frame_step-th frame of every clip, including the last.
    Everything imported is removed afterwards, and the selection, active object and frame are restored."""
    from .. import anim

    bpy.context.view_layer.update()  # matrix_world lags a transform set since the last update
    clips = anim.clips(arm)
    bones = {b.name: (b.parent.name if b.parent else None, arm.matrix_world @ b.head_local) for b in arm.data.bones}
    wanted = {c.name: (tuple(int(f) for f in c.frame_range), anim.frames(c, frame_step)) for c in clips}
    source = {(m.name, c.name): anim.deformed(m, arm, c, wanted[c.name][1]) for m in meshes for c in clips}
    kinds = ("objects", "meshes", "armatures", "actions", "materials", "images")
    before = {kind: set(getattr(bpy.data, kind)) for kind in kinds}
    # Imported into the current scene: the importer switches the new armature to edit mode through the window's
    # view layer, which a temp_override to a scratch scene does not reach. Everything new is removed afterwards.
    scene, view_layer = bpy.context.scene, bpy.context.view_layer
    state = (view_layer.objects.active, list(bpy.context.selected_objects), scene.frame_current)
    issues = []
    try:
        bpy.ops.import_scene.fbx(filepath=str(path), automatic_bone_orientation=False)
        new = [o for o in scene.objects if o not in before["objects"]]
        armatures = [o for o in new if o.type == "ARMATURE"]
        if len(armatures) != 1:
            return [f"{Path(path).name} holds {len(armatures)} armatures, expected one"]
        imported = armatures[0]
        got = {b.name: (b.parent.name if b.parent else None, imported.matrix_world @ b.head_local)
               for b in imported.data.bones}
        for name in sorted(set(bones) ^ set(got)):
            issues.append(f"bone {name} is {'missing from' if name in bones else 'only in'} the FBX")
        for name in sorted(set(bones) & set(got)):
            if bones[name][0] != got[name][0]:
                issues.append(f"bone {name}'s parent is {got[name][0]} in the FBX, {bones[name][0]} here")
            if (bones[name][1] - got[name][1]).length > tolerance:
                issues.append(f"bone {name}'s rest head moved {(bones[name][1] - got[name][1]).length:.5f} m")
        # The importer names each clip <armature object>|<clip>, after its own copy (Rig.001 while Rig exists).
        actions = {a.name.split("|", 1)[1]: a for a in bpy.data.actions if a not in before["actions"]
                   and "|" in a.name and _base(a.name.split("|", 1)[0]) == arm.name}
        objects = {_base(o.name): o for o in new if o.type == "MESH"}
        for clip_name, (frame_range, frames) in wanted.items():
            action = actions.get(clip_name)
            if action is None:
                issues.append(f"clip {clip_name} is not in the FBX (as {arm.name}|{clip_name})")
                continue
            if tuple(int(round(f)) for f in action.frame_range) != frame_range:
                issues.append(f"clip {clip_name} spans {tuple(action.frame_range)} in the FBX, {frame_range} here")
                continue
            for mesh in meshes:
                copy = objects.get(mesh.name)
                if copy is None:
                    issues.append(f"mesh {mesh.name} is not in the FBX")
                    continue
                for frame, want, have in zip(frames, source[(mesh.name, clip_name)],
                                             anim.deformed(copy, imported, action, frames)):
                    if len(want) != len(have):
                        issues.append(f"{mesh.name} has {len(have)} vertices in the FBX, {len(want)} here")
                        break
                    gap = max((Vector(a) - Vector(b)).length for a, b in zip(want, have))
                    if gap > tolerance:
                        issues.append(f"{mesh.name} in {clip_name} at frame {frame} is {gap:.5f} m off")
                        break
        for name in sorted(set(objects) - {m.name for m in meshes}):
            issues.append(f"mesh {name} is only in the FBX")
    finally:
        for kind in kinds:
            collection = getattr(bpy.data, kind)
            for block in [b for b in collection if b not in before[kind]]:
                collection.remove(block)
        for o in bpy.context.selected_objects:
            o.select_set(False)
        for o in state[1]:
            o.select_set(True)
        view_layer.objects.active = state[0]
        scene.frame_set(state[2])
    return issues


def rig_report(arm, meshes, max_bones=None, max_depth=None, max_influences=4, closed=True, tolerance=1e-4):
    """Every rig check in one dict {check: [issues]}, read by passed(): bone_issues; for each mesh mesh_issues,
    skin_issues and its world transform (parented to arm, but otherwise applied); clip_issues for each clip."""
    from .. import anim

    report = {"bones": bone_issues(arm, max_bones, max_depth)}
    for mesh in meshes:
        report[f"{mesh.name}: mesh"] = mesh_issues(mesh, closed)
        report[f"{mesh.name}: skin"] = skin_issues(mesh, arm, max_influences)
        report[f"{mesh.name}: transforms"] = [i for i in transform_issues(mesh) if i != f"parented to {arm.name}"]
    for action in anim.clips(arm):
        report[f"clip {action.name}"] = clip_issues(arm, action, tolerance)
    return report


RIG_CONTRACTS = Path(__file__).resolve().parents[1] / "contracts" / "rigs"


def rig_contract(type):
    """The contract dict in contracts/rigs/<type>.json: required bones with parent, rest roll (a number fixes it,
    null leaves it free) and Unity Humanoid / Godot SkeletonProfileHumanoid names ("unmapped" where none fits)."""
    path = RIG_CONTRACTS / f"{type}.json"
    if not path.is_file():
        known = sorted(p.stem for p in RIG_CONTRACTS.glob("*.json"))
        raise ValueError(f"no rig contract {type!r}; known: {known}")
    return json.loads(path.read_text(encoding="utf-8"))


def rig_contract_issues(arm, type):
    """One issue per required bone of the <type> contract that is missing, has another parent, or has a rest roll
    off the contract's fixed value. Extra bones pass. A bone whose expected parent is missing gets no parent issue,
    so one missing bone reports once."""
    if arm.type != "ARMATURE":
        return [f"{arm.name} is a {arm.type}, not an armature"]
    contract = rig_contract(type)
    have = {name: (parent, roll) for name, parent, _, _, roll, _ in skeleton(arm)}
    issues = []
    for b in contract["bones"]:
        name, parent, roll = b["name"], b["parent"], b.get("roll")
        if name not in have:
            issues.append(f"missing required {type} bone {name!r}")
            continue
        got_parent, got_roll = have[name]
        if got_parent != parent and (parent is None or parent in have):
            issues.append(f"bone {name!r} has parent {got_parent!r}, the {type} contract wants {parent!r}")
        if roll is not None and abs(got_roll - roll) > contract["roll_tolerance"]:
            issues.append(f"bone {name!r} has rest roll {got_roll:.4f}, the {type} contract fixes it at {roll}")
    return issues
