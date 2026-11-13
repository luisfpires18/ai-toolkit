import math
import unittest

import bpy

from toolkit.blender import geometry as geo, reset_scene, uv, validate


class Uv(unittest.TestCase):
    def setUp(self):
        reset_scene()
        self.box = geo.box("box", (1.0, 2.0, 3.0))

    def test_unwrap_packs_inside_the_unit_square_with_padding(self):
        uv.unwrap(self.box, padding=8, size=512)
        self.assertEqual(validate.uv_island_issues(self.box, size=512, padding=8), [])
        low_u, low_v, high_u, high_v = uv.uv_bounds(self.box)
        self.assertGreaterEqual(min(low_u, low_v) * 512, 7.5)
        self.assertLessEqual(max(high_u, high_v), 1.0)

    def test_padding_is_pixels_at_the_stated_size(self):
        """The same fraction is twice as many pixels at twice the size, so padding is asked for in pixels."""
        uv.unwrap(self.box, padding=16, size=256)
        border = min(uv.uv_bounds(self.box)[:2]) * 256
        self.assertGreaterEqual(border, 15.5)
        self.assertEqual(validate.uv_island_issues(self.box, size=256, padding=16), [])
        # The same layout judged at a smaller padding is fine, at a larger one it is not.
        self.assertIn("padding", " ".join(validate.uv_island_issues(self.box, size=256, padding=48)))

    def test_unwrap_gives_every_face_the_same_density(self):
        uv.unwrap(self.box, size=512)
        measured = uv.texel_density(self.box, 512)
        self.assertLess(measured["spread"], 0.05)
        self.assertGreater(measured["mean"], 0)

    def test_density_follows_the_object_scale(self):
        """A bigger object at the same texture size has fewer texels per metre."""
        uv.unwrap(self.box, size=512)
        before = uv.texel_density(self.box, 512)["mean"]
        self.box.scale = (2.0, 2.0, 2.0)
        bpy.context.view_layer.update()
        self.assertAlmostEqual(uv.texel_density(self.box, 512)["mean"], before / 2, delta=before * 0.02)

    def test_density_follows_the_texture_size(self):
        uv.unwrap(self.box, size=512)
        self.assertAlmostEqual(uv.texel_density(self.box, 1024)["mean"],
                               2 * uv.texel_density(self.box, 512)["mean"], delta=1.0)

    def test_density_of_a_concave_ngon_is_the_real_one(self):
        """A U-shaped face covers 7 square metres, not the 11 a fan from its first corner would sum.

        Its UVs are the same shape at a third of the size, so at 512 px the density is exactly 512 / 3.
        """
        u_shape = [(0, 0, 0), (3, 0, 0), (3, 3, 0), (2, 3, 0), (2, 1, 0), (1, 1, 0), (1, 3, 0), (0, 3, 0)]
        obj = geo.mesh_object("u", u_shape, [tuple(range(8))])
        layer = obj.data.uv_layers.new(name="UVMap")
        for loop in obj.data.loops:
            position = obj.data.vertices[loop.vertex_index].co
            layer.data[loop.index].uv = (position.x / 3, position.y / 3)

        measured = uv.texel_density(obj, 512)
        self.assertAlmostEqual(measured["mean"], 512 / 3, delta=0.5)
        # A fan sums 11 square metres instead of 7, which reads as about 136 texels per metre.
        self.assertGreater(abs(measured["mean"] - 136.1), 10.0)

    def test_set_texel_density_hits_an_attainable_target(self):
        uv.unwrap(self.box, size=1024)
        result = uv.set_texel_density(self.box, 64.0, size=1024)
        self.assertTrue(result["fits"], result)
        self.assertAlmostEqual(result["achieved"], 64.0, delta=64.0 * 0.05)
        self.assertEqual(validate.density_issues(self.box, 64.0, size=1024, result=result), [])
        self.assertEqual(validate.uv_island_issues(self.box, size=1024, padding=8), [])

    def test_unattainable_density_is_reported_not_silently_degraded(self):
        """The owner's condition: never shrink an asset to make a target fit, say the target does not fit."""
        uv.unwrap(self.box, size=512)
        result = uv.set_texel_density(self.box, 4000.0, size=512)
        self.assertFalse(result["fits"], result)
        self.assertLess(result["achieved"], 4000.0)
        self.assertGreater(result["needed_size"], 512)
        self.assertEqual(validate.uv_island_issues(self.box, size=512, padding=8), [])  # still a usable layout

        issues = " ".join(validate.density_issues(self.box, 4000.0, size=512, result=result))
        self.assertIn("does not fit", issues)
        self.assertIn(str(result["needed_size"]), issues)

    def test_density_target_is_per_asset(self):
        """Two assets, two targets, each judged against its own."""
        small = geo.box("small", (0.1, 0.1, 0.1))
        for obj, target in ((self.box, 64.0), (small, 2048.0)):
            uv.unwrap(obj, size=1024)
            result = uv.set_texel_density(obj, target, size=1024)
            self.assertTrue(result["fits"], (obj.name, result))
            self.assertEqual(validate.density_issues(obj, target, size=1024, result=result), [], obj.name)
        self.assertIn("texel density", " ".join(validate.density_issues(small, 64.0, size=1024)))

    def test_pack_keeps_the_layout_valid(self):
        uv.unwrap(self.box, padding=4, size=256)
        uv.pack(self.box, padding=16, size=256)
        self.assertEqual(validate.uv_island_issues(self.box, size=256, padding=16), [])


class UvValidation(unittest.TestCase):
    def setUp(self):
        reset_scene()
        self.box = geo.box("box", (1.0, 1.0, 1.0))

    def test_missing_uv_map(self):
        self.assertEqual(validate.uv_island_issues(self.box), ["no UV map"])
        self.assertEqual(validate.density_issues(self.box, 1024.0), ["no UV map, so no texel density"])

    def test_overlapping_islands_are_caught(self):
        uv.unwrap(self.box, size=512)
        self.assertEqual(validate.uv_island_issues(self.box, size=512, padding=8), [])
        layer = self.box.data.uv_layers.active.data
        coords = [0.0] * (len(self.box.data.loops) * 2)
        layer.foreach_get("uv", coords)
        for i in range(8):  # drop one face's corners onto another face's island
            coords[i] = coords[i + 16]
        layer.foreach_set("uv", coords)
        self.box.data.update()
        self.assertIn("overlap", " ".join(validate.uv_island_issues(self.box, size=512, padding=8)))

    def test_islands_outside_the_unit_square_are_caught(self):
        uv.unwrap(self.box, size=512)
        uv._scale_uvs(self.box, 3.0)
        self.assertIn("outside 0..1", " ".join(validate.uv_island_issues(self.box, size=512)))

    def test_island_count(self):
        plane = geo.mesh_object("plane", [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)], [(0, 1, 2, 3)])
        uv.unwrap(plane, size=512)
        self.assertEqual(validate.island_count(plane), 1)
        uv.unwrap(self.box, size=512)
        pieces = validate.island_count(self.box)
        self.assertGreater(pieces, 1)  # a cube cannot be one unbroken island
        self.assertEqual(validate.uv_island_issues(self.box, size=512, max_islands=pieces), [])
        self.assertIn(f"{pieces} UV islands",
                      " ".join(validate.uv_island_issues(self.box, size=512, max_islands=pieces - 1)))

    def test_uneven_density_is_reported(self):
        uv.unwrap(self.box, size=512, uniform=False)
        layer = self.box.data.uv_layers.active.data
        coords = [0.0] * (len(self.box.data.loops) * 2)
        layer.foreach_get("uv", coords)
        for i in range(0, 8):  # shrink one face's island, leaving the rest alone
            coords[i] = 0.5 + (coords[i] - 0.5) * 0.1
        layer.foreach_set("uv", coords)
        self.box.data.update()
        self.assertIn("varies by", " ".join(validate.density_issues(self.box, 512.0, size=512, tolerance=10.0)))

    def test_collapsed_uv_face_is_not_an_overlap(self):
        """A face whose UVs collapse to a point covers no area, so it cannot overlap the island it sits inside.

        woo-rts unwraps that way on purpose, collapsing each part onto one palette cell.
        """
        uv.unwrap(self.box, size=512)
        self.assertEqual(validate.uv_island_issues(self.box, size=512, padding=8), [])
        layer = self.box.data.uv_layers.active.data
        coords = [0.0] * (len(self.box.data.loops) * 2)
        layer.foreach_get("uv", coords)
        inside = (coords[16], coords[17])  # a point on another face's island
        for i in range(0, 8, 2):
            coords[i], coords[i + 1] = inside
        layer.foreach_set("uv", coords)
        self.box.data.update()
        self.assertEqual(validate.uv_island_issues(self.box, size=512, padding=8), [])

    def test_a_triangulated_mesh_does_not_overlap_itself(self):
        """Neighbouring triangles share an edge. Treating that as an overlap would condemn every export mesh,
        which is triangulated by export_copy."""
        asset = geo.export_copy([geo.box("part", (0.3, 0.2, 0.012))], "asset")
        self.assertTrue(all(len(p.vertices) == 3 for p in asset.data.polygons))
        uv.unwrap(asset, padding=8, size=512)
        self.assertEqual(validate.uv_island_issues(asset, size=512, padding=8), [])

    def test_islands_touching_at_one_point_stay_separate(self):
        """Two quads that share a single UV corner are two islands: counting by UV position would merge them,
        and a cap on islands would then pass for a layout that breaks it."""
        quads = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0), (2, 0, 0), (3, 0, 0), (3, 1, 0), (2, 1, 0)]
        obj = geo.mesh_object("touching", quads, [(0, 1, 2, 3), (4, 5, 6, 7)])
        layer = obj.data.uv_layers.new(name="UVMap")
        corners = [(0.0, 0.0), (0.4, 0.0), (0.4, 0.4), (0.0, 0.4),  # first quad
                   (0.4, 0.4), (0.8, 0.4), (0.8, 0.8), (0.4, 0.8)]  # second, meeting it at (0.4, 0.4)
        for loop in obj.data.loops:
            layer.data[loop.index].uv = corners[loop.vertex_index]

        self.assertEqual(validate.island_count(obj), 2)
        self.assertEqual(validate.uv_island_issues(obj, size=512, padding=0, max_islands=2), [])
        self.assertIn("2 UV islands", " ".join(validate.uv_island_issues(obj, size=512, padding=0, max_islands=1)))

    def test_faces_joined_across_a_shared_edge_are_one_island(self):
        """The other half of the rule: two faces sharing an edge with matching UVs are one island, and giving
        that edge different UVs on each side, which is what a seam is, splits them."""
        strip = [(0, 0, 0), (1, 0, 0), (2, 0, 0), (2, 1, 0), (1, 1, 0), (0, 1, 0)]
        obj = geo.mesh_object("strip", strip, [(0, 1, 4, 5), (1, 2, 3, 4)])
        layer = obj.data.uv_layers.new(name="UVMap")
        joined = [(0.0, 0.0), (0.4, 0.0), (0.8, 0.0), (0.8, 0.4), (0.4, 0.4), (0.0, 0.4)]

        def layout(offset_second_face):
            for face in obj.data.polygons:
                for loop in face.loop_indices:
                    u, v = joined[obj.data.loops[loop].vertex_index]
                    layer.data[loop].uv = (u, v + offset_second_face) if face.index == 1 else (u, v)

        layout(0.0)
        self.assertEqual(validate.island_count(obj), 1)
        layout(0.5)  # the second face moves away, so the shared edge has different UVs on each side: a seam
        self.assertEqual(validate.island_count(obj), 2)

    def test_concave_ngon_does_not_report_a_false_overlap(self):
        """A U-shaped face and a separate face sitting in its dent do not overlap, and must not be reported.

        Triangulating the U as a fan from its first corner would sweep across the dent, so the dent's face would
        read as overlapping. The check uses the mesh's own triangulation instead.
        """
        u_shape = [(0, 0, 0), (3, 0, 0), (3, 3, 0), (2, 3, 0), (2, 1, 0), (1, 1, 0), (1, 3, 0), (0, 3, 0)]
        in_dent = [(1.3, 1.3, 0), (1.9, 1.3, 0), (1.9, 1.9, 0), (1.3, 1.9, 0)]
        obj = geo.mesh_object("u", u_shape + in_dent, [tuple(range(8)), (8, 9, 10, 11)])
        layer = obj.data.uv_layers.new(name="UVMap")
        for loop in obj.data.loops:  # the UV layout mirrors the shape, scaled into 0..1
            position = obj.data.vertices[loop.vertex_index].co
            layer.data[loop.index].uv = (position.x / 3, position.y / 3)

        self.assertEqual(validate.uv_island_issues(obj, size=512, padding=0), [])

        # The fan the old code used really would have covered the dent, so this test has something to catch.
        fan = ((0.0, 0.0), (2 / 3, 1.0), (2 / 3, 1 / 3))  # corner 0 with the U's two inner corners
        quad = ((1.3 / 3, 1.3 / 3), (1.9 / 3, 1.3 / 3), (1.9 / 3, 1.9 / 3))
        self.assertTrue(validate._overlapping(fan, quad))

    def test_degenerate_triangles_never_overlap(self):
        point = ((0.3, 0.3), (0.3, 0.3), (0.3, 0.3))
        line = ((0.1, 0.1), (0.5, 0.5), (0.9, 0.9))
        big = ((0.0, 0.0), (1.0, 0.0), (0.0, 1.0))
        self.assertFalse(validate._overlapping(point, big))
        self.assertFalse(validate._overlapping(big, point))
        self.assertFalse(validate._overlapping(line, big))
        self.assertFalse(validate._overlapping(point, line))

    def test_v01_uv_unwrap_still_works_as_it_did(self):
        """geometry.uv_unwrap keeps its v0.1.0 signature and meaning: a fraction margin, no repacking."""
        geo.uv_unwrap(self.box)
        self.assertEqual(validate.uv_issues(self.box), [])
        geo.uv_unwrap(self.box, angle=45.0, margin=0.05)
        self.assertEqual(validate.uv_issues(self.box), [])
        self.assertGreater(uv.texel_density(self.box, 512)["mean"], 0)

    def test_triangle_overlap_test(self):
        a = ((0.0, 0.0), (1.0, 0.0), (0.0, 1.0))
        self.assertTrue(validate._overlapping(a, ((0.1, 0.1), (0.9, 0.1), (0.1, 0.9))))  # b inside a
        self.assertTrue(validate._overlapping(a, ((0.3, 0.3), (1.3, 0.3), (0.3, 1.3))))  # crossing the hypotenuse
        self.assertFalse(validate._overlapping(a, ((2.0, 2.0), (3.0, 2.0), (2.0, 3.0))))  # far apart
        self.assertFalse(validate._overlapping(a, ((1.0, 1.0), (2.0, 0.0), (2.0, 2.0))))  # touching at a point
        self.assertFalse(validate._overlapping(a, ((0.5, 0.5), (1.5, 0.5), (0.5, 1.5))))  # meeting on the edge
        self.assertFalse(validate._overlapping(a, ((1.0, 0.0), (0.0, 1.0), (1.0, 1.0))))  # sharing a whole edge
