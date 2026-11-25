import unittest

import bmesh
import bpy

from toolkit.blender import carve, geometry as geo, materials as mat, reset_scene, validate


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
