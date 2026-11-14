import json
import tempfile
import unittest
from pathlib import Path

import bpy

from toolkit.blender import geometry as geo, manifest, materials as mat, reset_scene, validate


def wavy(name="wavy"):
    """A 4 x 4 grid of quads with uneven heights, so each quad has a shorter and a better-shaped diagonal."""
    verts = [(x * 0.1, y * 0.1, ((x * 7 + y * 3) % 5) * 0.02) for y in range(5) for x in range(5)]
    faces = [(y * 5 + x, y * 5 + x + 1, (y + 1) * 5 + x + 1, (y + 1) * 5 + x) for y in range(4) for x in range(4)]
    return geo.mesh_object(name, verts, faces)


def png(path, width, height):
    image = bpy.data.images.new("t", width, height)
    image.filepath_raw, image.file_format = str(path), "PNG"
    image.save()
    bpy.data.images.remove(image)
    return path


class Triangulation(unittest.TestCase):
    def setUp(self):
        reset_scene()

    def fingerprint(self, **kwargs):
        # one quad whose shorter diagonal (1-3) is not the fixed one (0-2)
        obj = geo.mesh_object("quad", [(0, 0, 0), (2, 0, 0), (2.1, 1, 0), (0, 1, 0)], [(0, 1, 2, 3)])
        geo.triangulate(obj, **kwargs)
        print_ = validate.fingerprint(obj)
        bpy.data.objects.remove(obj)
        return print_

    def test_defaults_are_unchanged_and_methods_are_reproducible(self):
        default = self.fingerprint()
        self.assertEqual(default, self.fingerprint(quad_method="SHORTEST_DIAGONAL", ngon_method="BEAUTY"))
        beauty, fixed = self.fingerprint(quad_method="BEAUTY"), self.fingerprint(quad_method="FIXED")
        self.assertEqual(beauty, self.fingerprint(quad_method="BEAUTY"))
        self.assertNotEqual(default, fixed, "the method changes the result")

    def test_quality(self):
        obj = wavy()
        self.assertEqual(validate.triangle_quality_issues(obj), ["16 polygons are not triangles"])
        geo.triangulate(obj)
        self.assertEqual(validate.triangle_quality_issues(obj), [])
        sliver = geo.mesh_object("sliver", [(0, 0, 0), (1, 0, 0), (0.5, 0.001, 0)], [(0, 1, 2)])
        self.assertEqual(validate.triangle_quality_issues(sliver), ["1 triangles have an angle under 1 degrees"])


class Batching(unittest.TestCase):
    def setUp(self):
        reset_scene()

    def test_batching_cuts_draw_calls_to_the_materials(self):
        steel, leather = mat.pbr("Steel", (0.5, 0.5, 0.5), 1.0), mat.pbr("Leather", (0.3, 0.2, 0.1))
        parts = []
        for i in range(12):
            part = geo.box(f"part{i}", (0.1, 0.1, 0.1), location=(i * 0.2, 0, 0))
            part.data.materials.append(steel)
            part.data.materials.append(leather)
            for p in part.data.polygons:
                p.material_index = p.index % 2
            parts.append(part)
        self.assertEqual(validate.draw_calls(parts), 24)
        joined = geo.batch(parts, "row")
        self.assertEqual(validate.draw_calls([joined]), 2)
        self.assertEqual(validate.triangle_count(joined), sum(validate.triangle_count(p) for p in parts))
        self.assertEqual(len(joined.data.polygons), 12 * 6, "batch does not triangulate")

    def test_an_object_without_materials_costs_one_call(self):
        self.assertEqual(validate.draw_calls([geo.box("plain", (1, 1, 1))]), 1)


class Budgets(unittest.TestCase):
    def setUp(self):
        reset_scene()
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        folder = Path(self.tmp.name)
        self.textures = [(png(folder / "c.png", 64, 32), "base_color"), (png(folder / "n.png", 64, 32), "normal"),
                         (png(folder / "r.png", 64, 32), "roughness")]

    def tearDown(self):
        self.tmp.cleanup()

    def test_texture_memory_formula(self):
        px = 64 * 32
        self.assertEqual(validate.texture_memory(self.textures),
                         {"uncompressed": round(3 * px * 4 * 4 / 3), "compressed": round(px * (1 + 1 + 0.5) * 4 / 3)})
        self.assertEqual(validate.texture_memory([self.textures[1]])["compressed"], round(px * 4 / 3), "BC5")

    def test_report_under_and_over(self):
        box = geo.box("box", (1, 1, 1))
        cost = validate.budget([box], self.textures)
        self.assertEqual((cost["triangles"], cost["draw_calls"]), (12, 1))
        self.assertTrue(validate.passed(validate.budget_report([box], self.textures, 12, 1, 1.0)))
        report = validate.budget_report([box], self.textures, 11, 0, 0.001)
        self.assertEqual(sorted(k for k, v in report.items() if v), ["draw_calls", "texture_memory", "triangles"])
        self.assertEqual(validate.budget_report([box]), {}, "no budget given, nothing checked")

    def test_manifest_budget_entry(self):
        box = geo.box("box", (1, 1, 1))
        path = Path(self.tmp.name) / "box.json"
        (Path(self.tmp.name) / "box.fbx").write_bytes(b"")
        manifest.write(path, manifest.build("box", {"file": "box.fbx"}, [], budget=validate.budget([box],
                                                                                                    self.textures)))
        self.assertEqual(validate.manifest_issues(path), [])
        broken = json.loads(path.read_text())
        broken["budget"].update(triangles=-1, texture_mib_compressed="big")
        path.write_text(json.dumps(broken))
        issues = validate.manifest_issues(path)
        self.assertTrue(any("triangles" in i for i in issues) and any("compressed" in i for i in issues), issues)
        self.assertNotIn("budget", manifest.build("x", {"file": "x"}, []))
