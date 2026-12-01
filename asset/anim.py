"""Animation clips from plain values: one action per clip, each on its own NLA track, and sampling helpers.

Blender 5 actions are layered: curves live in action.layers[i].strips[j].channelbag(slot).fcurves, and
action.fcurves no longer exists. clip() keys through pose_bone.keyframe_insert, which creates the layer, strip and
slot. Clips sit on NLA tracks so the rig FBX preset (export.FBX_RIG_SETTINGS) writes every clip and nothing else,
and the armature is left with no active action so clips never stack. Tested on Blender 5.2.3 (README.md).
"""
import contextlib
import re

import bpy
from mathutils import Euler, Matrix, Quaternion

_CHANNELS = {"location": "location", "rotation": "rotation_quaternion", "scale": "scale"}
_BONE_PATH = re.compile(r'^pose\.bones\["((?:[^"\\]|\\.)*)"\]\.(location|rotation_quaternion|rotation_euler|'
                        r'rotation_axis_angle|scale)$')


def _quaternion(value):
    value = tuple(value)
    if len(value) == 3:
        return Euler(value, "XYZ").to_quaternion()
    if len(value) == 4:
        return Quaternion(value).normalized()
    raise ValueError(f"a rotation is (x, y, z) Euler radians or (w, x, y, z), got {value!r}")


def _rest(pose_bone):
    pose_bone.location = (0.0, 0.0, 0.0)
    pose_bone.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)
    pose_bone.scale = (1.0, 1.0, 1.0)


def fcurves(action):
    """Every F-curve of a layered action, across its layers, strips and slots."""
    return [f for layer in action.layers for strip in layer.strips for bag in strip.channelbags for f in bag.fcurves]


def clip(arm, name, keys, loop=False, interpolation="BEZIER"):
    """A new action named name, keyed on arm's pose bones and put on its own NLA track, also named name.

    keys: {bone name: [(frame, {"location": (x, y, z), "rotation": (x, y, z) Euler radians or (w, x, y, z),
    "scale": (x, y, z)}), ...]}; frames are whole numbers. Rotations are keyed as quaternions, Blender's default
    bone rotation mode, with each one on the same side of the sphere as the one before so the curve takes the
    short way. loop=True marks the clip (custom property woo_loop) and makes its curves cycle over its range.
    Raises ValueError, before changing anything, on an unknown bone or channel, a frame that is not a whole number,
    no keys, or a name an action already has.
    """
    if not keys or not any(keys.values()):
        raise ValueError(f"clip {name!r} has no keys")
    if name in bpy.data.actions:
        raise ValueError(f"an action named {name!r} already exists")
    for bone_name, frames in keys.items():
        if bone_name not in arm.pose.bones:
            raise ValueError(f"clip {name!r}: {arm.name} has no bone {bone_name!r}")
        for frame, channels in frames:
            if float(frame) != int(frame):
                raise ValueError(f"clip {name!r}: frame {frame} is not a whole number")
            unknown = set(channels) - set(_CHANNELS)
            if unknown:
                raise ValueError(f"clip {name!r}: unknown channels {sorted(unknown)}")
    data = arm.animation_data or arm.animation_data_create()
    previous, previous_slot = data.action, data.action_slot
    action = bpy.data.actions.new(name)
    data.action = action
    try:
        for bone_name, frames in keys.items():
            pose_bone = arm.pose.bones[bone_name]
            last = None
            for frame, channels in sorted(frames, key=lambda k: k[0]):
                _rest(pose_bone)
                for channel, value in channels.items():
                    path = _CHANNELS[channel]
                    if channel == "rotation":
                        value = _quaternion(value)
                        if last is not None and value.dot(last) < 0:
                            value = -value
                        last = value
                    setattr(pose_bone, path, value)
                    pose_bone.keyframe_insert(path, frame=int(frame), group=bone_name)
            _rest(pose_bone)
    finally:
        data.action = previous
        if previous is not None:
            data.action_slot = previous_slot
    for curve in fcurves(action):
        for point in curve.keyframe_points:
            point.interpolation = interpolation
    frames = [int(frame) for f in keys.values() for frame, _ in f]
    action.use_frame_range = True
    action.frame_start, action.frame_end = min(frames), max(frames)
    if loop:
        action["woo_loop"] = True
        action.use_cyclic = True
    track = data.nla_tracks.new()
    track.name = name
    track.strips.new(name, min(frames), action)
    return action


def clips(arm):
    """The armature's clips: the action of every NLA strip, in track order."""
    data = arm.animation_data
    return [s.action for t in data.nla_tracks for s in t.strips if s.action] if data else []


@contextlib.contextmanager
def solo(arm, action, scene=None):
    """Within the block, arm plays only action: NLA tracks muted, action active. Restores the action, its slot,
    the tracks' mute flags and the frame afterwards, also when the block raises."""
    scene = scene or bpy.context.scene
    data = arm.animation_data or arm.animation_data_create()
    state = (data.action, data.action_slot, [t.mute for t in data.nla_tracks], scene.frame_current)
    for t in data.nla_tracks:
        t.mute = True
    try:
        data.action = action
        if action is not None and action.slots and data.action_slot is None:
            data.action_slot = action.slots[0]
        yield scene
    finally:
        data.action = state[0]
        if state[0] is not None:
            data.action_slot = state[1]
        for t, mute in zip(data.nla_tracks, state[2]):
            t.mute = mute
        scene.frame_set(state[3])


def pose_at(arm, action, frame):
    """{bone name: (head, tail)} in world space at frame, with only action applied (None: the rest pose)."""
    with solo(arm, action) as scene:
        scene.frame_set(int(frame))
        return {b.name: (tuple(arm.matrix_world @ b.head), tuple(arm.matrix_world @ b.tail)) for b in arm.pose.bones}


def deformed(mesh, arm, action, frames):
    """[[world-space vertex positions] per frame] of the evaluated mesh, with only action applied."""
    result = []
    with solo(arm, action) as scene:
        for frame in frames:
            scene.frame_set(int(frame))
            evaluated = mesh.evaluated_get(bpy.context.evaluated_depsgraph_get())
            result.append([tuple(evaluated.matrix_world @ v.co) for v in evaluated.data.vertices])
    return result


def frames(action, step=1):
    """Every step-th frame of the action's range, always including the last. step is a whole number from 1."""
    if isinstance(step, bool) or not isinstance(step, int) or step < 1:
        raise ValueError(f"step must be a whole number of at least 1, got {step!r}")
    start, end = int(action.frame_range[0]), int(action.frame_range[1])
    picked = list(range(start, end + 1, step))
    return picked if picked[-1] == end else [*picked, end]


def bone_path(data_path):
    """The bone a pose-bone curve animates, or None for any other data path."""
    match = _BONE_PATH.match(data_path)
    return match.group(1).replace('\\"', '"').replace("\\\\", "\\") if match else None


def contract_bone_map(source_arm, type, provider=None):
    """{source bone: contract bone} for every bone of source_arm that the rig contract of type ("humanoid",
    "quadruped") names. provider=None: the source uses the contract's names. provider="meshy": the source uses the
    names in each contract bone's provider key (a provider-rigged skeleton); bones marked "unmapped" are left out.
    Raises ValueError when the contract has no names for provider."""
    from . import validate

    bones = validate.rig_contract(type)["bones"]
    key = provider or "name"
    if not all(key in b for b in bones):
        raise ValueError(f"the {type} rig contract has no {provider!r} bone names")
    names = {b[key]: b["name"] for b in bones if b[key] != "unmapped"}
    return {b.name: names[b.name] for b in source_arm.data.bones if b.name in names}


def retarget(source_arm, target_arm, bone_map, suffix=None):
    """Copy every clip of source_arm onto target_arm as a new clip named <clip><suffix> (default "@<target name>").

    bone_map: {source bone: target bone}, e.g. contract_bone_map(). Each mapped target bone gets the source bone's
    world-space rotation change from its rest pose, applied to the target's own rest pose, so differing rest poses
    and bone lengths work. A mapped target root (no parent) also gets the source root's world translation scaled by
    the ratio of the two roots' rest heights above their lowest mapped bone, so feet keep their contact. Every frame
    of the clip's range is baked (linear), the range and the woo_loop flag are kept. Scale 1 and a straight (not
    deformed) source object are assumed. Raises ValueError, before changing anything, on a bone_map bone the
    armatures lack, two sources mapped to one target, or a source without clips.
    Returns {"clips": [new actions], "unmapped_source": [source bones not in bone_map],
    "unmapped_target": [target bones no source drives]}, both sorted.
    """
    src, dst = source_arm.data.bones, target_arm.data.bones
    bad = [f"{s}->{t}" for s, t in bone_map.items() if s not in src or t not in dst]
    if bad:
        raise ValueError(f"bone_map names bones that {source_arm.name} or {target_arm.name} lacks: {bad}")
    if len(set(bone_map.values())) != len(bone_map):
        raise ValueError("bone_map maps two source bones to one target bone")
    sources = clips(source_arm)
    if not sources:
        raise ValueError(f"{source_arm.name} has no clips")
    suffix = f"@{target_arm.name}" if suffix is None else suffix
    inverse = {t: s for s, t in bone_map.items()}
    mws, mwt = source_arm.matrix_world, target_arm.matrix_world
    to_target = mwt.to_3x3().inverted()
    rest_s = {s: (mws @ src[s].matrix_local).to_3x3() for s in bone_map}
    rest_t = {t: (mwt @ dst[t].matrix_local).to_3x3() for t in inverse}

    def height(bones, mw, names):
        z = [(mw @ bones[n].head_local).z for n in names]
        return (mw @ bones[names[0]].head_local).z - min(z)

    roots = [t for t in inverse if dst[t].parent is None]
    ratio = 1.0
    if roots and height(src, mws, [inverse[roots[0]], *bone_map]) > 1e-6:
        ratio = height(dst, mwt, [roots[0], *inverse]) / height(src, mws, [inverse[roots[0]], *bone_map])
    order = sorted(dst, key=lambda b: len(b.parent_recursive))
    made = []
    for action in sources:
        keys = {t: [] for t in inverse}
        with solo(source_arm, action) as scene:
            for frame in frames(action):
                scene.frame_set(frame)
                pose = {}
                for b in order:
                    rel = b.parent.matrix_local.inverted() @ b.matrix_local if b.parent else b.matrix_local
                    base = pose[b.parent.name] @ rel if b.parent else b.matrix_local
                    position, rotation = base.translation, base.to_3x3()
                    if b.name in inverse:
                        s = inverse[b.name]
                        world = mws @ source_arm.pose.bones[s].matrix
                        rotation = to_target @ (world.to_3x3() @ rest_s[s].inverted()) @ rest_t[b.name]
                        if b.parent is None:
                            delta = world.translation - (mws @ src[s].matrix_local).translation
                            position = b.matrix_local.translation + to_target @ (delta * ratio)
                    pose[b.name] = Matrix.Translation(position) @ rotation.to_4x4()
                    if b.name in inverse:
                        parent = pose[b.parent.name] if b.parent else Matrix.Identity(4)
                        basis = rel.inverted() @ parent.inverted() @ pose[b.name]
                        channels = {"rotation": tuple(basis.to_quaternion().normalized())}
                        if b.parent is None:
                            channels["location"] = tuple(basis.translation)
                        keys[b.name].append((frame, channels))
        made.append(clip(target_arm, f"{action.name}{suffix}", keys, loop=bool(action.get("woo_loop")),
                         interpolation="LINEAR"))
    return {"clips": made, "unmapped_source": sorted(set(src.keys()) - set(bone_map)),
            "unmapped_target": sorted(set(dst.keys()) - set(inverse))}
