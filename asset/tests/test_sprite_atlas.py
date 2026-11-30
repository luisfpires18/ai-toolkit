"""Atlas output for Godot, Unity and RPG Maker MZ from sprite sheets."""
import json
import re
import tempfile
import unittest
from pathlib import Path

import numpy as np

from asset import atlas, sprite
from test_sprite import animated_glb


class AtlasTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp())
        model = animated_glb(cls.dir / "box.glb")
        cls.sheets = list(sprite.sheets(model, cls.dir / "sheets", angles=4, anims=["bob", "slide"], count=4,
                                        size=32, samples=4).values())

    def run_engine(self, engine, sheets=None, **kw):
        out = self.dir / engine
        issues, report = atlas.atlas(sheets or self.sheets, engine, out, **kw)
        self.assertEqual(issues, [])
        return out, report

    def test_godot_spriteframes_text(self):
        out, report = self.run_engine("godot", angles=4)
        text = (out / "frames.tres").read_text()
        self.assertTrue(text.startswith("[gd_resource type=\"SpriteFrames\""))
        names = re.findall(r'"name": &"(\w+)"', text)
        self.assertEqual(len(names), 2 * 4)  # 2 clips x 4 directions
        self.assertIn("box_bob_down", names)
        self.assertEqual(report["animations"]["box_slide_up"], 4)
        regions = re.findall(r"region = Rect2\((\d+), (\d+), 32, 32\)", text)
        self.assertEqual(len(regions), 2 * 4 * 4)
        self.assertEqual(len(set(regions)), len(regions))
        self.assertIn('path="res://atlas.png"', text)
        w, h = report["size"]
        self.assertTrue(all(int(x) + 32 <= w and int(y) + 32 <= h for x, y in regions))

    def test_unity_one_rect_per_frame_bottom_left(self):
        out, report = self.run_engine("unity", angles=4)
        data = json.loads((out / "atlas.json").read_text())
        self.assertEqual(data["origin"], "bottom-left")
        self.assertEqual(len(data["sprites"]), 32)
        w, h = data["size"]
        self.assertEqual((w, h), tuple(report["size"]))
        alpha = sprite._pixels(out / "atlas.png")[..., 3]
        self.assertEqual(alpha.shape, (h, w))
        for s in data["sprites"]:
            r = s["rect"]
            top = h - r["y"] - r["h"]  # back to the PNG's top-down rows
            self.assertGreater(alpha[top:top + r["h"], r["x"]:r["x"] + r["w"]].max(), 0, s["name"])
        first = data["sprites"][0]["rect"]  # box_bob_down_0 sits in the top-left of the PNG
        self.assertEqual((first["x"], first["y"]), (0, h - 32))

    def test_rpgmaker_sheet_size_and_directions(self):
        out, report = self.run_engine("rpgmaker", angles=4)
        self.assertEqual(report["size"], [96, 128])
        path = out / "$box_bob.png"
        self.assertEqual(sprite.sheet_issues(path, (32, 32), grid=(3, 4)), [])
        src, mz = sprite._pixels(self.sheets[0]), sprite._pixels(path)
        # MZ rows: down, left, right, up = source rows 0, 1, 3, 2; 4 frames give columns 0, 1, 2
        for row, source in enumerate([0, 1, 3, 2]):
            for col in range(3):
                np.testing.assert_array_equal(mz[row * 32:(row + 1) * 32, col * 32:(col + 1) * 32],
                                              src[source * 32:(source + 1) * 32, col * 32:(col + 1) * 32])

    def test_rpgmaker_fails_without_four_directions(self):
        two = sprite.sheets(self.dir / "box.glb", self.dir / "two", angles=2, anims=["bob"], count=3, size=32,
                            samples=4)
        issues, _ = atlas.atlas(list(two.values()), "rpgmaker", self.dir / "mz2", angles=2)
        self.assertIn("down, left, right and up", issues[0])
        self.assertEqual(atlas.mz_columns(8), [0, 2, 4])
        self.assertEqual(atlas.mz_columns(3), [0, 1, 2])
        self.assertEqual(atlas.mz_rows(8), [0, 2, 6, 4])

    def test_bad_sheet_is_reported(self):
        issues, _ = atlas.atlas(self.sheets, "godot", self.dir / "bad", angles=4, frame=(30, 30))
        self.assertIn("not a whole number", issues[0])


if __name__ == "__main__":
    unittest.main()
