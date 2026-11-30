"""FBX export with fixed axes, units and transforms, and provenance stamping."""
from pathlib import Path

import bpy

from . import __version__, toolkit_commit

# The settings woo-runeforge and woo-rts already export with: metres; Blender +Z up becomes FBX +Y up and Blender's
# front (-Y) becomes FBX +Z; the axis change is baked into the vertices, so objects import with identity rotation
# and scale. Triangulated on export, because Unity drops concave polygons it cannot split.
FBX_SETTINGS = dict(
    use_selection=True, object_types={"MESH"}, use_mesh_modifiers=True, use_triangles=True,
    apply_unit_scale=True, apply_scale_options="FBX_SCALE_ALL", axis_forward="-Z", axis_up="Y",
    bake_space_transform=True, mesh_smooth_type="FACE", use_tspace=False, use_custom_props=True,
    add_leaf_bones=False, bake_anim=False, path_mode="STRIP", embed_textures=False,
)


def fbx(path, objects, **overrides):
    """Export objects to an FBX file with FBX_SETTINGS; keyword arguments override single settings."""
    objects = list(objects)
    if not objects:
        raise ValueError("fbx() needs at least one object")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with bpy.context.temp_override(selected_objects=objects, active_object=objects[0], object=objects[0]):
        result = bpy.ops.export_scene.fbx(filepath=str(path), **{**FBX_SETTINGS, **overrides})
    if result != {"FINISHED"}:
        raise RuntimeError(f"FBX export of {path} failed: {result}")
    return path


# Rigs: the same axes, units and baked space transform, plus the armature and every clip on an NLA track, sampled
# at every frame (simplify 0) so validate.fbx_rig_issues compares like with like. Blender's own bone axes (primary Y,
# secondary X) keep rest orientations through the round trip; no leaf bones are added.
FBX_RIG_SETTINGS = {**FBX_SETTINGS, "object_types": {"ARMATURE", "MESH"}, "bake_anim": True,
                    "bake_anim_use_nla_strips": True, "bake_anim_use_all_actions": False,
                    "bake_anim_force_startend_keying": True, "bake_anim_simplify_factor": 0.0,
                    "primary_bone_axis": "Y", "secondary_bone_axis": "X", "add_leaf_bones": False}


def fbx_rig(path, arm, meshes, **overrides):
    """Export an armature, the meshes bound to it and its clips (NLA strips) with FBX_RIG_SETTINGS."""
    return fbx(path, [arm, *meshes], **{**FBX_RIG_SETTINGS, **overrides})


# glTF/GLB, for Godot and anything else that reads glTF: Blender (x, y, z) becomes glTF (x, z, -y), metres,
# modifiers applied, one primitive per material, normals and the first UV layer written. Clips slide to time 0:
# otherwise a clip keyed from frame 1 keeps a 1/fps lead that engines count in its length (Godot: 1.0417 s, not 1.0).
GLTF_SETTINGS = dict(export_format="GLB", use_selection=True, export_yup=True, export_apply=True, export_extras=True,
                     export_texcoords=True, export_normals=True, export_materials="EXPORT",
                     export_anim_slide_to_zero=True)


def gltf(path, objects, **overrides):
    """Export objects to a GLB with GLTF_SETTINGS. The glTF exporter reads the real selection, not a temp_override,
    so the objects are selected for the call and the previous selection and active object are restored after."""
    objects = list(objects)
    if not objects:
        raise ValueError("gltf() needs at least one object")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    layer = bpy.context.view_layer
    previous = (layer.objects.active, [o for o in layer.objects if o.select_get()])
    for o in previous[1]:
        o.select_set(False)
    for o in objects:
        o.select_set(True)
    layer.objects.active = objects[0]
    try:
        result = bpy.ops.export_scene.gltf(filepath=str(path), **{**GLTF_SETTINGS, **overrides})
    finally:
        for o in objects:
            o.select_set(False)
        for o in previous[1]:
            o.select_set(True)
        layer.objects.active = previous[0]
    if result != {"FINISHED"}:
        raise RuntimeError(f"glTF export of {path} failed: {result}")
    return path


# What each engine imports. Unity and Unreal both import FBX_SETTINGS' file at the right scale with identity
# transforms (PLAN-v0.6.md, section 1); Godot's native path is glTF.
PRESETS = {"unity": "fbx", "unreal": "fbx", "godot": "glb"}


def for_engine(engine, path, objects):
    """Export objects for engine ("unity", "unreal" or "godot") with that engine's preset; path's suffix is
    replaced by the preset's (.fbx or .glb)."""
    if engine not in PRESETS:
        raise ValueError(f"unknown engine {engine!r}; known: {sorted(PRESETS)}")
    kind = PRESETS[engine]
    target = Path(path).with_suffix(f".{kind}")
    return fbx(target, objects) if kind == "fbx" else gltf(target, objects)


def provenance(generator, **fields):
    """Where an asset came from: generator (a repository-relative script path), toolkit version and commit,
    Blender version, plus caller fields such as asset_id, source_type or licence."""
    return {"generator": generator, "toolkit": __version__, "toolkit_commit": toolkit_commit(),
            "blender": bpy.app.version_string, **fields}


def stamp(objects, info):
    """Write info as custom properties woo_<key> on the objects (FBX user properties) and on the scene (.blend)."""
    for target in [*objects, bpy.context.scene]:
        for key, value in info.items():
            target[f"woo_{key}"] = str(value)
