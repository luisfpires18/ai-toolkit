"""Example: sprite sheets of a two-clip cube packed for Godot, Unity and RPG Maker MZ.

  bash scripts/blender.sh asset/examples/atlas.py

Writes asset/examples/out/atlas/: box.glb, sheets/ (8 angles x 4 frames of 64 px, clips bob and slide), then godot/
(atlas.png + frames.tres: 16 animations <sheet name>_<direction>, e.g. box_bob_down, 4 frames each), unity/ (atlas.png + atlas.json: 64 rects)
and rpgmaker/ ($bob.png and $slide.png, 192x256). Each is the same as `cli.py atlas <sheets> --engine E --out D`.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import bpy  # noqa: E402

from asset import atlas, reset_scene, sprite  # noqa: E402

OUT = Path(__file__).resolve().parent / "out" / "atlas"


def box(path):
    """A cube with two looping clips, bob (up) and slide (sideways), exported as GLB."""
    reset_scene()
    bpy.ops.mesh.primitive_cube_add(size=0.5)
    cube = bpy.context.object
    cube.name = "Box"
    for name, axis in (("bob", 2), ("slide", 0)):
        cube.location = (0, 0, 0)
        cube.keyframe_insert("location", frame=1)
        cube.location[axis] = 0.5
        cube.keyframe_insert("location", frame=11)
        action = cube.animation_data.action
        action.name = name
        cube.animation_data.nla_tracks.new().strips.new(name, 1, action)
        cube.animation_data.action = None
    bpy.ops.export_scene.gltf(filepath=str(path), export_animations=True, export_animation_mode="ACTIONS")
    return path


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    model = box(OUT / "box.glb")
    sheets = list(sprite.sheets(model, OUT / "sheets", angles=8, count=4, size=64).values())
    failed = False
    for engine in atlas.ENGINES:
        issues, report = atlas.atlas(sheets, engine, OUT / engine)
        print(engine, "PASS" if not issues else f"FAIL: {issues[0]}", report.get("animations", report.get("size")))
        failed |= bool(issues)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
