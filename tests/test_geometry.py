import math
import unittest

import bmesh

from toolkit.blender import geometry as geo, materials as mat, reset_scene, validate


def volume(obj):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    v = bm.calc_volume(signed=True)
    bm.free()
    return v


class Geometry(unittest.TestCase):
    def setUp(self):
        reset_scene()

    def assertVector(self, got, want, places=6):
        for g, w in zip(got, want):
            self.assertAlmostEqual(g, w, places)

    def test_box_is_closed_outward_and_exact(self):
        box = geo.box("box", (1, 2, 3), location=(1, 1, 1))
        self.assertEqual(validate.mesh_issues(box), [])
        self.assertVector(box.dimensions, (1, 2, 3))
        self.assertVector(geo.bounds([box])[0], (0.5, 0.0, -0.5))
        self.assertAlmostEqual(volume(box), 6.0)

    def test_lathe_caps_ends_and_closes_poles(self):
        cylinder = geo.lathe("cylinder", [(1.0, 0.0), (1.0, 2.0)], segments=64)
        self.assertEqual(validate.mesh_issues(cylinder), [])
        self.assertEqual(len(cylinder.data.polygons), 64 + 2)
        self.assertAlmostEqual(volume(cylinder), 2 * 0.5 * 64 * math.sin(2 * math.pi / 64), 5)  # regular 64-gon
        cone = geo.lathe("cone", [(0.0, 0.0), (1.0, 0.0), (0.0, 1.0)], segments=16)
        self.assertEqual(validate.mesh_issues(cone), [])
        self.assertTrue(all(len(p.vertices) == 3 for p in cone.data.polygons))
        self.assertVector(cone.dimensions, (2, 2, 1))

    def test_loft_tip_and_ring_sizes(self):
        blade = geo.loft("blade", [(0.0, geo.rect(0.02, 0.004)), (0.5, geo.rect(0.015, 0.003))], tip=(0, 0, 0.6))
        self.assertEqual(validate.mesh_issues(blade), [])
        self.assertEqual(len(blade.data.polygons), 4 + 1 + 4)
        self.assertAlmostEqual(blade.dimensions.z, 0.6)
        with self.assertRaises(ValueError):
            geo.loft("bad", [(0.0, geo.rect(1, 1)), (1.0, [(0, 0), (1, 0), (0, 1)])])

    def test_bevel_keeps_bounds_and_rounds_edges(self):
        box = geo.box("box", (1, 1, 1))
        geo.bevel(box, 0.1, segments=2)
        self.assertVector(box.dimensions, (1, 1, 1))
        self.assertGreater(validate.triangle_count(box), 12)
        self.assertEqual(validate.mesh_issues(box), [])

    def test_smooth_by_angle_keeps_box_edges_hard(self):
        box = geo.box("box", (1, 1, 1))
        geo.smooth_by_angle(box, 30)
        self.assertTrue(all(p.use_smooth for p in box.data.polygons))
        self.assertEqual(sum(d.value for d in box.data.attributes["sharp_edge"].data), 12)

    def test_apply_transforms_bakes_mirror_rotation_scale(self):
        box = geo.box("box", (1, 1, 1))
        box.location, box.rotation_euler.z, box.scale = (1, 2, 3), 0.5, (2, -1, 1)
        before = geo.bounds([box])
        geo.apply_transforms(box)
        self.assertEqual(validate.transform_issues(box), [])
        self.assertEqual(validate.mesh_issues(box), [])  # the mirror did not leave it inside out
        for b, a in zip(before, geo.bounds([box])):
            self.assertVector(a, b)

    def test_pivot_to_origin_defaults_to_ground_point(self):
        box = geo.box("box", (1, 1, 2), location=(3, 4, 5))
        geo.pivot_to_origin(box)
        lo, hi = geo.bounds([box])
        self.assertVector(lo, (-0.5, -0.5, 0.0))
        self.assertVector(hi, (0.5, 0.5, 2.0))
        self.assertEqual(validate.transform_issues(box), [])

    def test_clean_merges_doubles_and_drops_loose_vertices(self):
        quad = geo.mesh_object("quad", [(0, 0, 0), (1, 0, 0), (1, 1, 0), (1, 1, 0), (0, 1, 0), (0, 0, 0), (9, 9, 9)],
                               [(0, 1, 2), (3, 4, 5)])
        issues = " ".join(validate.mesh_issues(quad, closed=False))
        self.assertIn("duplicate vertices", issues)
        self.assertIn("loose vertices", issues)
        geo.clean(quad)
        self.assertEqual(len(quad.data.vertices), 4)
        self.assertEqual(validate.mesh_issues(quad, closed=False), [])

    def test_export_copy_joins_and_leaves_sources_editable(self):
        a = geo.box("a", (1, 1, 1))
        a.data.materials.append(mat.pbr("A", (0.5, 0.5, 0.5)))
        geo.bevel(a, 0.05)
        b = geo.box("b", (1, 1, 1), location=(2, 0, 0))
        b.rotation_euler.z = math.pi / 2
        b.data.materials.append(mat.pbr("B", (0.4, 0.4, 0.4)))
        joined = geo.export_copy([a, b], "joined")
        self.assertEqual(sorted(s.material.name for s in joined.material_slots), ["A", "B"])
        self.assertEqual(len(joined.modifiers), 0)
        self.assertEqual([m.type for m in a.modifiers], ["BEVEL"])
        self.assertEqual(validate.transform_issues(joined), [])
        self.assertEqual(validate.mesh_issues(joined), [])
        self.assertVector(geo.bounds([joined])[1], (2.5, 0.5, 0.5))

    def test_uv_unwrap_fills_unit_square(self):
        box = geo.box("box", (1, 2, 3))
        self.assertEqual(validate.uv_issues(box), ["no UV map"])
        geo.uv_unwrap(box)
        self.assertEqual(validate.uv_issues(box), [])
