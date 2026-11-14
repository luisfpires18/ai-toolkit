import math
import unittest

import bmesh

from toolkit.blender import geometry as geo, materials as mat, reset_scene, validate

UNIT = ((-0.5, -0.5, -0.5), (0.5, 0.5, 0.5))


class AssetReportOptions(unittest.TestCase):
    """Phase 3's geometry checks in asset_report: which run unasked, and which a build has to switch on."""

    def setUp(self):
        reset_scene()

    def test_interior_faces_are_checked_unasked(self):
        verts = [(x, y, z) for x in (0.0, 0.1, 0.2) for y in (0.0, 0.1) for z in (0.0, 0.1)]
        at = verts.index
        faces = []
        for x0, x1 in ((0.0, 0.1), (0.1, 0.2)):  # two cells sharing the x = 0.1 wall, as welding leaves them
            faces += [(at((x0, 0.0, 0.0)), at((x0, 0.1, 0.0)), at((x0, 0.1, 0.1)), at((x0, 0.0, 0.1))),
                      (at((x1, 0.0, 0.0)), at((x1, 0.0, 0.1)), at((x1, 0.1, 0.1)), at((x1, 0.1, 0.0))),
                      (at((x0, 0.0, 0.0)), at((x0, 0.0, 0.1)), at((x1, 0.0, 0.1)), at((x1, 0.0, 0.0))),
                      (at((x0, 0.1, 0.0)), at((x1, 0.1, 0.0)), at((x1, 0.1, 0.1)), at((x0, 0.1, 0.1))),
                      (at((x0, 0.0, 0.0)), at((x1, 0.0, 0.0)), at((x1, 0.1, 0.0)), at((x0, 0.1, 0.0))),
                      (at((x0, 0.0, 0.1)), at((x0, 0.1, 0.1)), at((x1, 0.1, 0.1)), at((x1, 0.0, 0.1)))]
        report = validate.asset_report(geo.mesh_object("sealed", verts, faces))
        self.assertIn("sealed inside", " ".join(report["interior_faces"]))
        self.assertNotIn("interior_faces", validate.asset_report(geo.box("box", (1, 1, 1)), interior_faces=False))

    def test_shells_and_ngons_are_checked_only_when_the_build_states_them(self):
        two = geo.export_copy([geo.box("a", (0.1, 0.1, 0.1)), geo.box("b", (0.1, 0.1, 0.1), location=(1, 0, 0))],
                              "two")
        self.assertNotIn("shells", validate.asset_report(two))  # a row of rivets is many pieces on purpose
        self.assertIn("expected 1", " ".join(validate.asset_report(two, shells=1)["shells"]))
        self.assertEqual(validate.asset_report(two, shells=2)["shells"], [])

        disc = geo.lathe("disc", [(0.05, 0.0), (0.05, 0.02)], 12)
        self.assertNotIn("ngons", validate.asset_report(disc))
        self.assertIn("more than 4 sides", " ".join(validate.asset_report(disc, max_ngon=4)["ngons"]))

    def test_self_intersection_is_off_unless_the_build_says_it_made_one_solid(self):
        """Parts pushed together, like the hammer's head round its handle, cross on purpose."""
        parts = geo.export_copy([geo.box("a", (0.1, 0.1, 0.1)),
                                 geo.box("b", (0.06, 0.06, 0.06), location=(0.05, 0, 0))], "parts")
        self.assertNotIn("self_intersection", validate.asset_report(parts))
        report = validate.asset_report(parts, self_intersection=True)
        self.assertIn("pass through each other", " ".join(report["self_intersection"]))
        self.assertFalse(validate.passed(report))

    def test_an_exhausted_budget_fails_the_report(self):
        """Too big to check is not clean: the owner's correction to the plan."""
        box = geo.box("box", (0.1, 0.1, 0.1))
        geo.bevel(box, 0.01, 3)
        geo.apply_modifiers(box)
        report = validate.asset_report(box, self_intersection=True, intersection_limit=5)
        self.assertIn("not proven free", " ".join(report["self_intersection"]))
        self.assertFalse(validate.passed(report))
        given_the_budget = validate.asset_report(box, self_intersection=True)
        self.assertEqual(given_the_budget["self_intersection"], [])


class FeatureSize(unittest.TestCase):
    """An engraving too fine for its texture, reported against the asset's own texel density (PLAN-v0.3.md)."""

    def setUp(self):
        reset_scene()
        from toolkit.blender import uv

        self.plate = geo.box("plate", (0.1, 0.1, 0.01))
        uv.unwrap(self.plate, padding=4, size=1024)
        self.density = uv.set_texel_density(self.plate, 1024, size=1024, padding=4)["achieved"]

    def test_a_groove_too_fine_for_its_texture_is_reported(self):
        issues = validate.feature_size_issues(self.plate, 1024, 1024, features={"groove": 0.0004})
        self.assertEqual(len(issues), 1)
        self.assertIn("groove: 0.4 mm is 0.41 texels at 1024 texels per metre", issues[0])
        self.assertIn("10000 texels per metre would carry it, a 16384 px texture", issues[0])
        # Measured from the UVs when no density is given, which is what the asset actually holds.
        self.assertGreater(self.density, 900)
        self.assertIn("0.4 mm", " ".join(validate.feature_size_issues(self.plate, 1024, features={"g": 0.0004})))
        self.assertEqual(validate.feature_size_issues(self.plate, 1024, features={"groove": 0.005}), [])

    def test_feature_size_is_advisory_and_configurable(self):
        before = validate.fingerprint(self.plate)
        self.assertEqual(validate.feature_size_issues(self.plate, 1024, 1024, 0.25, features={"groove": 0.0004}), [])
        self.assertTrue(validate.feature_size_issues(self.plate, 1024, 1024, 4, features={"groove": 0.0004}))
        self.assertEqual(validate.fingerprint(self.plate), before)  # reporting never changes the asset
        with self.assertRaises(ValueError):
            validate.feature_size_issues(self.plate, 1024, 1024, 0, features={"groove": 0.0004})
        for width in (0.0, -0.001):
            with self.assertRaises(ValueError) as caught:
                validate.feature_size_issues(self.plate, 1024, 1024, features={"groove": width})
            self.assertIn("feature widths must be positive", str(caught.exception))
        bare = geo.box("bare", (0.1, 0.1, 0.01))
        self.assertIn("no UV map", " ".join(validate.feature_size_issues(bare, 1024, features={"groove": 0.005})))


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
