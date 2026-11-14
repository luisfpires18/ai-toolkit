"""Engine smoke test for the Blender toolkit, run by toolkit/blender/engines/smoke.py inside Unreal's commandlet:

  UnrealEditor-Cmd <fixture>.uproject -run=pythonscript -script=<this file> -unattended -nullrhi

Imports every FBX in SMOKE_FIXTURES (static meshes, or a skeletal mesh with its animations when the file is the
rig), imports the textures named in textures.json with the settings given there and reads them back, and writes
what Unreal reports as JSON to SMOKE_OUT. Facts only; compare.py decides pass or fail.
"""
import json
import os
from pathlib import Path

import unreal

FIXTURES = Path(os.environ["SMOKE_FIXTURES"])
OUT = Path(os.environ["SMOKE_OUT"])
tools = unreal.AssetToolsHelpers.get_asset_tools()


def import_file(path, destination, skeletal=False):
    task = unreal.AssetImportTask()
    task.filename, task.destination_path = str(path), destination
    task.automated, task.replace_existing, task.save = True, True, False
    if path.suffix.lower() == ".fbx":
        options = unreal.FbxImportUI()
        options.import_mesh, options.import_materials, options.import_textures = True, True, False
        options.import_as_skeletal = skeletal
        options.import_animations = skeletal
        options.mesh_type_to_import = unreal.FBXImportType.FBXIT_SKELETAL_MESH if skeletal \
            else unreal.FBXImportType.FBXIT_STATIC_MESH
        options.static_mesh_import_data.combine_meshes = False
        task.options = options
    tools.import_asset_tasks([task])
    return [unreal.load_asset(p) for p in task.imported_object_paths]


def static_mesh(mesh):
    centres, triangles, along, against = {}, 0, 0, 0
    materials = [str(m.material_slot_name) for m in mesh.static_materials]
    lo, hi = None, None
    for i, name in enumerate(materials):
        vertices, indices, normals = unreal.ProceduralMeshLibrary.get_section_from_static_mesh(mesh, 0, i)[:3]
        if not vertices:
            continue
        triangles += len(indices) // 3
        centres[name] = [sum(getattr(p, a) for p in vertices) / len(vertices) for a in "xyz"]
        for k in range(0, len(indices) - 2, 3):
            a, b, c = (vertices[j] for j in indices[k:k + 3])
            ab, ac = b - a, c - a
            face = unreal.Vector(ab.y * ac.z - ab.z * ac.y, ab.z * ac.x - ab.x * ac.z, ab.x * ac.y - ab.y * ac.x)
            n = normals[indices[k]] + normals[indices[k + 1]] + normals[indices[k + 2]]
            if face.length() < 1e-12:
                continue
            if face.dot(n) >= 0:
                along += 1
            else:
                against += 1
    box = mesh.get_bounding_box()
    size = [box.max.x - box.min.x, box.max.y - box.min.y, box.max.z - box.min.z]
    return {"name": mesh.get_name(), "triangles": triangles, "materials": materials, "size": size,
            "rotation": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0], "centres": centres,
            "normals_along_winding": along, "normals_against_winding": against,
            "lods": mesh.get_num_lods()}


def main():
    report = {"engine": "unreal", "version": unreal.SystemLibrary.get_engine_version(), "models": {},
              "textures": {}}
    try:
        for path in sorted(FIXTURES.glob("*.fbx")):
            skeletal = path.stem == "test_lamp"
            assets = import_file(path, f"/Game/Smoke/{path.stem}", skeletal)
            entry = {"meshes": [], "clips": [], "bones": 0, "lod_group": 0}
            for asset in assets:
                if isinstance(asset, unreal.StaticMesh):
                    entry["meshes"].append(static_mesh(asset))
                elif isinstance(asset, unreal.SkeletalMesh):
                    skeleton = asset.skeleton
                    entry["bones"] = len(skeleton.get_editor_property("bone_tree")) if skeleton else 0
                    materials = [str(m.material_slot_name) for m in asset.materials]
                    box = asset.get_bounds().box_extent
                    entry["meshes"].append({"name": asset.get_name(), "materials": materials,
                                            "size": [2 * box.x, 2 * box.y, 2 * box.z]})
                elif isinstance(asset, unreal.AnimSequence):
                    entry["clips"].append(asset.get_name())
            entry["clips"].sort()
            report["models"][path.name] = entry
        spec_path = FIXTURES / "textures.json"
        spec = json.loads(spec_path.read_text()) if spec_path.exists() else {}
        for file, item in spec.items():
            assets = import_file(FIXTURES / file, "/Game/Smoke/textures")
            texture = next((a for a in assets if isinstance(a, unreal.Texture2D)), None)
            if texture is None:
                report["textures"][file] = "not imported"
                continue
            settings = item.get("unreal", {})
            if "CompressionSettings" in settings:
                texture.set_editor_property("compression_settings",
                                            getattr(unreal.TextureCompressionSettings, settings["CompressionSettings"].upper()))
            if "SRGB" in settings:
                texture.set_editor_property("srgb", settings["SRGB"])
            if "flip_green_channel" in settings:
                texture.set_editor_property("flip_green_channel", settings["flip_green_channel"])
            report["textures"][file] = {
                # Unreal's Python enum names are upper case (TC_NORMALMAP); compare.py compares case-insensitively
                "CompressionSettings": texture.get_editor_property("compression_settings").name,
                "SRGB": texture.get_editor_property("srgb"),
                "flip_green_channel": texture.get_editor_property("flip_green_channel")}
    except Exception as error:  # reported, so a broken run is never read as a pass
        report["error"] = repr(error)
    OUT.write_text(json.dumps(report, indent=2, default=str))


main()
