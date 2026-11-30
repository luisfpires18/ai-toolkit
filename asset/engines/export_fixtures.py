"""Build the engine smoke-test fixtures inside Blender and write what each engine should report.

Run by engines/smoke.py (or by hand):

  bash scripts/blender.sh asset/engines/export_fixtures.py -- --out DIR

Writes, in DIR: the orientation marker (marker.fbx, marker.glb), the hammer with its LODs (test_hammer_lods.fbx,
test_hammer_lods.glb), the panel with its baked maps and manifest (test_panel.fbx, test_panel.glb, the PNGs), the
lamp rig (test_lamp.fbx, test_lamp.glb), the contract humanoid with its walk clip (humanoid.fbx, humanoid.glb and
humanoid_avatar.txt, its Unity bone map), the box sprites for Godot (atlas.png, frames.tres), and expected.json: per
fixture the triangles, materials and dimensions Blender built, the marker's part centres, the LOD count, the lamp's
bones and clips, the panel's map kinds, the humanoid's clip lengths and final poses, and the sprite frame counts.
"""
import argparse
import importlib.util
import json
import sys
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from asset import anim, export, geometry as geo, manifest, materials as mat, reset_scene, validate  # noqa: E402,E501

EXAMPLES = ROOT / "asset" / "examples"
# The marker: a base, an up post, a nub on the front (-Y) and one on +X, one material each, so each engine's axis
# mapping can be read from where each part lands.
MARKER = (("Base", (0.2, 0.2, 0.02), (0.0, 0.0, 0.01)), ("Up", (0.02, 0.02, 0.3), (0.0, 0.0, 0.17)),
          ("Front", (0.04, 0.1, 0.04), (0.0, -0.15, 0.04)), ("Right", (0.06, 0.04, 0.04), (0.13, 0.0, 0.04)))


def load(name):
    spec = importlib.util.spec_from_file_location(name, EXAMPLES / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def facts(obj):
    s = validate.stats(obj)
    return {"triangles": s["triangles"], "materials": sorted(s["materials"]), "dimensions": s["dimensions"]}


def marker(out):
    reset_scene()
    parts = []
    for name, size, location in MARKER:
        part = geo.box(name, size, location=location)
        part.data.materials.append(mat.pbr(name, (0.5, 0.5, 0.5)))
        parts.append(part)
    obj = geo.export_copy(parts, "marker")
    export.fbx(out / "marker.fbx", [obj])
    export.gltf(out / "marker.glb", [obj])
    return {**facts(obj), "fbx": "marker.fbx", "glb": "marker.glb",
            "centres": {name: list(location) for name, _size, location in MARKER}}


def hammer_lods(out):
    module = load("hammer_lods")
    if module.main(["--out", str(out / "hammer_lods"), "--size", "64", "--samples", "2"]):
        raise RuntimeError("hammer_lods.py failed")
    lods = [bpy.data.objects[f"test_hammer_LOD{i}"] for i in range(3)]
    export.fbx(out / "test_hammer_lods.fbx", lods)
    export.gltf(out / "test_hammer_lods.glb", lods)
    return {**facts(lods[0]), "fbx": "test_hammer_lods.fbx", "glb": "test_hammer_lods.glb", "lods": len(lods),
            "lod_triangles": [validate.triangle_count(o) for o in lods]}


def panel(out):
    module = load("panel")
    folder = out / "panel"
    if module.main(["--out", str(folder), "--size", "256", "--samples", "4", "--density", "256",
                    "--views", "three_quarter"]):
        raise RuntimeError("panel.py failed")
    obj = bpy.data.objects["test_panel"]
    export.fbx(out / "test_panel.fbx", [obj])
    export.gltf(out / "test_panel.glb", [obj])
    record = json.loads((folder / "test_panel.json").read_text())
    textures = {}
    for texture in record["textures"]:
        target = out / Path(texture["file"]).name
        target.write_bytes((folder / texture["file"]).read_bytes())
        textures[target.name] = texture["map"]
    return {**facts(obj), "fbx": "test_panel.fbx", "glb": "test_panel.glb", "textures": textures}


def lamp(out):
    module = load("lamp")
    if module.main(["--out", str(out / "lamp"), "--size", "64", "--samples", "2"]):
        raise RuntimeError("lamp.py failed")
    mesh, arm = bpy.data.objects["test_lamp"], bpy.data.objects["test_lamp_rig"]
    export.fbx_rig(out / "test_lamp.fbx", arm, [mesh])
    export.gltf(out / "test_lamp.glb", [mesh, arm], export_animation_mode="NLA_TRACKS")
    return {**facts(mesh), "fbx": "test_lamp.fbx", "glb": "test_lamp.glb", "bones": len(arm.data.bones),
            "clips": [c.name for c in anim.clips(arm)]}


def humanoid(out):
    """The contract humanoid with its walk clip (examples/rigs.py), bones only: a Humanoid avatar is built from the
    skeleton's transforms, so no skinned mesh is needed. The bone map for Unity's avatar comes from the contract."""
    reset_scene()
    module = load("rigs")
    arm = module.humanoid()
    module.walk(arm)
    export.fbx_rig(out / "humanoid.fbx", arm, [])
    # Slid to zero: the glTF exporter otherwise keeps the clip at frame 1's time, and Godot's Animation.length then
    # includes that 1/fps lead (1.0417 s for this 1.0 s clip, found by the first playback run on 2026-11-30).
    export.gltf(out / "humanoid.glb", [arm], export_animations=True, export_animation_mode="NLA_TRACKS",
                export_anim_slide_to_zero=True)
    contract = json.loads((ROOT / "asset" / "contracts" / "rigs" / "humanoid.json").read_text())
    (out / "humanoid_avatar.txt").write_text("".join(f"{b['name']}={b['unity']}\n" for b in contract["bones"]
                                                     if b.get("unity", "unmapped") != "unmapped"))
    scene = bpy.context.scene
    fps = scene.render.fps / scene.render.fps_base
    clips, poses = {}, {}
    for action in anim.clips(arm):
        start, end = action.frame_range
        clips[action.name] = (end - start) / fps
        # The pose at the clip's last frame, each bone's head in armature space, for Godot's final pose.
        with anim.solo(arm, action):
            scene.frame_set(int(end))
            poses[action.name] = {b.name: list(arm.matrix_world @ b.head) for b in arm.pose.bones}
    return {"fbx": "humanoid.fbx", "glb": "humanoid.glb", "bones": len(arm.data.bones), "clips": clips,
            "final_pose": poses}


def sprites(out):
    """examples/atlas.py's two-clip box (8 angles x 4 frames) packed for Godot: atlas.png and frames.tres, whose
    texture path res://atlas.png is the Godot project's root. Frame counts per animation from the packer."""
    module = load("atlas")
    folder = out / "atlas"
    sheets = list(module.sprite.sheets(module.box(folder / "box.glb"), folder / "sheets", angles=8, count=4,
                                       size=64).values())
    issues, report = module.atlas.atlas(sheets, "godot", out)
    if issues:
        raise RuntimeError(f"atlas failed: {issues[0]}")
    return {"tres": "frames.tres", "animations": report["animations"], "fps": module.atlas.FPS}


def main(argv):
    parser = argparse.ArgumentParser(prog="export_fixtures.py")
    parser.add_argument("--out", type=Path, required=True)
    out = parser.parse_args(argv).out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    expected = {"blender": bpy.app.version_string, "marker": marker(out), "hammer_lods": hammer_lods(out),
                "panel": panel(out), "lamp": lamp(out), "humanoid": humanoid(out), "sprites": sprites(out),
                "axes": manifest.ENGINE_AXES}
    # What each engine's importer is told per texture, from the manifest's ENGINE_IMPORT: the engine scripts apply
    # it and read it back.
    expected["textures"] = {file: {"kind": kind, **{e: manifest.ENGINE_IMPORT[e].get(kind, {})
                                                    for e in manifest.ENGINE_IMPORT}}
                            for file, kind in expected["panel"]["textures"].items()}
    (out / "textures.json").write_text(json.dumps(expected["textures"], indent=2))
    (out / "expected.json").write_text(json.dumps(expected, indent=2))
    print(f"FIXTURES written to {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []))
