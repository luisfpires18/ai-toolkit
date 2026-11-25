import tempfile
import unittest

import bpy

from toolkit.blender import bake, carve, geometry as geo, materials as mat, reset_scene, uv, validate

from test_engrave import heights


# Measured on Blender 5.2.3 at 256 px: a square groove baked through straight rays tilts no texel at all.
SQUARE_LIMIT = 0


class EngraveProfile(unittest.TestCase):
    def setUp(self):
        reset_scene()
        self.plate = geo.box("plate", (0.20, 0.12, 0.016), location=(0, 0, 0.008))
        self.plate.data.materials.append(mat.metal("Steel"))

    def test_a_groove_is_cut_in_every_supported_plane(self):
        """Each segment is built from its own corners, so the groove lies in the plane it was asked for."""
        for plane, path, axis in (("XY", [(-0.06, 0.0), (0.06, 0.0)], 2),
                                  ("XZ", [(-0.06, 0.0), (0.06, 0.0)], 1),
                                  ("YZ", [(-0.03, 0.0), (0.03, 0.0)], 0)):
            with self.subTest(plane):
                reset_scene()
                plate = geo.box("plate", (0.20, 0.12, 0.016), location=(0, 0, 0.008))
                plate.data.materials.append(mat.metal("Steel"))
                far = geo.bounds([plate])[1][axis]
                carve.engrave_profile(plate, path, width=0.006, depth=0.003, plane=plane)

                self.assertEqual(validate.mesh_issues(plate), [])
                self.assertEqual(geo.shells(plate), 1)
                bpy.context.view_layer.update()
                reached = [(plate.matrix_world @ v.co)[axis] for v in plate.data.vertices]
                # The cut goes in from the far side of that axis, exactly as deep as asked.
                self.assertAlmostEqual(max(reached), far, delta=1e-6)
                self.assertTrue(any(abs(value - (far - 0.003)) < 1e-5 for value in reached),
                                f"nothing sits at the groove floor on axis {axis}")

    def test_a_groove_is_as_wide_as_asked(self):
        plate = geo.box("wide", (0.20, 0.12, 0.016), location=(0, 0, 0.008))
        plate.data.materials.append(mat.metal("Steel"))
        carve.engrave_profile(plate, [(-0.06, 0.0), (0.06, 0.0)], width=0.006, depth=0.003)
        bpy.context.view_layer.update()
        floor = [(plate.matrix_world @ v.co) for v in plate.data.vertices
                 if abs((plate.matrix_world @ v.co).z - 0.013) < 1e-5]
        self.assertTrue(floor)
        self.assertAlmostEqual(max(p.y for p in floor) - min(p.y for p in floor), 0.006, delta=1e-5)

    def test_a_groove_follows_the_points_it_is_given(self):
        result = carve.engrave_profile(self.plate, [(-0.06, 0.0), (0.0, 0.03), (0.06, 0.0)],
                                       width=0.004, depth=0.002)
        self.assertEqual(validate.mesh_issues(result), [])
        self.assertEqual(validate.self_intersection_issues(result), [])
        self.assertEqual(geo.shells(result), 1)
        # The groove is cut from the top down, so the plate keeps its height and gains geometry.
        self.assertAlmostEqual(max(heights(result)), 0.016, delta=1e-6)
        self.assertGreater(len(result.data.polygons), 6)

    def test_the_groove_is_as_deep_as_asked(self):
        carve.engrave_profile(self.plate, [(-0.06, 0.0), (0.06, 0.0)], width=0.006, depth=0.003)
        floor = [z for z in heights(self.plate) if 0.0 < z < 0.016]
        self.assertTrue(floor)
        self.assertAlmostEqual(max(floor), 0.016 - 0.003, delta=1e-5)

    def test_surface_cuts_from_a_face_below_the_top(self):
        """A groove on a plate's own face, beside a rib standing taller: what the bracket needs."""
        rib = geo.box("rib", (0.012, 0.1, 0.006), location=(0, 0, 0.019))
        rib.data.materials.append(self.plate.data.materials[0])
        solid = carve.union(self.plate, [rib], expect_shells=1)
        path = [(-0.08, -0.04), (-0.03, -0.04)]
        with self.assertRaises(carve.CarveError):  # from the top, the rib's, the cutter meets nothing at all
            carve.engrave_profile(solid, path, width=0.004, depth=0.0012)
        carve.engrave_profile(solid, path, width=0.004, depth=0.0012, surface=0.016)
        above = heights(solid)
        self.assertAlmostEqual(max(above), 0.022, delta=1e-6)  # the rib keeps its top
        self.assertTrue(any(abs(z - (0.016 - 0.0012)) < 1e-6 for z in above))  # the groove is in the plate's face
        self.assertEqual(validate.mesh_issues(solid), [])

    def test_a_floor_slopes_the_walls(self):
        carve.engrave_profile(self.plate, [(-0.06, 0.0), (0.06, 0.0)], width=0.006, depth=0.003, floor=0.002)
        bpy.context.view_layer.update()
        points = [self.plate.matrix_world @ v.co for v in self.plate.data.vertices]
        floor = [p for p in points if abs(p.z - 0.013) < 1e-6]
        opening = [p for p in points if abs(p.z - 0.016) < 1e-6 and abs(p.y) < 0.01]
        self.assertAlmostEqual(max(p.y for p in floor) - min(p.y for p in floor), 0.002, delta=1e-6)
        self.assertAlmostEqual(max(p.y for p in opening) - min(p.y for p in opening), 0.006, delta=1e-6)
        self.assertEqual(validate.mesh_issues(self.plate), [])
        self.assertEqual(validate.self_intersection_issues(self.plate), [])

    def test_a_closed_path_is_one_ring_with_mitred_corners(self):
        """The bracket's groove. A box per segment left duplicate vertices at every corner once the walls sloped."""
        path = [(-0.07, -0.04), (0.07, -0.04), (0.07, 0.04), (-0.07, 0.04), (-0.07, -0.04)]
        carve.engrave_profile(self.plate, path, width=0.005, depth=0.0012, floor=0.001)
        self.assertEqual(validate.mesh_issues(self.plate), [])
        self.assertEqual(validate.interior_face_issues(self.plate), [])
        self.assertEqual(validate.self_intersection_issues(self.plate), [])
        self.assertEqual(geo.shells(self.plate), 1)
        bpy.context.view_layer.update()
        floor = [self.plate.matrix_world @ v.co for v in self.plate.data.vertices]
        floor = [p for p in floor if abs(p.z - 0.0148) < 1e-6]
        # Mitred: the floor's outer corner is on the diagonal, half the floor out from the path's corner.
        self.assertTrue(any((p.x - 0.0705) ** 2 + (p.y - 0.0405) ** 2 < 1e-12 for p in floor), floor)

    def test_a_floor_must_fit_and_a_path_must_not_double_back(self):
        for floor in (0.0, 0.007):
            with self.assertRaises(ValueError):
                carve.engrave_profile(self.plate, [(-0.06, 0.0), (0.06, 0.0)], width=0.006, depth=0.002,
                                      floor=floor)
        with self.assertRaises(ValueError) as caught:
            carve.engrave_profile(self.plate, [(-0.06, 0.0), (0.06, 0.0), (-0.06, 0.001)], width=0.004,
                                  depth=0.002)
        self.assertIn("turns back", str(caught.exception))

    def test_a_path_that_draws_nothing_is_refused(self):
        for path in ([(0.0, 0.0)], [(0.0, 0.0), (0.0, 0.0)]):
            with self.assertRaises(ValueError):
                carve.engrave_profile(self.plate, path, width=0.004, depth=0.002)
        with self.assertRaises(ValueError):
            carve.engrave_profile(self.plate, [(0, 0), (0.05, 0)], width=0.004, depth=0.002, plane="QQ")


class EngravingAndBaking(unittest.TestCase):
    """The point of engraving at this scale: the shipped mesh stays flat and the detail rides in a map.

    The high poly is a copy of the low poly with the groove cut in, and the rays go straight in from just off the
    surface: the setup the bracket settled on, where anything the map records is the groove.
    """

    def bake_groove(self, tmp, floor):
        reset_scene()
        bake.setup(samples=8)
        low = geo.box("low", (0.20, 0.12, 0.016), location=(0, 0, 0.008))
        low.data.materials.append(mat.metal("Steel"))
        uv.unwrap(low, padding=4, size=256)
        high = low.copy()
        high.data = low.data.copy()
        bpy.context.scene.collection.objects.link(high)
        carve.engrave_profile(high, [(-0.06, 0.0), (0.06, 0.0)], width=0.008, depth=0.002, floor=floor)
        flat = bake.bake_map(low, "normal", tmp, name="flat", size=256, samples=8)
        carried = bake.bake_map(low, "normal", tmp, name=f"floor{floor}", high=high, size=256, samples=8,
                                cage=False, cage_extrusion=0.00001, max_ray_distance=0.004)
        return low, flat, carried

    @staticmethod
    def tilted(path):
        image = bpy.data.images.load(str(path), check_existing=False)
        image.colorspace_settings.name = "Non-Color"
        pixels = list(image.pixels)
        bpy.data.images.remove(image)
        written = [i for i in range(0, len(pixels), 4) if pixels[i] + pixels[i + 1] + pixels[i + 2] > 0.01]
        return sum(1 for i in written if abs(pixels[i] - 0.5) > 0.02 or abs(pixels[i + 1] - 0.5) > 0.02)

    def test_an_engraving_on_the_high_poly_reaches_the_low_poly_map(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            low, flat, carried = self.bake_groove(tmp, floor=0.002)
            self.assertEqual(self.tilted(flat), 0)  # nothing to carry
            self.assertGreater(self.tilted(carried), 100)  # the groove is in the map
            self.assertEqual(validate.normal_map_issues(carried, size=256), [])
            self.assertEqual(len(low.data.polygons), 6)  # the shipped mesh never gained a triangle

    def test_a_square_groove_carries_nothing(self):
        """Its floor faces the way the surface does and its walls are edge-on to the rays: why `floor` exists."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            _, _, carried = self.bake_groove(tmp, floor=None)
            self.assertLessEqual(self.tilted(carried), SQUARE_LIMIT)
