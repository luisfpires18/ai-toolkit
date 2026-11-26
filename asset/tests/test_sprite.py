"""Sprite sheets from an animated GLB, and the sheet check on good and broken sheets."""
import tempfile
import unittest
from pathlib import Path

import bpy
import numpy as np

from asset import reset_scene, sprite


def animated_glb(path):
    """A cube with two clips, bob (up) and slide (sideways), exported as GLB."""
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


class SpriteTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp())
        model = animated_glb(cls.dir / "box.glb")
        cls.made = sprite.sheets(model, cls.dir / "out", angles=2, anims=["bob", "slide"], count=3, size=32,
                                 samples=4)

    def test_one_sheet_per_clip_passes_check(self):
        self.assertEqual(sorted(self.made), ["bob", "slide"])
        for path in self.made.values():
            self.assertEqual(sprite.sheet_issues(path, (32, 32), grid=(3, 2)), [])

    def test_frames_move(self):
        pixels = sprite._pixels(self.made["bob"])[..., 3]
        first, second = pixels[:32, :32], pixels[:32, 32:64]
        self.assertGreater(np.abs(first - second).max(), 0.5, "the cube moves between frames")

    def test_unknown_clip(self):
        with self.assertRaisesRegex(ValueError, "no animation 'run'"):
            sprite.sheets(self.dir / "box.glb", self.dir / "out", anims=["run"])

    def test_check_catches_broken_sheets(self):
        path = self.made["bob"]
        self.assertIn("not a whole number", sprite.sheet_issues(path, (30, 30))[0])
        self.assertIn("expected 4x2", sprite.sheet_issues(path, (32, 32), grid=(4, 2))[0])
        # 16 px frames cut through the 32 px sprites
        self.assertTrue(any("touches its edge" in i for i in sprite.sheet_issues(path, (16, 16))))
        opaque = sprite._pixels(path)
        opaque[..., 3] = 1.0
        self.assertIn("no transparent pixels", sprite.sheet_issues(sprite._save(opaque, self.dir / "flat.png"),
                                                                   (32, 32))[0])
        empty = np.zeros((32, 64, 4), dtype=np.float32)
        empty[8:24, 8:24, 3] = 1.0
        issues = sprite.sheet_issues(sprite._save(empty, self.dir / "gap.png"), (32, 32))
        self.assertEqual(issues, ["frame row 0 column 1 is empty"])


if __name__ == "__main__":
    unittest.main()
