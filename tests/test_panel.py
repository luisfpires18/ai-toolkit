"""End-to-end proof for v0.2: the panel builds, bakes, validates and records itself, reproducibly."""
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

import bpy

from toolkit.blender import __version__, manifest, render, validate

SCRIPT = Path(__file__).resolve().parents[1] / "examples" / "panel.py"
spec = importlib.util.spec_from_file_location("panel", SCRIPT)
panel = importlib.util.module_from_spec(spec)
spec.loader.exec_module(panel)


class Panel(unittest.TestCase):
    def test_the_high_poly_carries_detail_the_low_poly_does_not(self):
        low, high = panel.build()
        self.assertLess(validate.triangle_count(low), validate.triangle_count(high) / 3)
        self.assertEqual(validate.mesh_issues(low), [])
        self.assertEqual(validate.transform_issues(low), [])

    def test_build_is_reproducible(self):
        self.assertEqual(validate.fingerprint(panel.build()[0]), validate.fingerprint(panel.build()[0]))

    def test_the_pipeline_passes_and_records_itself(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            # A quarter of the texture holds a quarter of the density, so the target is stated to match: the
            # asset is never shrunk to fit a target it cannot hold.
            self.assertEqual(panel.main(["--out", tmp, "--size", "256", "--samples", "4", "--density", "256",
                                         "--views", "three_quarter"]), 0)
            out = Path(tmp)
            record = manifest.read(out / "test_panel.json")
            self.assertTrue(record["passed"], record["checks"])
            self.assertEqual(validate.manifest_issues(out / "test_panel.json"), [])
            self.assertEqual(validate.manifest_issues(out / manifest.INDEX), [])
            self.assertEqual(validate.urp_issues(record), [])

            # Every map the asset says it has, on disk and the size it claims.
            self.assertEqual({t["map"] for t in record["textures"]},
                             {"base_color", "normal", "roughness", "metallic", "metallic_smoothness"})
            for texture in record["textures"]:
                self.assertEqual(texture["size"], [256, 256], texture["file"])
                self.assertTrue((out / texture["file"]).exists(), texture["file"])
                self.assertEqual(manifest.digest(out / texture["file"]), texture["sha256"], texture["file"])

            # The two maps URP has no slot for are named, not hidden.
            self.assertEqual(len(record["notes"]["unconsumed_by_urp"]), 2)

            # The renders are a pair from the same camera, and the difference is recorded, not judged.
            self.assertEqual(len(record["renders"]["procedural"]), len(record["renders"]["baked"]))
            self.assertLess(record["renders"]["difference"]["mean"], 0.05)
            for name in record["renders"]["procedural"] + record["renders"]["baked"]:
                self.assertGreater((out / name).stat().st_size, 0, name)

            self.assertEqual(record["provenance"]["toolkit"], __version__)
            self.assertTrue(record["provenance"]["texel_density"]["fits"], record["provenance"]["texel_density"])

            # The .blend reopens on the editable parts, with the export mesh and the high poly kept in the file.
            bpy.ops.wm.open_mainfile(filepath=str(out / "test_panel.blend"))
            self.assertIn("test_panel", bpy.data.objects)
            self.assertIn("test_panel_high", bpy.data.objects)
            self.assertIn("BEVEL", [m.type for m in bpy.data.objects["low_plate"].modifiers])

    def test_an_unattainable_density_stops_the_run(self):
        """The default target needs 768 px; asking for it at 256 px must report, not quietly deliver less."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            self.assertEqual(panel.main(["--out", tmp, "--size", "256", "--samples", "4",
                                         "--views", "three_quarter"]), 1)
            record = manifest.read(Path(tmp) / "test_panel.json")
            self.assertFalse(record["passed"])
            self.assertIn("does not fit", " ".join(record["checks"]["density"]))
            self.assertFalse(record["provenance"]["texel_density"]["fits"])

    def test_a_failing_check_makes_the_run_fail(self):
        """The script's exit code is the gate; a passing manifest cannot be written over a failing report."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            original = panel.SPEC["max_triangles"]
            panel.SPEC["max_triangles"] = 10  # the panel has 216
            try:
                self.assertEqual(panel.main(["--out", tmp, "--size", "128", "--samples", "4", "--density", "128",
                                             "--views", "three_quarter"]), 1)
            finally:
                panel.SPEC["max_triangles"] = original
            record = manifest.read(Path(tmp) / "test_panel.json")
            self.assertFalse(record["passed"])
            self.assertTrue(record["checks"]["triangles"])


class Comparison(unittest.TestCase):
    def test_comparison_views_render_both_materials_from_one_camera(self):
        from toolkit.blender import bake, geometry as geo, materials as mat, reset_scene, uv

        reset_scene()
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            out = Path(tmp)
            plate = geo.box("plate", (0.2, 0.2, 0.02), location=(0, 0, 0.01))
            steel = mat.metal("Steel")
            plate.data.materials.append(steel)
            uv.unwrap(plate, padding=2, size=64)
            maps = bake.bake_maps(plate, ("base_color", "roughness", "metallic"), out_dir=out, size=64, samples=4)

            render.studio(samples=4, resolution=(64, 64))
            result = render.comparison_views(plate, out, "plate", bake.baked_material("Baked", maps),
                                             ("three_quarter",))
            self.assertEqual([p.name for p in result["procedural"]], ["plate_three_quarter.png"])
            self.assertEqual([p.name for p in result["baked"]], ["plate_baked_three_quarter.png"])
            self.assertLess(result["difference"]["mean"], 0.05)
            self.assertEqual([slot.material for slot in plate.material_slots], [steel])  # materials put back
