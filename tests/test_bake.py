import statistics
import tempfile
import unittest
from pathlib import Path

import bpy

from toolkit.blender import bake, geometry as geo, materials as mat, reset_scene, uv, validate

FIXTURES = Path(__file__).resolve().parent / "fixtures"
DOME = FIXTURES / "dome_normal_opengl.png"
SIZE = 64


def read(path, color_space="Non-Color"):
    image = bpy.data.images.load(str(path), check_existing=False)
    image.colorspace_settings.name = color_space
    pixels = list(image.pixels)
    bpy.data.images.remove(image)
    return pixels


def channel(pixels, index=0):
    return pixels[index::4]


def to_linear(value):
    """An sRGB map stores display-encoded values, which is what an engine expects to be handed."""
    return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4


class Bake(unittest.TestCase):
    def setUp(self):
        reset_scene()
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.out = Path(self.tmp.name)
        bake.setup(samples=4)

    def plate(self, material, name="plate"):
        obj = geo.box(name, (0.2, 0.2, 0.02), location=(0, 0, 0.01))
        obj.data.materials.append(material)
        uv.unwrap(obj, padding=2, size=SIZE)
        return obj

    def test_flat_material_bakes_to_its_own_values(self):
        material = mat.pbr("Flat", (0.25, 0.5, 0.75), metallic=0.0, roughness=0.4)
        plate = self.plate(material)
        maps = bake.bake_maps(plate, ("base_color", "roughness", "metallic"), out_dir=self.out, size=SIZE, samples=4)

        base = read(maps["base_color"], "sRGB")
        for index, wanted in enumerate((0.25, 0.5, 0.75)):
            self.assertAlmostEqual(to_linear(max(channel(base, index))), wanted, delta=0.01)
        self.assertAlmostEqual(max(channel(read(maps["roughness"]))), 0.4, delta=0.01)
        self.assertLess(max(channel(read(maps["metallic"]))), 0.01)

    def test_metal_base_colour_is_not_black(self):
        """The DIFFUSE pass empties a metal's albedo, so base colour goes through the emission route."""
        plate = self.plate(mat.metal("Steel", mat.METALS["iron"], roughness=0.3))
        base = read(bake.bake_map(plate, "base_color", self.out, size=SIZE, samples=4), "sRGB")
        self.assertGreater(max(channel(base)), 0.5)
        self.assertGreater(statistics.mean([v for v in channel(base) if v > 0]), 0.3)

    def test_metallic_bake_leaves_the_source_material_intact(self):
        steel = mat.metal("Steel")
        leather = mat.leather("Leather")
        plate = self.plate(steel)
        strap = self.plate(leather, "strap")
        strap.location.z = 0.03
        plate.data.materials.append(leather)
        plate.data.polygons[0].material_index = 1

        metallic = read(bake.bake_map(plate, "metallic", self.out, size=SIZE, samples=4))
        self.assertGreater(max(channel(metallic)), 0.99)  # the steel
        self.assertLess(min(channel(metallic)), 0.01)  # the leather, and the empty border
        for material in (steel, leather):
            bsdf = mat.principled(material)
            self.assertEqual(bsdf.outputs["BSDF"].links[0].to_node.type, "OUTPUT_MATERIAL", material.name)
            self.assertEqual(sum(n.type == "EMISSION" for n in material.node_tree.nodes), 0, material.name)

    def test_procedural_detail_reaches_the_map(self):
        """What v0.2 is for: an FBX carries one flat roughness, a baked map carries the noise."""
        plate = self.plate(mat.metal("Steel", roughness=0.4, variation=0.25, scale=20.0))
        values = [v for v in channel(read(bake.bake_map(plate, "roughness", self.out, size=SIZE, samples=4)))
                  if v > 0]
        self.assertGreater(statistics.pstdev(values), 0.01)

    def test_bake_isolates_its_target(self):
        """Geometry sitting where the target sits would occlude it and turn AO black."""
        plate = self.plate(mat.metal("Steel"))
        twin = geo.box("twin", (0.2, 0.2, 0.02), location=(0, 0, 0.01))  # exactly where the plate is
        twin.data.materials.append(mat.metal("Other"))
        ao = read(bake.bake_map(plate, "ao", self.out, size=SIZE, samples=4))
        self.assertGreater(max(channel(ao)), 0.9)
        self.assertFalse(twin.hide_render)  # the scene is put back afterwards

    def test_high_poly_detail_lands_in_the_normal_map(self):
        low = self.plate(mat.metal("Steel"), "low")
        plate = geo.box("plate", (0.2, 0.2, 0.02), location=(0, 0, 0.01))
        dome = geo.lathe("dome", [(0.0, 0.0), (0.06, 0.0), (0.04, 0.028), (0.0, 0.035)], 16)
        dome.location = (0, 0, 0.02)
        for part in (plate, dome):
            part.data.materials.append(mat.metal("Steel"))
        high = geo.export_copy([plate, dome], "high")

        flat = read(bake.bake_map(low, "normal", self.out, name="flat", size=SIZE, samples=4))
        detailed = read(bake.bake_map(low, "normal", self.out, name="detail", size=SIZE, samples=4, high=high,
                                      cage_extrusion=0.05, max_ray_distance=0.12))

        def not_flat(pixels):
            return sum(1 for i in range(0, len(pixels), 4)
                       if abs(pixels[i] - 0.5) > 0.02 or abs(pixels[i + 1] - 0.5) > 0.02)

        self.assertEqual(not_flat(flat), 0)  # a flat plate has a flat normal map
        self.assertGreater(not_flat(detailed), len(detailed) // 4 * 0.02)

    def test_every_map_takes_its_values_from_the_high_poly(self):
        """A high poly carries its own materials and shape, so each map must come from it, not only the normal."""
        low = self.plate(mat.pbr("Low", (0.1, 0.1, 0.1), metallic=0.0, roughness=0.2), "low")
        high = geo.box("high", (0.2, 0.2, 0.02), location=(0, 0, 0.01))
        high.data.materials.append(mat.pbr("High", (0.8, 0.8, 0.8), metallic=1.0, roughness=0.9))

        maps = bake.bake_maps(low, ("roughness", "metallic", "base_color"), high=high, out_dir=self.out,
                              size=SIZE, samples=4, cage_extrusion=0.02, max_ray_distance=0.06)
        self.assertAlmostEqual(max(channel(read(maps["roughness"]))), 0.9, delta=0.02)  # the high poly's 0.9
        self.assertGreater(max(channel(read(maps["metallic"]))), 0.99)  # the low poly is not metal at all
        self.assertAlmostEqual(to_linear(max(channel(read(maps["base_color"], "sRGB")))), 0.8, delta=0.02)

        alone = bake.bake_map(low, "roughness", self.out, name="alone", size=SIZE, samples=4)
        self.assertAlmostEqual(max(channel(read(alone))), 0.2, delta=0.02)  # without a high poly, its own value

    def test_ambient_occlusion_comes_from_the_high_poly_shape(self):
        low = self.plate(mat.metal("Steel"), "low")
        plate = geo.box("plate", (0.2, 0.2, 0.02), location=(0, 0, 0.01))
        wall = geo.box("wall", (0.2, 0.02, 0.08), location=(0, 0.06, 0.05))  # casts occlusion onto the plate
        for part in (plate, wall):
            part.data.materials.append(mat.metal("Steel"))
        high = geo.export_copy([plate, wall], "high")

        occluded = read(bake.bake_map(low, "ao", self.out, name="with_wall", size=SIZE, samples=16, high=high,
                                      cage_extrusion=0.1, max_ray_distance=0.2))
        self.assertLess(min(v for v in channel(occluded) if v > 0), 0.9)  # the wall is in the map
        flat = read(bake.bake_map(low, "ao", self.out, name="bare", size=SIZE, samples=16))
        self.assertGreater(statistics.mean([v for v in channel(flat) if v > 0]),
                           statistics.mean([v for v in channel(occluded) if v > 0]))

    def test_bake_is_reproducible(self):
        plate = self.plate(mat.metal("Steel", roughness=0.4, variation=0.2))
        first = read(bake.bake_map(plate, "roughness", self.out, name="a", size=SIZE, samples=4))
        second = read(bake.bake_map(plate, "roughness", self.out, name="b", size=SIZE, samples=4))
        self.assertLess(max(abs(x - y) for x, y in zip(first, second)), 1 / 255)

    def test_a_bake_that_cannot_work_is_reported(self):
        """The operator only reports an Info line and leaves a black image, so the toolkit refuses instead."""
        no_uvs = geo.box("no_uvs", (0.2, 0.2, 0.02))
        no_uvs.data.materials.append(mat.metal("Steel"))
        with self.assertRaises(ValueError) as caught:
            bake.bake_map(no_uvs, "base_color", self.out, size=SIZE)
        self.assertIn("UV map", str(caught.exception))

        no_material = geo.box("bare", (0.2, 0.2, 0.02))
        uv.unwrap(no_material, size=SIZE)
        with self.assertRaises(ValueError):
            bake.bake_map(no_material, "base_color", self.out, size=SIZE)

        with self.assertRaises(ValueError):
            bake.bake_map(self.plate(mat.metal("Steel")), "specular", self.out, size=SIZE)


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


class Fixture(unittest.TestCase):
    def test_the_committed_fixture_matches_a_fresh_bake(self):
        """So the reference cannot drift away from what the toolkit bakes without the tests saying so."""
        import importlib.util

        spec = importlib.util.spec_from_file_location("make_fixture", FIXTURES / "make_normal_fixture.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            low, high = module.build()
            fresh = bake.bake_map(low, "normal", tmp, name="dome", high=high, size=module.SIZE, samples=8,
                                  cage_extrusion=0.05, max_ray_distance=0.12)
            self.assertLess(max(abs(a - b) for a, b in zip(read(fresh), read(DOME))), 1 / 255)
