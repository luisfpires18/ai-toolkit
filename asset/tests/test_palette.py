"""Palette distance, the baked-light flag and the masked correction on synthetic albedos."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from asset import palette

PATCHES = ((0.40, 0.53, 0.11), (0.42, 0.31, 0.19), (0.75, 0.64, 0.20), (0.55, 0.55, 0.52))  # moss, bark, gold, stone


def patches(size=64):
    """Four flat colour quadrants with a little deterministic noise, opaque."""
    rng = np.random.default_rng(7)
    pixels = np.ones((size, size, 4), dtype=np.float32)
    half = size // 2
    for i, colour in enumerate(PATCHES):
        rows, cols = slice(half * (i // 2), half * (i // 2 + 1)), slice(half * (i % 2), half * (i % 2 + 1))
        pixels[rows, cols, :3] = colour
    pixels[..., :3] += rng.uniform(-0.02, 0.02, (size, size, 3))
    return np.round(np.clip(pixels, 0, 1) * 255) / 255  # 8-bit values, as a PNG holds them


class PaletteTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp())
        cls.reference = palette.write(patches(), cls.dir / "reference.png")
        dark = patches()
        dark[..., :3] *= 0.6
        cls.albedo = palette.write(dark, cls.dir / "albedo.png")

    def test_darkened_albedo_corrected_to_reference_distance(self):
        base = palette.palette_distance(self.reference, self.reference)
        before = palette.palette_distance(self.albedo, self.reference)
        report = palette.correct(self.albedo, self.reference, out=self.dir / "fixed.png")
        print(f"\n  palette distance: reference {base}, darkened {before}, corrected {report['after']}, "
              f"gain {report['gain']}")
        self.assertGreater(before, 30)
        self.assertEqual(report["before"], before)
        self.assertLessEqual(abs(report["after"] - base), 3)
        self.assertAlmostEqual(report["gain"], 1 / 0.6, delta=0.05)

    def test_mask_limits_correction(self):
        mask = np.zeros((64, 64), dtype=bool)
        mask[:, :32] = True
        out = self.dir / "masked.png"
        palette.correct(self.albedo, self.reference, mask=mask, out=out)
        original, fixed = palette.read(self.albedo), palette.read(out)
        self.assertTrue(np.array_equal(original[:, 32:], fixed[:, 32:]))  # 8-bit values: equal floats, equal bytes
        self.assertTrue(np.array_equal(original[..., 3], fixed[..., 3]))
        self.assertGreater(fixed[:, :32, :3].mean(), original[:, :32, :3].mean() * 1.5)

    def test_hue_shift_turns_orange_back(self):
        warm = patches()
        warm[..., 0] = np.clip(warm[..., 0] * 1.3, 0, 1)
        warm[..., 2] *= 0.7
        report = palette.correct(palette.write(warm, self.dir / "warm.png"), self.reference, out=self.dir / "cool.png")
        self.assertNotEqual(report["hue_shift_degrees"], 0)
        self.assertLess(report["after"], report["before"])

    def test_originals_never_overwritten(self):
        digest = hashlib.sha256(self.albedo.read_bytes()).hexdigest()
        for out in (self.albedo, self.reference):
            with self.assertRaises(ValueError):
                palette.correct(self.albedo, self.reference, out=out)
        report = palette.correct(self.albedo, self.reference)
        self.assertEqual(Path(report["out"]).name, "albedo_palette.png")
        self.assertEqual(hashlib.sha256(self.albedo.read_bytes()).hexdigest(), digest)

    def test_transparent_and_black_texels_ignored(self):
        junk = np.zeros((64, 64, 4), dtype=np.float32)
        junk[:32] = (0.0, 0.0, 1.0, 0.0)  # transparent blue
        junk[32:] = (0.03, 0.02, 0.01, 1.0)  # opaque near-black gutter
        pixels = np.concatenate([patches(), junk], axis=1)
        self.assertEqual(palette.palette(pixels), palette.palette(patches()))
        self.assertEqual(palette.palette_distance(pixels, patches()), 0)
        with self.assertRaises(ValueError):
            palette.palette_distance(np.zeros((8, 8, 4), dtype=np.float32), patches())

    def test_baked_shading_flags_smooth_gradient_only(self):
        self.assertEqual(palette.baked_shading_issues(patches()), [])
        lit = patches()
        lit[..., :3] *= np.linspace(0.2, 1.0, 64, dtype=np.float32)[None, :, None]
        issues = palette.baked_shading_issues(lit)
        self.assertEqual(len(issues), 1, issues)
        self.assertIn("baked shading", issues[0])

    def test_cli_measures_and_corrects(self):
        from asset import cli
        ref = self.dir / "reference.json"
        ref.write_text(json.dumps({"path": str(self.reference)}), encoding="utf-8")
        report = self.dir / "palette.json"
        args = ["palette", str(self.albedo), "--reference", str(ref), "--report", str(report)]
        self.assertEqual(cli.main(args + ["--max-distance", "10"]), 1)
        self.assertGreater(json.loads(report.read_text(encoding="utf-8"))["distance"], 10)
        self.assertEqual(cli.main(args + ["--out", str(self.dir / "cli.png"), "--max-distance", "3"]), 0)
        data = json.loads(report.read_text(encoding="utf-8"))
        self.assertLessEqual(data["after"], 3)
        self.assertTrue((self.dir / "cli.png").is_file())
        self.assertEqual(cli.main(args + ["--mask", str(self.reference)]), 1)  # --mask needs --out


if __name__ == "__main__":
    unittest.main()
