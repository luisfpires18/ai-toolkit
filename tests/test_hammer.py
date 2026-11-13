"""End-to-end proof: the example hammer builds reproducibly, passes validation and writes every output."""
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

import bpy

from toolkit.blender import validate

SCRIPT = Path(__file__).resolve().parents[1] / "examples" / "hammer.py"
spec = importlib.util.spec_from_file_location("hammer", SCRIPT)
hammer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hammer)


class Hammer(unittest.TestCase):
    def test_build_is_reproducible(self):
        self.assertEqual(validate.fingerprint(hammer.build()), validate.fingerprint(hammer.build()))

    def test_pipeline_writes_valid_outputs(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            self.assertEqual(hammer.main(["--out", tmp, "--size", "64", "--samples", "4", "--views", "front"]), 0)
            out = Path(tmp)
            result = json.loads((out / "test_hammer.json").read_text())
            self.assertTrue(result["passed"], result["checks"])
            self.assertEqual(result["stats"]["dimensions"], [0.13, 0.0354, 0.338])
            for name in result["files"]:
                self.assertGreater((out / name).stat().st_size, 0, name)
            self.assertEqual(sorted(result["files"]), ["test_hammer.blend", "test_hammer.fbx",
                                                       "test_hammer_detail.png", "test_hammer_front.png"])
            # The .blend reopens with the editable parts (live modifiers) and the provenance.
            bpy.ops.wm.open_mainfile(filepath=str(out / "test_hammer.blend"))
            self.assertIn("BEVEL", [m.type for m in bpy.data.objects["head"].modifiers])
            self.assertIn("test_hammer", bpy.data.objects)
            self.assertEqual(bpy.context.scene["woo_asset_id"], "toolkit_test_hammer")
