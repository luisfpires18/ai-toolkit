"""End-to-end proof for v0.5: the hammer's LOD chain passes, is recorded and leaves the hammer as it was."""
import importlib.util
import tempfile
import unittest
from pathlib import Path

from toolkit.blender import manifest, validate

SCRIPT = Path(__file__).resolve().parents[1] / "examples" / "hammer_lods.py"
spec = importlib.util.spec_from_file_location("hammer_lods", SCRIPT)
hammer_lods = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hammer_lods)
HAMMER = "f415c0b3ce590e9b3ed13db7c58ac310fd8a2406e0b2f9da6dd8e5d085451632"  # v0.1.0, as in tests/test_bracket.py


class HammerLods(unittest.TestCase):
    def test_lod0_is_the_hammer(self):
        self.assertEqual(validate.fingerprint(hammer_lods.build()[0]), HAMMER)

    def test_the_pipeline_passes_and_records_itself(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            self.assertEqual(hammer_lods.main(["--out", tmp, "--size", "96", "--samples", "2"]), 0)
            out = Path(tmp)
            record = manifest.read(out / "test_hammer_lods.json")
            self.assertTrue(record["passed"], record["checks"])
            self.assertEqual(validate.manifest_issues(out / "test_hammer_lods.json"), [])
            self.assertEqual([e["name"] for e in record["lods"]],
                             ["test_hammer_LOD0", "test_hammer_LOD1", "test_hammer_LOD2"])
            self.assertEqual((record["budget"]["triangles"], record["budget"]["draw_calls"]), (2772, 3))
            fbx = (out / "test_hammer_lods.fbx").read_bytes()
            for name in ("test_hammer_LOD0", "test_hammer_LOD1", "test_hammer_LOD2"):
                self.assertIn(name.encode(), fbx)
                self.assertTrue((out / f"{name}.png").exists())
