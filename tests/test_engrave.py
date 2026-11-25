import unittest

import bpy

from toolkit.blender import carve, geometry as geo, materials as mat, reset_scene, validate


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
