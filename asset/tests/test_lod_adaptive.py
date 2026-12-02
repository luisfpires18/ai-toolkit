"""Adaptive LOD on a synthetic Great Tree Hall: a noisy trunk welded to thin two-sided leaves in one shell."""
import json
import math
import tempfile
import unittest
from pathlib import Path

import bmesh
import bpy
from mathutils import Matrix, Vector, noise

from asset import geometry as geo, lod, reset_scene, validate

BUILDING = validate.load_contract("building")


def hall(name="hall"):
    """A 4 m trunk (64 x 32 quads, smooth 1 cm noise) with six drooping, rippled leaves 0.5 mm thick and 1.4 m
    long extruded from it: one closed shell, 6172 triangles, the leaves about a third of them."""
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=64, radius1=0.5, radius2=0.5, depth=4.0)
    sides = [e for e in bm.edges if abs(e.verts[0].co.z - e.verts[1].co.z) > 1]
    bmesh.ops.subdivide_edges(bm, edges=sides, cuts=31, use_grid_fill=True)
    width, steps = math.tau * 0.5 / 64, 8
    for k in range(6):
        out = Vector((math.cos(k * math.tau / 6), math.sin(k * math.tau / 6), 0))
        across = Vector((-out.y, out.x, 0))
        region = [f for f in bm.faces if len(f.verts) == 4 and f.normal.dot(out) > 0.99
                  and 1.1 < f.calc_center_median().z < 1.7]
        for step in range(steps):
            made = bmesh.ops.extrude_face_region(bm, geom=region)["geom"]
            verts = sorted((v for v in made if isinstance(v, bmesh.types.BMVert)), key=lambda v: tuple(v.co))
            bmesh.ops.delete(bm, geom=region, context="FACES")
            droop = Vector((0, 0, 0.4 * (2 * step + 1) / steps ** 2))
            bmesh.ops.translate(bm, verts=verts, vec=out * (1.4 / steps) - droop)
            if step == 0:  # squeeze the leaf to 0.5 mm
                middle = sum((v.co for v in verts), Vector()) / len(verts)
                for v in verts:
                    v.co -= across * (across.dot(v.co - middle) * (1 - 0.0005 / width))
            for v in verts:
                v.co += across * 0.003 * (math.sin(v.co.z * 6 + (step + 1) * 0.5) - math.sin(v.co.z * 6 + step * 0.5))
            region = [f for f in made if isinstance(f, bmesh.types.BMFace)]
    # noise_vector adds a random offset that Blender seeds from the clock at startup (seed_set(0) does too), so
    # each process built a different trunk; a non-zero seed fixes it
    noise.seed_set(1)
    for v in bm.verts:
        if v.co.xy.length < 0.52:
            v.co += noise.noise_vector(v.co * 3.0) * 0.01
    bmesh.ops.triangulate(bm, faces=bm.faces)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    # extrude_face_region returns its geometry in no fixed order: sort it here and above, so the build is reproducible
    points = {v: tuple(v.co) for v in bm.verts}
    order = sorted(bm.verts, key=points.get)
    index = {v: i for i, v in enumerate(order)}
    faces = sorted(tuple(index[v] for v in f.verts) for f in bm.faces)
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([points[v] for v in order], [], faces)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    bpy.context.view_layer.update()
    return obj


def max_deviation(obj):
    return BUILDING["lod_max_deviation"] * obj.dimensions.length


class Hall(unittest.TestCase):
    def setUp(self):
        reset_scene()

    def test_lod_adaptive_passes_lod2_at_40_percent_where_uniform_fails(self):
        source = hall()
        self.assertEqual((validate.triangle_count(source), validate.mesh_issues(source), validate.shell_count(source)),
                         (6172, [], 1))
        limit = max_deviation(source)
        uniform = lod.lod_chain(source, (0.7, 0.4))
        issues = validate.lod_issues(uniform, limit, BUILDING["lod_max_normal_angle"])
        self.assertTrue(any(i.startswith("hall_LOD2: normals deviate") for i in issues), issues)
        self.assertGreater(lod.normal_deviation(uniform[0], uniform[2]), 170)  # measured 179.7: leaves folded

        reset_scene()
        lods, report = lod.adaptive_chain(hall(), BUILDING, (0.7, 0.4))
        self.assertEqual([o.name for o in lods], ["hall_LOD0", "hall_LOD1", "hall_LOD2"])
        self.assertEqual(validate.lod_issues(lods, limit, BUILDING["lod_max_normal_angle"]), [])
        last = report[-1]
        self.assertTrue(all(row["met"] for row in report), report)
        self.assertEqual((last["name"], last["ratio"], last["triangles"]), ("hall_LOD2", 0.4, 2468))
        self.assertLess(last["normal_angle"], 10)  # measured 5.5 degrees
        self.assertLess(last["deviation"], 0.03)  # measured 0.023 m of 0.067 allowed
        part, = last["parts"]
        self.assertEqual(part["faces"], 6172)
        self.assertGreater(part["thin_faces"], 1500)  # the leaves' two sides
        self.assertLessEqual(part["lowest_ratio"], part["ratio"])
        self.assertEqual(sorted(o.name for o in bpy.data.objects), ["hall_LOD0", "hall_LOD1", "hall_LOD2"])
        self.assertTrue(all(lod.THIN not in o.vertex_groups for o in lods))

    def test_lod_adaptive_is_reproducible_and_leaves_lod0_alone(self):
        first, _ = lod.adaptive_chain(hall(), BUILDING, (0.4,))
        prints = [validate.fingerprint(o) for o in first]
        reset_scene()
        again, _ = lod.adaptive_chain(hall(), BUILDING, (0.4,))
        self.assertEqual([validate.fingerprint(o) for o in again], prints)
        reset_scene()
        self.assertEqual(validate.fingerprint(hall()), prints[0])

    def test_lod_adaptive_decimates_each_shell_by_its_own_ratio(self):
        source = hall()
        bm = bmesh.new()  # a second shell: a subdivided box, which decimates for free
        bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Translation((3, 0, 0.5)))
        bmesh.ops.subdivide_edges(bm, edges=bm.edges, cuts=7, use_grid_fill=True)
        bmesh.ops.triangulate(bm, faces=bm.faces)
        bm.from_mesh(source.data)
        bm.to_mesh(source.data)
        bm.free()
        self.assertEqual(validate.shell_count(source), 2)
        lods, report = lod.adaptive_chain(source, BUILDING, (0.35,))
        parts = report[0]["parts"]
        self.assertEqual(len(parts), 2)
        box, tree = sorted(parts, key=lambda p: p["faces"])
        self.assertGreater(tree["lowest_ratio"], 0.35)  # the hall needs more than the budget ratio ...
        self.assertEqual(tree["ratio"], tree["lowest_ratio"])
        self.assertLess(box["ratio"], 0.2)  # ... and the box pays for it
        self.assertEqual(validate.shell_count(lods[1]), 2)
        self.assertEqual(validate.mesh_issues(lods[1]), [])
        self.assertTrue(report[0]["met"], report)


class Thin(unittest.TestCase):
    def setUp(self):
        reset_scene()

    def test_lod_thin_faces_are_the_sides_of_a_sheet(self):
        sheet = geo.box("sheet", (1, 1, 0.002))
        cube = geo.box("cube", (1, 1, 1))
        self.assertEqual(len(lod.thin_faces(sheet, 0.01)), 2)  # top and bottom, not the 2 mm rims
        self.assertEqual(lod.thin_faces(cube, 0.01), [])
        self.assertEqual(len(lod.thin_faces(cube, 1.5)), 6)

    def test_lod_adaptive_bad_input_raises_before_anything_changes(self):
        box = geo.box("box", (1, 1, 1))
        for contract, ratios in ((BUILDING, (0.25, 0.5)), ({"lod_thin": 0.01}, (0.5,))):
            with self.subTest(ratios), self.assertRaises(ValueError):
                lod.adaptive_chain(box, contract, ratios)
            self.assertEqual([o.name for o in bpy.data.objects], ["box"])


class Contract(unittest.TestCase):
    def test_lod_targets_live_in_every_class_contract_and_can_be_overridden(self):
        for name in ("prop", "weapon", "character", "building", "environment"):
            contract = validate.load_contract(name)
            for key in ("lod_max_deviation", "lod_max_normal_angle", "lod_thin"):
                self.assertIsInstance(contract[key], (int, float), (name, key))
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            game = Path(tmp) / "game.json"
            game.write_text(json.dumps({"lod_max_deviation": 0.02}))
            self.assertEqual(validate.load_contract("building", game)["lod_max_deviation"], 0.02)


if __name__ == "__main__":
    unittest.main()
