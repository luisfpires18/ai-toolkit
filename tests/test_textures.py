import tempfile
import unittest
from pathlib import Path

import bpy

from toolkit.blender import bake, geometry as geo, materials as mat, reset_scene, uv, validate

from test_bake import DOME, SIZE, channel, read


class Packing(unittest.TestCase):
    def setUp(self):
        reset_scene()
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.out = Path(self.tmp.name)
        bake.setup(samples=4)
        self.plate = geo.box("plate", (0.2, 0.2, 0.02), location=(0, 0, 0.01))
        self.plate.data.materials.append(mat.pbr("Half", (0.5, 0.5, 0.5), metallic=1.0, roughness=0.25))
        uv.unwrap(self.plate, padding=2, size=SIZE)
        self.maps = bake.bake_maps(self.plate, ("metallic", "roughness", "ao"), out_dir=self.out, size=SIZE,
                                   samples=4)

    def test_packing_puts_smoothness_in_alpha(self):
        packed = bake.pack_metallic_smoothness(self.maps["metallic"], self.maps["roughness"],
                                               self.out / "metallicgloss.png")
        pixels = read(packed)
        self.assertAlmostEqual(max(channel(pixels, 0)), 1.0, delta=0.01)  # metallic in red
        self.assertAlmostEqual(max(channel(pixels, 3)), 1.0, delta=0.01)  # smoothness in alpha, 1 - roughness
        self.assertAlmostEqual(min(channel(pixels, 3)), 0.75, delta=0.02)

    def test_orm_order(self):
        packed = bake.pack_orm(self.maps["ao"], self.maps["roughness"], self.maps["metallic"],
                               self.out / "orm.png")
        pixels = read(packed)
        self.assertAlmostEqual(max(channel(pixels, 1)), 0.25, delta=0.02)  # roughness in green
        self.assertAlmostEqual(max(channel(pixels, 2)), 1.0, delta=0.01)  # metallic in blue

    def test_packing_refuses_mismatched_sizes(self):
        other = bake.bake_map(self.plate, "roughness", self.out, name="big", size=SIZE * 2, samples=4)
        with self.assertRaises(ValueError):
            bake.pack_metallic_smoothness(self.maps["metallic"], other, self.out / "bad.png")


class TextureValidation(unittest.TestCase):
    def setUp(self):
        reset_scene()
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.out = Path(self.tmp.name)

    def write(self, name, width, height, pixels):
        image = bpy.data.images.new(name, width, height, alpha=True, float_buffer=False)
        image.colorspace_settings.name = "Non-Color"
        image.file_format = "PNG"
        image.pixels = pixels
        path = self.out / f"{name}.png"
        image.filepath_raw = str(path)
        image.save()
        bpy.data.images.remove(image)
        return path

    def test_texture_issues(self):
        mixed = [(i % 7) / 7 for i in range(64 * 64 * 4)]
        self.assertEqual(validate.texture_issues(self.write("good", 64, 64, mixed), size=64), [])
        self.assertIn("expected 128", " ".join(validate.texture_issues(self.write("small", 64, 64, mixed),
                                                                       size=128)))
        self.assertIn("not a power of two",
                      " ".join(validate.texture_issues(self.write("odd", 48, 48, [0.5] * (48 * 48 * 4)))))
        self.assertIn("not square",
                      " ".join(validate.texture_issues(self.write("wide", 64, 32, [0.5] * (64 * 32 * 4)))))
        flat = self.write("flat", 64, 64, [0.5] * (64 * 64 * 4))
        self.assertIn("one flat colour", " ".join(validate.texture_issues(flat)))
        self.assertEqual(validate.texture_issues(flat, allow_flat=True), [])
        self.assertIn("does not exist", " ".join(validate.texture_issues(self.out / "nothing.png")))

    def test_normal_map_passes_against_its_own_convention(self):
        self.assertEqual(validate.normal_map_issues(DOME, reference=DOME), [])
        self.assertEqual(validate.normal_map_issues(DOME), [])  # without a reference, no claim about orientation

    def test_inverted_green_is_caught_against_the_fixture(self):
        """The owner's condition: orientation is judged against a known fixture, not guessed from the map."""
        pixels = read(DOME)
        flipped = list(pixels)
        for i in range(0, len(flipped), 4):
            flipped[i + 1] = 1.0 - flipped[i + 1]
        directx = self.write("directx", 128, 128, flipped)

        self.assertEqual(validate.normal_map_issues(directx), [])  # still a valid normal map, just the other way
        issues = " ".join(validate.normal_map_issues(directx, reference=DOME))
        self.assertIn("green channel inverted", issues)

    def test_a_missing_reference_is_reported_not_ignored(self):
        self.assertIn("missing", " ".join(validate.normal_map_issues(DOME, reference=self.out / "gone.png")))

    def test_the_unit_length_threshold_holds_at_its_boundary(self):
        """A tight band on each vector, with room in the count for the pixels a steep wall interpolates.

        Away from an edge the rule is the strict one it always was, a fiftieth. Measured on this toolkit's own
        bakes: a flat bake has no smooth pixel outside the band and an engraved one 1.14 per cent, under that
        rule, while in random noise every pixel disagrees with its neighbours and the separate edge rule
        catches it. These two cases pin the length rule either side of where it is set.
        """
        size, flat = 64, (0.5, 0.5, 1.0)
        for share, rejected in ((0.01, False), (0.1, True)):
            pixels = []
            for index in range(size * size):
                if index < size * size * share:
                    pixels += [0.5, 0.5, 0.75, 1.0]  # half length: what a wall's midpoint looks like
                else:
                    pixels += [*flat, 1.0]
            issues = validate.normal_map_issues(self.write(f"share{share}", size, size, pixels))
            self.assertEqual(bool(issues), rejected, f"{share:.0%} off unit length: {issues}")

    def test_edge_pixels_are_bounded_too(self):
        """An edge pixel blends two directions, so it may be short but never long: no blend exceeds unit."""
        size, middle = 32, 16
        tilted = {-1: (0.2, 0.5, 0.9), 1: (0.8, 0.5, 0.9)}  # unit normals leaning 37 degrees left and right
        legitimate, malformed = [], []
        for y in range(size):
            for x in range(size):
                side = tilted[-1 if x < middle else 1]
                legitimate += [*side, 1.0]
                # The same map, but the seam column holds a vector of length 1.73, which no blend can be.
                malformed += [1.0, 1.0, 1.0, 1.0] if x == middle else [*side, 1.0]

        self.assertEqual(validate.normal_map_issues(self.write("blend", size, size, legitimate)), [])
        issues = " ".join(validate.normal_map_issues(self.write("toolong", size, size, malformed)))
        self.assertIn("longer than unit length", issues)

    def test_a_colour_image_is_not_a_normal_map(self):
        noise = [(i * 37 % 101) / 101 for i in range(64 * 64 * 4)]
        issues = " ".join(validate.normal_map_issues(self.write("noise", 64, 64, noise)))
        self.assertIn("normal map", issues)  # caught as not tangent-space, as not unit length, or as both
        self.assertTrue(issues)
