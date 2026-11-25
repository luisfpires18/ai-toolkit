import unittest

import bpy

from toolkit.blender import geometry as geo, reset_scene, validate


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
