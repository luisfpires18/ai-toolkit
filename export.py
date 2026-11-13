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
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    objects = list(objects)
    with bpy.context.temp_override(selected_objects=objects, active_object=objects[0], object=objects[0]):
        result = bpy.ops.export_scene.fbx(filepath=str(path), **{**FBX_SETTINGS, **overrides})
    if result != {"FINISHED"}:
        raise RuntimeError(f"FBX export of {path} failed: {result}")
    return path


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
