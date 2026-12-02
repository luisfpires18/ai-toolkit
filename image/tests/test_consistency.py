"""image/cli.py consistency on sprites drawn with Pillow at test time. No network, no Blender."""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # the folder that holds image/ and common/
from image.tests.test_image import cli_run  # noqa: E402

FILL = [(220, 60, 60, 255), (60, 200, 60, 255), (250, 220, 40, 255)]
BLACK = (0, 0, 0, 255)


def sprite(path, size=(32, 32), box=(10, 8, 22, 28), outline=1, stray=None, mode="RGBA"):
    """A striped body with a black outline `outline` px wide, standing in box (left, top, right, bottom exclusive)
    on a transparent canvas; stray=(x, y, colour) paints one extra pixel."""
    image = Image.new("RGBA", size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    left, top, right, bottom = box
    draw.rectangle((left, top, right - 1, bottom - 1), fill=BLACK)
    for y in range(top + outline, bottom - outline):
        draw.line((left + outline, y, right - 1 - outline, y), fill=FILL[(y // 3) % 3])
    if stray:
        image.putpixel(stray[:2], stray[2])
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    (image if mode == "RGBA" else image.convert(mode)).save(path)
    return Path(path)


class ConsistencyTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.ref = self.dir / "reference"
        sprite(self.ref / "idle.png")
        sprite(self.ref / "walk.png", box=(10, 6, 22, 28))  # taller, same feet

    def run_set(self, *args):
        return cli_run("consistency", self.dir / "set", "--reference", self.ref, *args)

    def test_matching_set_passes_and_lists_owner_review_without_verdict(self):
        sprite(self.dir / "set" / "attack.png", box=(9, 10, 23, 28))
        sprite(self.dir / "set" / "hurt.png")
        code, line, report = self.run_set()
        self.assertEqual((code, line), (0, "PASS"))
        self.assertEqual([o["passed"] for o in report["objective"]], [True, True])
        self.assertEqual(set(report["objective"][0]["checks"]), {"size", "alpha", "palette", "pivot", "outline"})
        self.assertEqual(report["reference_facts"]["pivot"], [16.0, 28])
        self.assertEqual(report["reference_facts"]["outline"], 1)
        self.assertEqual([r["verdict"] for r in report["owner_review"]], [None, None])
        self.assertEqual(report["owner_review"][0]["items"], ["style fit", "readability", "appeal"])

    def test_shifted_pivot_and_off_palette_colour_fail_with_both_reasons(self):
        sprite(self.dir / "set" / "bad.png", box=(13, 8, 25, 28), stray=(18, 15, (255, 105, 180, 255)))
        code, line, report = self.run_set()
        self.assertEqual(code, 1)
        self.assertTrue(line.startswith("FAIL: bad.png: "))
        issues = report["objective"][0]["issues"]
        self.assertEqual(len(issues), 2)
        self.assertIn("pivot [19.0, 28] is 3.0 px from the reference [16.0, 28], tolerance 1 px", issues[1])
        self.assertIn("off the reference palette", issues[0])
        self.assertIn("#ff69b4", issues[0])
        checks = report["objective"][0]["checks"]
        self.assertEqual((checks["pivot"]["passed"], checks["palette"]["passed"]), (False, False))
        self.assertTrue(checks["size"]["passed"] and checks["outline"]["passed"] and checks["alpha"]["passed"])
        self.assertIsNone(report["owner_review"][0]["verdict"])

    def test_near_colour_and_one_px_pivot_shift_pass(self):
        sprite(self.dir / "set" / "ok.png", box=(11, 8, 23, 28), stray=(15, 15, (225, 66, 58, 255)))
        self.assertEqual(self.run_set()[:2], (0, "PASS"))

    def test_size_outline_and_alpha_fail(self):
        sprite(self.dir / "set" / "big.png", size=(40, 32))
        sprite(self.dir / "set" / "thick.png", outline=2)
        sprite(self.dir / "set" / "opaque.png", mode="RGB")
        _, _, report = self.run_set()
        reasons = {Path(o["file"]).name: o["issues"] for o in report["objective"]}
        self.assertEqual(reasons["big.png"], ["big.png: size is 40x32, reference is 32x32"])
        self.assertEqual(reasons["thick.png"], ["thick.png: outline width [2] px, reference 1 px, tolerance 0 px"])
        self.assertTrue(reasons["opaque.png"][0].startswith("opaque.png: alpha "))

    def test_profile_loosens_thresholds(self):
        sprite(self.dir / "set" / "bad.png", box=(13, 8, 25, 28), stray=(18, 15, (255, 105, 180, 255)))
        profile = self.dir / "loose.json"
        profile.write_text(json.dumps({"pivot_tolerance_px": 3, "palette_off_share": 0.01}))
        code, line, report = self.run_set("--profile", profile)
        self.assertEqual((code, line), (0, "PASS"))
        self.assertEqual(report["profile"]["pivot_tolerance_px"], 3)

    def test_frame_grid_per_frame_pivot(self):
        def sheet(path, second_box):
            image = Image.new("RGBA", (64, 32), (0, 0, 0, 0))
            for x, box in ((0, (10, 8, 22, 28)), (32, second_box)):
                sprite(self.dir / "frame.png", box=box)
                image.paste(Image.open(self.dir / "frame.png"), (x, 0))
            path.parent.mkdir(parents=True, exist_ok=True)
            image.save(path)
        self.ref = self.dir / "refsheet"
        sheet(self.ref / "walk.png", (10, 8, 22, 28))
        sheet(self.dir / "set" / "good.png", (10, 9, 22, 28))
        sheet(self.dir / "set" / "clipped.png", (24, 8, 32, 28))
        profile = self.dir / "sheet.json"
        profile.write_text(json.dumps({"frame": [32, 32]}))
        _, _, report = self.run_set("--profile", profile)
        result = {Path(o["file"]).name: o for o in report["objective"]}
        self.assertTrue(result["good.png"]["passed"])
        self.assertEqual(result["clipped.png"]["checks"]["pivot"]["value"], [[16.0, 28], [28.0, 28]])
        self.assertIn("frame grid: frame row 0 column 1 touches its edge", result["clipped.png"]["issues"][0])

    def test_bad_profile_and_mixed_reference_fail(self):
        sprite(self.dir / "set" / "a.png")
        profile = self.dir / "typo.json"
        profile.write_text(json.dumps({"palete_distance": 10}))
        self.assertEqual(self.run_set("--profile", profile)[1],
                         f"FAIL: profile {profile} has unknown keys: palete_distance")
        sprite(self.ref / "wide.png", size=(40, 32))
        self.assertEqual(self.run_set()[1], "FAIL: reference set mixes sizes 32x32, 40x32: it must be one size")


if __name__ == "__main__":
    unittest.main()
