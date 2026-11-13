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


class GeometryChecks(unittest.TestCase):
    def setUp(self):
        reset_scene()

    def test_shells_counts_separate_pieces(self):
        box = geo.box("one", (0.1, 0.1, 0.1))
        self.assertEqual(validate.shell_count(box), 1)
        self.assertEqual(validate.shell_issues(box, 1), [])
        two = geo.export_copy([geo.box("a", (0.1, 0.1, 0.1)), geo.box("b", (0.1, 0.1, 0.1), location=(1, 0, 0))],
                              "two")
        self.assertEqual(validate.shell_count(two), 2)
        self.assertIn("expected 1", " ".join(validate.shell_issues(two, 1)))

    def test_interior_faces_are_found(self):
        """Two cells sharing a wall: nothing outside can see that wall, and an engine's normals break on it.

        This is what welding two touching solids leaves behind, and what carve.union removes.
        """
        self.assertEqual(validate.interior_face_issues(geo.box("clean", (0.1, 0.1, 0.1))), [])

        verts = [(x, y, z) for x in (0.0, 0.1, 0.2) for y in (0.0, 0.1) for z in (0.0, 0.1)]

        def at(x, y, z):
            return verts.index((x, y, z))

        def cell(x0, x1):
            return [
                (at(x0, 0.0, 0.0), at(x0, 0.1, 0.0), at(x0, 0.1, 0.1), at(x0, 0.0, 0.1)),  # the x0 wall
                (at(x1, 0.0, 0.0), at(x1, 0.0, 0.1), at(x1, 0.1, 0.1), at(x1, 0.1, 0.0)),  # the x1 wall
                (at(x0, 0.0, 0.0), at(x0, 0.0, 0.1), at(x1, 0.0, 0.1), at(x1, 0.0, 0.0)),
                (at(x0, 0.1, 0.0), at(x1, 0.1, 0.0), at(x1, 0.1, 0.1), at(x0, 0.1, 0.1)),
                (at(x0, 0.0, 0.0), at(x1, 0.0, 0.0), at(x1, 0.1, 0.0), at(x0, 0.1, 0.0)),
                (at(x0, 0.0, 0.1), at(x0, 0.1, 0.1), at(x1, 0.1, 0.1), at(x1, 0.0, 0.1)),
            ]

        sealed = geo.mesh_object("sealed", verts, cell(0.0, 0.1) + cell(0.1, 0.2))
        self.assertIn("sealed inside", " ".join(validate.interior_face_issues(sealed)))

    def test_ngons_are_reported(self):
        box = geo.box("box", (0.1, 0.1, 0.1))
        self.assertEqual(validate.ngon_issues(box), [])
        disc = geo.lathe("disc", [(0.05, 0.0), (0.05, 0.02)], 12)  # flat caps, so each is a 12-sided polygon
        self.assertIn("more than 4 sides", " ".join(validate.ngon_issues(disc)))
        self.assertEqual(validate.ngon_issues(disc, max_sides=12), [])

    def test_self_intersection_is_found_and_clean_meshes_pass(self):
        clean = geo.box("clean", (0.1, 0.1, 0.1))
        self.assertEqual(validate.self_intersection_issues(clean), [])
        # The smaller box pierces the larger one's wall, so faces genuinely pass through faces. Two boxes of the
        # same size offset along one axis only touch, which is why this needs a size difference.
        crossing = geo.export_copy([geo.box("a", (0.1, 0.1, 0.1)),
                                    geo.box("b", (0.06, 0.06, 0.06), location=(0.05, 0, 0))], "crossing")
        self.assertEqual(validate.mesh_issues(crossing, closed=False), [])  # v0.2 sees nothing wrong here
        self.assertIn("pass through each other", " ".join(validate.self_intersection_issues(crossing)))

    def test_neighbours_that_cross_away_from_what_they_share_are_found(self):
        """Sharing a vertex or an edge does not make two faces safe: one can fold back through the other."""
        through = geo.mesh_object(
            "through",
            [(0, 0, 0), (1, 0, 0), (0, 1, 0),              # a flat triangle
             (0.3, 0.3, -0.5), (0.3, 0.3, 0.5)],           # a second sharing only vertex 0, piercing the first
            [(0, 1, 2), (0, 3, 4)])
        self.assertIn("pass through each other", " ".join(validate.self_intersection_issues(through)))

        folded = geo.mesh_object(
            "folded",
            [(0, 0, 0), (1, 0, 0), (0, 1, 0), (0.2, 0.2, 0)],  # sharing an edge and folded flat onto the first
            [(0, 1, 2), (0, 1, 3)])
        self.assertIn("pass through each other", " ".join(validate.self_intersection_issues(folded)))

        hinge = geo.mesh_object(
            "hinge",
            [(0, 0, 0), (1, 0, 0), (0, 1, 0), (0, -1, 1)],  # ordinary adjacency: a fold along a shared edge
            [(0, 1, 2), (0, 1, 3)])
        self.assertEqual(validate.self_intersection_issues(hinge), [])

        corner = geo.mesh_object(
            "corner",
            [(0, 0, 0), (1, 0, 0), (0, 1, 0), (-1, 0, 1), (0, -1, 1)],  # two faces meeting at one vertex only
            [(0, 1, 2), (0, 3, 4)])
        self.assertEqual(validate.self_intersection_issues(corner), [])

    def test_overlapping_coplanar_faces_are_found(self):
        """Two faces in one plane covering the same ground never cross an edge, so the edge test alone sees
        nothing. They are a duplicate face or a surface folded onto itself, and they z-fight in every engine."""
        doubled = geo.mesh_object(
            "doubled",
            [(0, 0, 0), (1, 0, 0), (0, 1, 0),  # one triangle
             (0.2, 0.2, 0), (1.2, 0.2, 0), (0.2, 1.2, 0)],  # another in the same plane, distinct vertices
            [(0, 1, 2), (3, 4, 5)])
        self.assertEqual(validate.mesh_issues(doubled, closed=False), [])  # topology alone sees nothing wrong
        self.assertIn("pass through each other", " ".join(validate.self_intersection_issues(doubled)))

        # Two long thin triangles crossing in a narrow lens: they share area, and neither middle falls inside
        # the other, so asking about centroids would call this clean.
        lens = geo.mesh_object(
            "lens",
            [(0, 0, 0), (4, 0, 0), (0, 0.5, 0),
             (0.5, -2, 0), (1.0, -2, 0), (0.75, 2, 0)],
            [(0, 1, 2), (3, 4, 5)])
        self.assertIn("pass through each other", " ".join(validate.self_intersection_issues(lens)))

        apart = geo.mesh_object(
            "apart",
            [(0, 0, 0), (1, 0, 0), (0, 1, 0), (2, 2, 0), (3, 2, 0), (2, 3, 0)],
            [(0, 1, 2), (3, 4, 5)])
        self.assertEqual(validate.self_intersection_issues(apart), [])  # same plane, no shared ground

        stacked = geo.mesh_object(
            "stacked",
            [(0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 0.5), (1, 0, 0.5), (0, 1, 0.5)],
            [(0, 1, 2), (3, 4, 5)])
        self.assertEqual(validate.self_intersection_issues(stacked), [])  # parallel planes never meet

    def test_self_intersection_is_found_on_a_rotated_object(self):
        """The grid has to be built in world space: two corners of the local box do not span a rotated object."""
        crossing = geo.export_copy([geo.box("a", (0.1, 0.1, 0.1)),
                                    geo.box("b", (0.06, 0.06, 0.06), location=(0.05, 0, 0))], "crossing")
        crossing.rotation_euler = (0.6, 0.4, 0.9)
        crossing.location = (1.0, -2.0, 0.5)
        bpy.context.view_layer.update()
        self.assertIn("pass through each other", " ".join(validate.self_intersection_issues(crossing)))

        clean = geo.box("clean", (0.1, 0.1, 0.1))
        clean.rotation_euler = (0.6, 0.4, 0.9)
        bpy.context.view_layer.update()
        self.assertEqual(validate.self_intersection_issues(clean), [])

    def test_an_exhausted_budget_is_reported_not_passed(self):
        """Stopping early is "unknown", never "clean", and asset_report has to fail on it."""
        box = geo.box("box", (0.1, 0.1, 0.1))
        geo.bevel(box, 0.01, 3)
        geo.apply_modifiers(box)
        issues = validate.self_intersection_issues(box, limit=5)
        self.assertEqual(len(issues), 1)
        self.assertIn("not proven free of self-intersection", issues[0])
        self.assertIn("checked 5", issues[0])
        self.assertEqual(validate.self_intersection_issues(box), [])  # with the budget it needs, it is clean
