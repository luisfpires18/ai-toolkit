"""image/cli.py check and fit on small images made with Pillow at test time. No Blender."""
import contextlib
import hashlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # the folder that holds image/ and common/
from common import licences  # noqa: E402
from image import cli  # noqa: E402


def cli_run(*argv):
    """Run the CLI in process; return (exit code, the printed line, the JSON report)."""
    report = Path(tempfile.mkdtemp()) / "report.json"
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = cli.main([*map(str, argv), "--report", str(report)])
    return code, out.getvalue().strip(), json.loads(report.read_text())


def pixel_art(path, size=(20, 12)):
    """A 4-colour sprite with hard edges on a transparent background, off its border."""
    image = Image.new("RGBA", size, (0, 0, 0, 0))
    colours = [(200, 30, 30, 255), (30, 200, 30, 255), (30, 30, 200, 255), (250, 220, 40, 255)]
    for x in range(3, size[0] - 3):
        for y in range(2, size[1] - 2):
            image.putpixel((x, y), colours[(x // 3 + y // 2) % 4])
    image.save(path)
    return Path(path)


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class ImageTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.art = pixel_art(self.dir / "hero.png")

    def test_check_passes_with_no_limits_and_reports_facts(self):
        code, line, report = cli_run("check", self.art)
        self.assertEqual((code, line), (0, "PASS"))
        self.assertEqual((report["size"], report["mode"], report["alpha"]), ([20, 12], "RGBA", True))

    def test_check_each_limit(self):
        Image.new("RGB", (20, 12), (9, 9, 9)).save(self.dir / "flat.png")
        _, _, report = cli_run("check", self.dir / "flat.png", "--size", "16x16", "--pot", "--alpha", "--mode",
                               "RGBA", "--max-bytes", "10")
        self.assertEqual(report["issues"][:4], ["size is 20x12, expected 16x16",
                                                "20x12 is not a power of two on each side",
                                                "no alpha channel (mode RGB): export RGBA",
                                                "colour mode is RGB, expected RGBA"])
        self.assertRegex(report["issues"][4], r"^\d+ bytes is over the 10 byte limit$")
        self.assertEqual(cli_run("check", self.art, "--size", "20x12", "--alpha", "--mode", "RGBA")[0], 0)

    def test_check_power_of_two(self):
        Image.new("RGBA", (64, 16)).save(self.dir / "pot.png")
        self.assertNotIn("power of two", " ".join(cli_run("check", self.dir / "pot.png", "--pot")[2]["issues"]))

    def test_check_empty_and_clipped_frames(self):
        Image.new("RGBA", (8, 8)).save(self.dir / "empty.png")
        self.assertEqual(cli_run("check", self.dir / "empty.png")[2]["issues"],
                         ["image is empty: every pixel is transparent"])
        self.assertEqual(cli_run("check", self.art, "--frame", "10x12")[2]["issues"],
                         ["frame row 0 column 0 touches its edge", "frame row 0 column 1 touches its edge"])
        self.assertEqual(cli_run("check", self.art, "--frame", "20x12")[0], 0)

    def test_fit_nearest_adds_no_colours(self):
        code, line, report = cli_run("fit", self.art, "--size", "64x64", "--out", self.dir / "out", "--filter",
                                     "nearest", "--trim", "--pad")
        self.assertEqual((code, line), (0, "PASS"))
        source, made = Image.open(self.art), Image.open(report["output"])
        self.assertEqual(made.size, (64, 64))
        new = {c for _, c in made.getcolors(65536)} - {c for _, c in source.getcolors(65536)}
        self.assertEqual(new, set(), "nearest must only reuse source colours")
        self.assertEqual(report["trimmed_to"], [3, 2, 17, 10])

    def test_fit_pivot_places_image_and_reports_it(self):
        # trimmed 14x8 scaled into 28x28 is 28x16; bottom-left pivot puts it on the frame's bottom edge
        _, _, report = cli_run("fit", self.art, "--size", "28x28", "--out", self.dir / "a", "--filter", "nearest",
                               "--trim", "--pad", "--pivot", "bottom-left")
        self.assertEqual(report["pivot"], {"name": "bottom-left", "pixel": [0.0, 28.0], "normalized": [0.0, 1.0],
                                           "image_box": [0, 12, 28, 28]})
        self.assertEqual(Image.open(report["output"]).getchannel("A").getbbox(), (0, 12, 28, 28))
        # x,y: the image's bottom centre stands on frame pixel (20, 24)
        _, _, report = cli_run("fit", self.art, "--size", "40x40", "--out", self.dir / "b", "--filter", "nearest",
                               "--trim", "--pad", "--pivot", "20,24")
        self.assertEqual(report["pivot"]["normalized"], [0.5, 0.6])
        self.assertEqual(Image.open(report["output"]).getchannel("A").getbbox(), tuple(report["pivot"]["image_box"]))
        self.assertEqual(report["pivot"]["image_box"], [0, 1, 40, 24])
        code, line, _ = cli_run("fit", self.art, "--size", "40x40", "--out", self.dir / "c", "--trim", "--pad",
                                "--pivot", "5,5")
        self.assertEqual(code, 1)
        self.assertIn("outside the 40x40 frame", line)
        self.assertIn("needs --pad", cli_run("fit", self.art, "--size", "8", "--out", self.dir / "d",
                                             "--pivot", "bottom")[1])

    def test_fit_lanczos_blends_and_keeps_aspect(self):
        _, _, report = cli_run("fit", self.art, "--size", "40x40", "--out", self.dir / "out", "--trim")
        made = Image.open(report["output"])
        self.assertEqual(made.size, (40, 23))  # 14x8 trimmed, scaled by 40/14
        self.assertGreater(len(made.getcolors(65536)), 5, "lanczos blends edges into new colours")

    def test_fit_refuses_to_write_over_its_input(self):
        before = digest(self.art)
        code, line, _ = cli_run("fit", self.art, "--size", "8x8", "--out", self.dir)
        self.assertEqual(code, 1)
        self.assertIn("refusing to write over the input", line)
        self.assertEqual(digest(self.art), before)

    def test_fit_refuses_to_overwrite_an_output(self):
        cli_run("fit", self.art, "--size", "8x8", "--out", self.dir / "out")
        before = digest(self.dir / "out" / "hero.png")
        code, line, _ = cli_run("fit", self.art, "--size", "16x16", "--out", self.dir / "out")
        self.assertEqual(code, 1)
        self.assertIn("exists", line)
        self.assertEqual(digest(self.dir / "out" / "hero.png"), before)

    def test_fit_empty_image_with_trim_fails(self):
        Image.new("RGBA", (8, 8)).save(self.dir / "empty.png")
        self.assertIn("nothing to trim", cli_run("fit", self.dir / "empty.png", "--size", "4", "--out",
                                                 self.dir / "out", "--trim")[1])

    def test_bad_size_is_a_usage_error(self):
        with self.assertRaises(SystemExit) as stop, contextlib.redirect_stderr(io.StringIO()):
            cli.main(["fit", str(self.art), "--size", "big", "--out", str(self.dir / "out")])
        self.assertEqual(stop.exception.code, 2)


class LicenceTest(unittest.TestCase):
    """`licence` for a commercial game: common/licences.json decides; nothing is generated or copied."""

    def setUp(self):
        self.game = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.game, ignore_errors=True)
        (self.game / ".git").mkdir()
        (self.game / ".ai").mkdir()
        (self.game / ".ai" / "PROJECT.md").write_text("commercial: true\nlicence_routes: openai/api, gemini/app\n")

    def test_an_allowed_route_passes(self):
        self.assertIn("not owner_approved", cli_run("licence", "openai", "--project", self.game)[1])
        with mock.patch.object(licences, "PATH", self.game / "licences.json"):
            table = json.loads(Path(licences.__file__).with_name("licences.json").read_text(encoding="utf-8"))
            table["routes"]["openai/api"]["owner_approved"] = "2026-12-01"
            licences.PATH.write_text(json.dumps(table), encoding="utf-8")
            code, line, report = cli_run("licence", "openai", "--project", self.game)
        self.assertEqual((code, line, report["route"], report["commercial"]), (0, "PASS", "openai/api", "allowed"))

    def test_an_unknown_route_fails_with_a_licence_line(self):
        code, line, _ = cli_run("licence", "gemini", "--project", self.game)
        self.assertEqual(code, 1)
        self.assertTrue(line.startswith("FAIL: licence: route gemini/app is unknown for commercial use"), line)


if __name__ == "__main__":
    unittest.main()
