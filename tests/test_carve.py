import unittest

import bmesh
import bpy

from toolkit.blender import carve, geometry as geo, materials as mat, reset_scene, validate


def volume(obj):
    bm = bmesh.new()
    bm.from_object(obj, bpy.context.evaluated_depsgraph_get())
    try:
        return bm.calc_volume(signed=True)
    finally:
        bm.free()


def open_up(obj):
    """Delete one face, so the mesh is no longer closed."""
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.faces.ensure_lookup_table()
    bmesh.ops.delete(bm, geom=[bm.faces[0]], context="FACES_ONLY")
    bm.to_mesh(obj.data)
    bm.free()
    return obj


class Carve(unittest.TestCase):
    def setUp(self):
        reset_scene()
        self.plate = geo.box("plate", (0.20, 0.12, 0.016), location=(0, 0, 0.008))
        self.plate.data.materials.append(mat.metal("Steel"))

    def bore(self, x=0.0, name="bore", radius=0.012):
        obj = geo.lathe(name, [(0.0, -0.01), (radius, -0.01), (radius, 0.03), (0.0, 0.03)], 24)
        obj.location = (x, 0.0, 0.0)
        return obj

    def test_difference_cuts_a_hole_and_leaves_a_closed_mesh(self):
        before = volume(self.plate)
        result = carve.difference(self.plate, [self.bore(-0.05), self.bore(0.05, "bore2")])
        self.assertEqual(validate.mesh_issues(result), [])
        self.assertEqual(validate.interior_face_issues(result), [])
        self.assertEqual(validate.shell_count(result), 1)
        self.assertLess(volume(result), before)
        self.assertEqual(validate.self_intersection_issues(result), [])

    def test_cutters_are_consumed(self):
        carve.difference(self.plate, [self.bore()])
        self.assertNotIn("bore", bpy.data.objects)
        plate = geo.box("plate2", (0.2, 0.12, 0.016), location=(0, 0, 0.008))
        plate.data.materials.append(mat.metal("Steel"))
        carve.difference(plate, [self.bore(0.0, "kept")], keep_cutters=True)
        self.assertIn("kept", bpy.data.objects)

    def test_auto_solver_picks_manifold_only_when_every_operand_is_closed(self):
        result = carve.difference(self.plate, [self.bore()])
        self.assertEqual(result["woo_solver"], "MANIFOLD")

        reset_scene()
        plate = geo.box("plate", (0.20, 0.12, 0.016), location=(0, 0, 0.008))
        plate.data.materials.append(mat.metal("Steel"))
        result = carve.difference(plate, [open_up(self.bore())], check=False)
        self.assertEqual(result["woo_solver"], "EXACT")  # one open cutter is enough to take the safe road

    def test_manifold_solver_refuses_an_operand_that_is_not_closed(self):
        with self.assertRaises(carve.CarveError) as caught:
            carve.difference(self.plate, [open_up(self.bore())], solver="MANIFOLD")
        self.assertIn("needs closed meshes", str(caught.exception))

        reset_scene()
        plate = open_up(geo.box("plate", (0.20, 0.12, 0.016), location=(0, 0, 0.008)))
        plate.data.materials.append(mat.metal("Steel"))
        with self.assertRaises(carve.CarveError):
            carve.difference(plate, [self.bore()], solver="MANIFOLD")

    def test_an_open_target_keeps_its_geometry_through_exact(self):
        """The failure the MANIFOLD solver caused: 31 polygons became 5, with no error."""
        reset_scene()
        plate = open_up(geo.box("plate", (0.20, 0.12, 0.016), location=(0, 0, 0.008)))
        plate.data.materials.append(mat.metal("Steel"))
        result = carve.difference(plate, [self.bore()], check=False)
        self.assertGreater(len(result.data.polygons), 20)

    def test_disjoint_operands_are_named_not_silently_accepted(self):
        far = geo.box("far", (0.01, 0.01, 0.01), location=(5, 0, 0))
        with self.assertRaises(carve.CarveError) as caught:
            carve.difference(self.plate, [far])
        self.assertIn("does not overlap", str(caught.exception))
        self.assertIn("far", str(caught.exception))

    def test_an_intersection_that_contains_the_target_keeps_its_volume(self):
        """The case a blunt "the volume must fall" rule would have rejected."""
        before = volume(self.plate)
        result = carve.intersect(self.plate, geo.box("big", (1.0, 1.0, 1.0)))
        self.assertAlmostEqual(volume(result), before, delta=before * 1e-6)
        self.assertEqual(validate.mesh_issues(result), [])

    def test_a_difference_that_removes_everything_says_so(self):
        result = carve.difference(self.plate, [geo.box("big", (1.0, 1.0, 1.0))], check=False)
        self.assertEqual(len(result.data.polygons), 0)
        reset_scene()
        plate = geo.box("plate", (0.20, 0.12, 0.016), location=(0, 0, 0.008))
        plate.data.materials.append(mat.metal("Steel"))
        with self.assertRaises(carve.CarveError):  # with check on, an empty result is not quietly returned
            carve.difference(plate, [geo.box("big", (1.0, 1.0, 1.0))], expect_shells=1)

    def test_union_removes_the_faces_between_joined_parts(self):
        """What welding two solids cannot do: the shared faces have to go."""
        other = geo.box("other", (0.06, 0.06, 0.06), location=(0.10, 0, 0.008))
        other.data.materials.append(mat.metal("Steel"))
        result = carve.union(self.plate, [other], expect_shells=1)
        self.assertEqual(validate.interior_face_issues(result), [])
        self.assertEqual(validate.shell_count(result), 1)
        self.assertEqual(validate.mesh_issues(result), [])

    def test_union_of_a_contained_solid_is_the_target_unchanged(self):
        """The union of A and a solid wholly inside A is A. Nothing changing is the right answer, not a no-op."""
        inside = geo.box("inside", (0.04, 0.04, 0.008), location=(0, 0, 0.008))
        inside.data.materials.append(mat.metal("Steel"))
        before = volume(self.plate)
        result = carve.union(self.plate, [inside])
        self.assertAlmostEqual(volume(result), before, delta=before * 1e-6)
        self.assertEqual(validate.interior_face_issues(result), [])
        self.assertNotIn("inside", bpy.data.objects)

    def test_carving_is_reproducible(self):
        first = validate.fingerprint(carve.difference(self.plate, [self.bore()]))
        reset_scene()
        plate = geo.box("plate", (0.20, 0.12, 0.016), location=(0, 0, 0.008))
        plate.data.materials.append(mat.metal("Steel"))
        self.assertEqual(validate.fingerprint(carve.difference(plate, [self.bore()])), first)

    def test_an_unknown_solver_is_refused(self):
        with self.assertRaises(ValueError):
            carve.difference(self.plate, [self.bore()], solver="MAGIC")


class FinishEdges(unittest.TestCase):
    def setUp(self):
        reset_scene()
        self.plate = geo.box("plate", (0.20, 0.12, 0.016), location=(0, 0, 0.008))
        self.plate.data.materials.append(mat.metal("Steel"))

    def test_finish_edges_bevels_and_leaves_a_closed_mesh(self):
        before = validate.triangle_count(self.plate)
        result = carve.finish_edges(self.plate, 0.001, segments=2)
        self.assertGreater(result["triangles"], before)
        self.assertEqual(result["edges"], 12)  # a box has twelve sharp edges
        self.assertFalse(result["clamped"])
        self.assertEqual(validate.mesh_issues(self.plate), [])
        self.assertEqual(validate.self_intersection_issues(self.plate), [])

    def test_finish_edges_refuses_a_width_that_breaks_the_mesh(self):
        with self.assertRaises(carve.CarveError) as caught:
            carve.finish_edges(self.plate, 0.05)
        self.assertIn("thinnest wall", str(caught.exception))

    def test_finish_edges_reports_clamping(self):
        """A width wider than the plate is thick can only be delivered by narrowing it."""
        self.assertTrue(carve.finish_edges(self.plate, 0.02, segments=1, check=False)["clamped"])

    def test_finish_edges_respects_a_triangle_limit(self):
        with self.assertRaises(carve.CarveError) as caught:
            carve.finish_edges(self.plate, 0.001, segments=6, limit=50)
        self.assertIn("limit 50", str(caught.exception))
