import tempfile
import unittest
from pathlib import Path

import bmesh
import bpy

from toolkit.blender import bake, carve, geometry as geo, materials as mat, reset_scene, uv, validate


# Measured on Blender 5.2.3 at 256 px: a square groove baked through straight rays tilts no texel at all.
SQUARE_LIMIT = 0


def top(face):
    return face.normal.z > 0.9


def heights(obj):
    """World-space heights: the plate sits at z 0..0.016, while its mesh coordinates are centred on zero."""
    bpy.context.view_layer.update()
    return [(obj.matrix_world @ v.co).z for v in obj.data.vertices]


def top_faces(obj):
    """(height, min |x| ... ) per upward face: its height and its half-extents, as (z, x_lo, x_hi, y_lo, y_hi)
    reduced to (z, min|x|, max|x|, min|y|, max|y|) so a symmetric layout reads the same on either side."""
    bpy.context.view_layer.update()
    matrix = obj.matrix_world
    rows = []
    for face in obj.data.polygons:
        if face.normal.z > 0.9:
            corners = [matrix @ obj.data.vertices[i].co for i in face.vertices]
            xs, ys = [abs(c.x) for c in corners], [abs(c.y) for c in corners]
            rows.append((round((matrix @ face.center).z, 6), min(xs), max(xs), min(ys), max(ys)))
    return rows


def box_inside(extent, half_x, half_y):
    """Whether a face's (min|x|, max|x|, min|y|, max|y|) lies within the centred box of these half-sizes."""
    return extent[1] <= half_x + 1e-6 and extent[3] <= half_y + 1e-6


def open_the_plane(obj, axis="X"):
    """Delete the faces lying on the mirror plane, which is what makes a half-shape."""
    index = "XYZ".index(axis)
    bpy.context.view_layer.update()
    matrix = obj.matrix_world
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.faces.ensure_lookup_table()
    on_plane = [f for f in bm.faces if all(abs((matrix @ v.co)[index]) < 1e-6 for v in f.verts)]
    bmesh.ops.delete(bm, geom=on_plane, context="FACES_ONLY")
    bm.to_mesh(obj.data)
    bm.free()
    return obj


class Engrave(unittest.TestCase):
    def setUp(self):
        reset_scene()
        self.plate = geo.box("plate", (0.20, 0.12, 0.016), location=(0, 0, 0.008))
        self.plate.data.materials.append(mat.metal("Steel"))

    def test_engrave_sinks_by_the_depth_asked_for(self):
        carve.engrave(self.plate, faces=top, depth=0.0012, border=0.02)
        above = heights(self.plate)
        self.assertAlmostEqual(max(above), 0.016, delta=1e-6)  # the rim outside the border keeps its height
        self.assertTrue(any(abs(z - (0.016 - 0.0012)) < 1e-6 for z in above))  # the panel dropped by the depth
        self.assertAlmostEqual(min(above), 0.0, delta=1e-6)  # the underside is untouched
        self.assertEqual(validate.mesh_issues(self.plate), [])
        self.assertEqual(validate.interior_face_issues(self.plate), [])

    def test_emboss_raises_instead(self):
        carve.emboss(self.plate, faces=top, height=0.0012, border=0.02)
        self.assertAlmostEqual(max(heights(self.plate)), 0.016 + 0.0012, delta=1e-6)  # the panel stands proud
        self.assertEqual(validate.mesh_issues(self.plate), [])

    def test_a_band_sinks_only_the_groove(self):
        """The plan's band form: a groove of a stated width following the face, with the middle left alone."""
        carve.engrave(self.plate, faces=top, width=0.004, depth=0.0012, border=0.02)
        above = heights(self.plate)
        self.assertAlmostEqual(max(above), 0.016, delta=1e-6)  # the rim is untouched
        self.assertTrue(any(abs(z - (0.016 - 0.0012)) < 1e-6 for z in above))  # the band is down
        self.assertEqual(sum(1 for z in above if abs(z - 0.016) < 1e-6) > 4, True)  # and so is the middle: level
        self.assertEqual(validate.mesh_issues(self.plate), [])
        self.assertEqual(validate.interior_face_issues(self.plate), [])

    def test_a_panel_sinks_the_inside_and_leaves_the_rim(self):
        """Where each part ends up, not only that some height exists: the first version sank the rim instead."""
        carve.engrave(self.plate, faces=top, depth=0.002, border=0.03)
        levels = top_faces(self.plate)
        self.assertEqual({z for z, *_ in levels if box_inside(_, 0.07, 0.03)}, {0.014})  # the panel went down
        self.assertEqual({z for z, *_ in levels if not box_inside(_, 0.07, 0.03)}, {0.016})  # the rim did not

    def test_a_band_lies_between_the_border_and_the_border_plus_its_width(self):
        """A 4 mm band 20 mm in: the first version cut a 12 mm one, 4 mm in from the edge."""
        carve.engrave(self.plate, faces=top, width=0.004, depth=0.0012, border=0.02)
        sunk = [extent for z, *extent in top_faces(self.plate) if abs(z - 0.0148) < 1e-6]
        self.assertTrue(sunk)
        self.assertAlmostEqual(max(x for _, x, _, y in sunk), 0.08, delta=1e-6)  # 20 mm in from the 0.1 edge
        self.assertAlmostEqual(max(y for _, _, _, y in sunk), 0.04, delta=1e-6)
        inner = [extent for z, *extent in top_faces(self.plate)
                 if abs(z - 0.016) < 1e-6 and box_inside(extent, 0.0761, 0.0361)]
        self.assertAlmostEqual(max(x for _, x, _, _ in inner), 0.076, delta=1e-6)  # the band is 4 mm wide

    def test_a_border_that_does_not_fit_is_refused(self):
        """A border insets from every edge of the faces, the rim of a hole included, and folds where it cannot fit.

        The bracket's first two grooves did this unchecked, once on 12 mm rib tops with a 16 mm border and once
        on a plate face with bores in it, and the folded high poly baked as noise.
        """
        bore = geo.lathe("bore", [(0.0, -0.01), (0.011, -0.01), (0.011, 0.03), (0.0, 0.03)], 24)
        bore.location = (0.07, 0.0, 0.0)
        holed = carve.difference(self.plate, [bore], expect_shells=1)
        before = validate.fingerprint(holed)
        with self.assertRaises(ValueError) as caught:
            carve.engrave(holed, faces=top, width=0.004, depth=0.0012, border=0.02)
        self.assertIn("a border of 0.02 m", str(caught.exception))
        self.assertIn("folds them back", str(caught.exception))
        self.assertEqual(validate.fingerprint(holed), before)  # and the plate is untouched

        rib = geo.box("rib", (0.012, 0.1, 0.006))
        with self.assertRaises(ValueError) as caught:
            carve.engrave(rib, faces=top, width=0.005, depth=0.0012, border=0.016)
        self.assertIn("folds them back", str(caught.exception))

    def test_a_band_wider_than_the_face_is_refused(self):
        """Too wide to fit, so the inset folds the face back on itself and sinking it would raise it."""
        with self.assertRaises(ValueError) as caught:
            carve.engrave(self.plate, faces=top, width=0.2, depth=0.001, border=0.02)
        self.assertIn("folds them back", str(caught.exception))
        self.assertAlmostEqual(max(heights(self.plate)), 0.016, delta=1e-6)  # and the plate is untouched

    def test_a_band_of_no_width_is_refused(self):
        with self.assertRaises(ValueError):
            carve.engrave(self.plate, faces=top, width=0.0, depth=0.001)

    def test_a_panel_sinks_everything_inside_the_border(self):
        carve.engrave(self.plate, faces=top, depth=0.002, border=0.03)
        above = heights(self.plate)
        self.assertAlmostEqual(max(above), 0.016, delta=1e-6)
        self.assertTrue(any(abs(z - 0.014) < 1e-6 for z in above))
        self.assertEqual(validate.mesh_issues(self.plate), [])

    def test_a_panel_with_no_border_sinks_the_whole_face(self):
        carve.engrave(self.plate, faces=top, depth=0.002)
        self.assertAlmostEqual(max(heights(self.plate)), 0.014, delta=1e-6)

    def test_engraving_keeps_quads_and_one_shell(self):
        before = {len(p.vertices) for p in self.plate.data.polygons}
        carve.engrave(self.plate, faces=top, depth=0.001, border=0.02)
        self.assertEqual(before, {4})
        self.assertEqual({len(p.vertices) for p in self.plate.data.polygons}, {4})
        self.assertEqual(validate.ngon_issues(self.plate), [])
        self.assertEqual(geo.shells(self.plate), 1)

    def test_faces_can_be_chosen_by_index_or_predicate_or_all(self):
        indices = [p.index for p in self.plate.data.polygons if p.normal.z > 0.9]
        carve.engrave(self.plate, faces=indices, depth=0.001, border=0.02)
        self.assertTrue(any(abs(z - 0.015) < 1e-6 for z in heights(self.plate)))

        reset_scene()
        cube = geo.box("cube", (0.1, 0.1, 0.1))
        carve.engrave(cube, depth=0.002)  # every face, so the whole surface moves inward
        self.assertEqual(validate.mesh_issues(cube), [])
        # A corner belongs to three faces, so it moves along their averaged normal, the cube's diagonal.
        self.assertAlmostEqual(max(v.co.z for v in cube.data.vertices), 0.05 - 0.002 / 3 ** 0.5, delta=1e-6)

    def test_a_border_needs_an_edge_to_inset_from(self):
        """A closed surface has no boundary, so a border on every face of a solid is refused rather than fudged."""
        cube = geo.box("cube", (0.1, 0.1, 0.1))
        with self.assertRaises(ValueError) as caught:
            carve.engrave(cube, depth=0.002, border=0.02)
        self.assertIn("no edge to inset from", str(caught.exception))

    def test_a_recess_that_cannot_fit_is_refused(self):
        with self.assertRaises(ValueError):
            carve.engrave(self.plate, faces=top, depth=0.0)  # a recess of no depth
        with self.assertRaises(ValueError):
            carve.engrave(self.plate, faces=top, depth=0.001, border=-0.01)
        with self.assertRaises(ValueError):
            carve.engrave(self.plate, faces=lambda face: False, depth=0.001)

    def test_depth_follows_the_face_normal(self):
        """Each face is pushed along its own normal, so a recess works on more than a flat top."""
        reset_scene()
        cube = geo.box("cube", (0.1, 0.1, 0.1))
        carve.engrave(cube, faces=lambda face: face.normal.x > 0.9, depth=0.01, border=0.02)
        self.assertAlmostEqual(max(v.co.x for v in cube.data.vertices), 0.05, delta=1e-6)
        self.assertAlmostEqual(min(v.co.x for v in cube.data.vertices), -0.05, delta=1e-6)
        self.assertTrue(any(abs(v.co.x - 0.04) < 1e-6 for v in cube.data.vertices))  # that face's middle sank
        self.assertAlmostEqual(min(v.co.x for v in cube.data.vertices), -0.05, delta=1e-6)  # the far side held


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


class Modular(unittest.TestCase):
    def setUp(self):
        reset_scene()

    def test_repeat_makes_separate_shells(self):
        rib = geo.box("rib", (0.01, 0.06, 0.004), location=(0, 0, 0.002))
        geo.repeat(rib, 5, (0.03, 0, 0))
        self.assertEqual(geo.shells(rib), 5)
        self.assertEqual(validate.mesh_issues(rib), [])  # five closed pieces, nothing welded badly
        self.assertAlmostEqual(rib.dimensions.x, 0.13, delta=1e-6)  # four gaps of 0.03 plus the rib
        self.assertEqual(validate.shell_issues(rib, 5), [])

    def test_repeat_spaces_copies_in_metres_whatever_the_scale(self):
        """The array offset is in the object's own space, so a scaled object would otherwise space differently."""
        rib = geo.box("rib", (0.01, 0.06, 0.004), location=(0, 0, 0.002))
        rib.scale = (2.0, 2.0, 2.0)
        geo.repeat(rib, 3, (0.05, 0, 0))
        bpy.context.view_layer.update()
        xs = sorted((rib.matrix_world @ v.co).x for v in rib.data.vertices)
        self.assertAlmostEqual(xs[-1] - xs[0], 0.02 + 0.10, delta=1e-6)  # a 20 mm rib and two 50 mm steps

    def test_repeat_refuses_a_count_below_one(self):
        with self.assertRaises(ValueError):
            geo.repeat(geo.box("rib", (0.01, 0.01, 0.01)), 0, (0.02, 0, 0))

    def test_mirror_seam_makes_one_closed_solid(self):
        half = open_the_plane(geo.box("half", (0.1, 0.06, 0.02), location=(0.05, 0, 0)), "X")
        geo.mirror_seam(half, "X")
        self.assertEqual(geo.shells(half), 1)
        self.assertEqual(validate.mesh_issues(half), [])  # closed, and no duplicate vertices along the seam
        self.assertEqual(validate.interior_face_issues(half), [])
        self.assertAlmostEqual(half.dimensions.x, 0.2, delta=1e-6)

    def test_mirror_seam_refuses_a_shape_with_no_seam(self):
        closed = geo.box("closed", (0.04, 0.04, 0.04), location=(0.06, 0, 0))
        with self.assertRaises(ValueError) as caught:
            geo.mirror_seam(closed, "X")
        self.assertIn("mirror_copy", str(caught.exception))

        touching = geo.box("touching", (0.1, 0.06, 0.02), location=(0.05, 0, 0))  # reaches the plane, but closed
        with self.assertRaises(ValueError) as caught:
            geo.mirror_seam(touching, "X")
        self.assertIn("would weld nothing", str(caught.exception))

    def test_mirror_copy_leaves_two_shells(self):
        solid = geo.box("solid", (0.04, 0.04, 0.04), location=(0.06, 0, 0))
        result = geo.mirror_copy(solid, "X")
        self.assertEqual(result, {"shells": 2, "overlapping": False})
        self.assertEqual(validate.mesh_issues(solid), [])
        self.assertEqual(validate.interior_face_issues(solid), [])

    def test_mirror_copy_reports_twins_that_overlap(self):
        across = geo.box("across", (0.2, 0.04, 0.04))  # straddles the plane, so its twin overlaps it
        self.assertTrue(geo.mirror_copy(across, "X")["overlapping"])

    def test_touching_copies_are_joined_by_union_not_welding(self):
        """The measured reason nothing here welds solids: it seals the faces they share inside the mesh."""
        first = geo.box("first", (0.06, 0.06, 0.06))
        second = geo.box("second", (0.06, 0.06, 0.06), location=(0.06, 0, 0))
        for part in (first, second):
            part.data.materials.append(mat.metal("Steel"))
        joined = carve.union(first, [second], expect_shells=1)
        self.assertEqual(validate.interior_face_issues(joined), [])
        self.assertEqual(geo.shells(joined), 1)
        self.assertEqual(validate.mesh_issues(joined), [])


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
