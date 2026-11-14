import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

import bpy

from toolkit.blender import geometry as geo, lod, manifest, reset_scene, validate

SCRIPT = Path(__file__).resolve().parents[1] / "examples" / "hammer.py"
spec = importlib.util.spec_from_file_location("hammer", SCRIPT)
hammer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hammer)

MAX_DEVIATION = 0.002  # metres; the hammer's LOD2 measured 0.69 mm


class Chain(unittest.TestCase):
    def setUp(self):
        self.source = hammer.build()
        self.lods = lod.lod_chain(self.source)

    def test_names_ratios_materials_and_uvs(self):
        self.assertEqual([o.name for o in self.lods], ["test_hammer_LOD0", "test_hammer_LOD1", "test_hammer_LOD2"])
        counts = [validate.triangle_count(o) for o in self.lods]
        for count, ratio in zip(counts[1:], (0.5, 0.25)):
            self.assertLessEqual(count, counts[0] * ratio * 1.1)
        for obj in self.lods[1:]:
            self.assertEqual([s.material.name for s in obj.material_slots],
                             [s.material.name for s in self.lods[0].material_slots])
            self.assertEqual(validate.uv_issues(obj), [])
            self.assertTrue(all(len(p.vertices) == 3 for p in obj.data.polygons))

    def test_chain_is_clean(self):
        self.assertEqual(validate.lod_issues(self.lods, MAX_DEVIATION), [])

    def test_chain_is_reproducible(self):
        first = [validate.fingerprint(o) for o in self.lods]
        again = lod.lod_chain(hammer.build())
        self.assertEqual([validate.fingerprint(o) for o in again], first)

    def test_lod0_is_the_source_unchanged(self):
        self.assertIs(self.lods[0], self.source)
        facts = lambda o: (sorted(o.keys()), len(o.modifiers), validate.fingerprint(o))  # noqa: E731
        after = facts(self.source)
        self.assertEqual(after, facts(hammer.build()), "only the name changes")

    def test_measures(self):
        copy = self.lods[0].copy()
        copy.data = self.lods[0].data.copy()
        bpy.context.scene.collection.objects.link(copy)
        self.assertLess(lod.deviation(self.lods[0], copy), 1e-5)  # BVH nearest-point precision
        self.assertAlmostEqual(lod.normal_deviation(self.lods[0], copy), 0.0, 3)
        copy.location.z = 0.01
        bpy.context.view_layer.update()
        self.assertAlmostEqual(lod.deviation(self.lods[0], copy), 0.01, 4)


class Rules(unittest.TestCase):
    def setUp(self):
        self.lods = lod.lod_chain(hammer.build())

    def assertReports(self, text, **kwargs):
        issues = validate.lod_issues(self.lods, MAX_DEVIATION, **kwargs)
        self.assertTrue(any(text in i for i in issues), issues)

    def test_too_many_triangles(self):
        self.lods[2][lod.RATIO] = 0.1
        self.assertReports("over 0.1 of LOD0's")

    def test_missing_or_invalid_ratio(self):
        del self.lods[1][lod.RATIO]
        self.lods[2][lod.RATIO] = 1.5
        issues = validate.lod_issues(self.lods, MAX_DEVIATION)
        for name in ("test_hammer_LOD1", "test_hammer_LOD2"):
            self.assertTrue(any(i.startswith(f"{name}: no valid woo_lod_ratio") for i in issues), issues)

    def test_not_lighter_than_the_one_before(self):
        self.lods[2], self.lods[1] = self.lods[1], self.lods[2]
        self.lods[1].name, self.lods[2].name = "swap", "test_hammer_LOD2"
        self.lods[1].name = "test_hammer_LOD1"
        self.assertReports("not fewer than")

    def test_moved_lod(self):
        self.lods[1].location.x = 0.01
        bpy.context.view_layer.update()
        self.assertReports("surface deviates")

    def test_normal_bound(self):
        self.assertReports("normals deviate", max_normal_angle=0.01)

    def test_dropped_material(self):
        self.lods[1].data.materials.pop()
        self.assertReports("material slots")

    def test_unused_material(self):
        for p in self.lods[1].data.polygons:
            p.material_index = 0
        self.assertReports("no face uses")

    def test_removed_uv_layer(self):
        self.lods[1].data.uv_layers.remove(self.lods[1].data.uv_layers[0])
        self.assertReports("UV layers")

    def test_wrong_name(self):
        self.lods[1].name = "hammer_far"
        self.assertReports("should be named test_hammer_LOD1")


class Inputs(unittest.TestCase):
    def setUp(self):
        reset_scene()

    def test_bad_ratios_raise_before_anything_changes(self):
        box = geo.box("box", (1, 1, 1))
        for bad in ((), (0.25, 0.5), (0.5, 0.5), (0,), (1,), (-0.5,), (True,), ("half",)):
            with self.subTest(bad), self.assertRaises(ValueError):
                lod.lod_chain(box, bad)
            self.assertEqual([o.name for o in bpy.data.objects], ["box"])

    def test_screen_heights_halve(self):
        self.assertEqual(lod.screen_heights(3), [0.6, 0.3, 0.15])


class Manifest(unittest.TestCase):
    def test_lod_entry_is_valid_and_checked(self):
        lods = lod.lod_chain(hammer.build())
        entry = manifest.lod_entry(lods)
        self.assertEqual([e["screen_height"] for e in entry], [0.6, 0.3, 0.15])
        self.assertEqual(entry[0]["deviation"], 0.0)
        with self.assertRaises(ValueError):
            manifest.lod_entry(lods, [0.5])
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            path = Path(tmp) / "h.json"
            (Path(tmp) / "h.fbx").write_bytes(b"")
            manifest.write(path, manifest.build("h", {"file": "h.fbx"}, [], lods=entry))
            self.assertEqual(validate.manifest_issues(path), [])
            broken = json.loads(path.read_text())
            broken["lods"][1].update(name="far", screen_height=2)
            broken["lods"][2]["triangles"] = 10 ** 6
            path.write_text(json.dumps(broken))
            issues = validate.manifest_issues(path)
            self.assertTrue(any("not named test_hammer_LOD1" in i for i in issues), issues)
            broken["lods"][1] = {**entry[1], "name": "other_LOD1"}
            path.write_text(json.dumps(broken))
            self.assertTrue(any("not named test_hammer_LOD1" in i for i in validate.manifest_issues(path)))
            broken["lods"][1] = entry[1]
            path.write_text(json.dumps(broken))
            self.assertTrue(any("not lighter" in i for i in validate.manifest_issues(path)))
