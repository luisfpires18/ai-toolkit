import math
import unittest

import bmesh

from toolkit.blender import geometry as geo, materials as mat, reset_scene, validate

UNIT = ((-0.5, -0.5, -0.5), (0.5, 0.5, 0.5))


class Validate(unittest.TestCase):
    def setUp(self):
        reset_scene()
        self.box = geo.box("box", (1, 1, 1))

    def test_clean_asset_passes_every_check(self):
        self.box.data.materials.append(mat.pbr("A", (0.5, 0.5, 0.5)))
        geo.uv_unwrap(self.box)
        report = validate.asset_report(self.box, UNIT, materials=("A",), max_triangles=12)
        self.assertTrue(validate.passed(report), report)

    def test_open_mesh(self):
        plane = geo.mesh_object("plane", [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)], [(0, 1, 2, 3)])
        self.assertIn("4 non-manifold or open edges", validate.mesh_issues(plane))
        self.assertEqual(validate.mesh_issues(plane, closed=False), [])

    def test_inside_out_and_mixed_winding(self):
        self.box.data.flip_normals()
        self.assertIn("normals point inward", " ".join(validate.mesh_issues(self.box)))
        bm = bmesh.new()
        bm.from_mesh(self.box.data)
        bmesh.ops.reverse_faces(bm, faces=bm.faces[:1])
        bm.to_mesh(self.box.data)
        bm.free()
        self.assertIn("4 edges between faces of opposite winding", validate.mesh_issues(self.box))

    def test_loose_and_degenerate_geometry(self):
        mesh = geo.mesh_object("bad", [(0, 0, 0), (1, 0, 0), (2, 0, 0), (5, 5, 5)], [(0, 1, 2)])
        self.assertEqual(validate.mesh_issues(mesh, closed=False), ["1 loose vertices", "1 zero-area faces"])

    def test_unapplied_transforms(self):
        self.box.location, self.box.rotation_euler.x, self.box.scale = (1, 0, 0), 0.3, (2, 2, 2)
        issues = " ".join(validate.transform_issues(self.box))
        for expected in ("rotation", "scale", "not the world origin"):
            self.assertIn(expected, issues)

    def test_bounds_mismatch(self):
        self.assertEqual(validate.bounds_issues(self.box, *UNIT), [])
        issues = validate.bounds_issues(self.box, (-0.5, -0.5, -0.5), (0.5, 0.5, 0.6))
        self.assertEqual(len(issues), 1)
        self.assertIn("max Z", issues[0])

    def test_material_problems(self):
        self.assertEqual(validate.material_issues(self.box), ["no materials"])
        self.box.data.materials.append(mat.pbr("A", (0.5, 0.5, 0.5)))
        self.box.data.materials.append(None)
        issues = " ".join(validate.material_issues(self.box, required=("Steel",)))
        for expected in ("slot 1 is empty", "slot 1 (empty) is unused", "missing material Steel"):
            self.assertIn(expected, issues)

    def test_triangle_budget(self):
        self.assertEqual(validate.budget_issues(self.box, 12), [])
        self.assertEqual(validate.budget_issues(self.box, 11), ["12 triangles, budget 11"])

    def test_pairing_finds_a_correspondence_greedy_matching_would_miss(self):
        """Mesh normals 0 and 9 degrees apart, exported ones at 4.4 and -4.8 degrees, tolerance 5.

        Taking the closest first pairs 4.4 with 0 (4.4 away, against 4.6 to the 9) and leaves -4.8 with only the 9,
        13.8 away, so it would report a failure although 4.4-with-9 and -4.8-with-0 both fit.
        """
        def turn(degrees):
            return (math.cos(math.radians(degrees)), math.sin(math.radians(degrees)), 0.0)

        source, exported = [turn(0.0), turn(9.0)], [turn(4.4), turn(-4.8)]
        limit = math.cos(math.radians(5.0))
        candidates = [[j for j, other in enumerate(source) if sum(a * b for a, b in zip(normal, other)) >= limit]
                      for normal in exported]
        self.assertEqual(candidates, [[0, 1], [0]])

        taken = validate._pair_up(candidates, len(source))
        self.assertEqual(len(taken), 2)  # every exported normal paired with a different mesh normal
        self.assertEqual(sorted(taken.values()), [0, 1])

    def test_pairing_reports_what_cannot_be_paired(self):
        taken = validate._pair_up([[0], [0], [1]], 2)  # the first two normals both fit only the same mesh corner
        self.assertEqual(taken, {0: 0, 1: 2})  # one of them is left over, and the caller reports it

    def test_fingerprint_tracks_geometry_only(self):
        first = validate.fingerprint(self.box)
        self.assertEqual(validate.fingerprint(geo.box("again", (1, 1, 1))), first)
        self.box.data.vertices[0].co.x -= 0.001
        self.assertNotEqual(validate.fingerprint(self.box), first)
