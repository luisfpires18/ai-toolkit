"""End-to-end proof for v0.4: the lamp builds, binds, animates, exports and checks itself, reproducibly."""
import importlib.util
import tempfile
import unittest
from pathlib import Path

from mathutils import Vector

from toolkit.blender import anim, manifest, rig, validate

SCRIPT = Path(__file__).resolve().parents[1] / "examples" / "lamp.py"
spec = importlib.util.spec_from_file_location("lamp", SCRIPT)
lamp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lamp)


def snapshot(mesh, arm):
    """What must not change between builds: skeleton, weights, and the deformed mesh at three frames per clip."""
    poses = {c.name: anim.deformed(mesh, arm, c, (int(c.frame_start), 12, int(c.frame_end))) for c in anim.clips(arm)}
    return (rig.skeleton(arm), [{k: round(w, 6) for k, w in v.items()} for v in rig.weights(mesh)],
            {k: [[tuple(round(c, 6) for c in p) for p in f] for f in frames] for k, frames in poses.items()})


class Lamp(unittest.TestCase):
    def test_build_is_reproducible(self):
        first = snapshot(*lamp.build())
        self.assertEqual(snapshot(*lamp.build()), first)

    def test_rig_passes_before_export(self):
        mesh, arm = lamp.build()
        report = validate.rig_report(arm, [mesh], max_bones=lamp.MAX_BONES, max_influences=2)
        self.assertTrue(validate.passed(report), report)
        self.assertEqual([c.name for c in anim.clips(arm)], ["idle", "reach"])

    def test_every_clip_moves_the_mesh(self):
        mesh, arm = lamp.build()
        rest = anim.deformed(mesh, arm, None, [1])[0]
        for c in anim.clips(arm):
            middle = (int(c.frame_start) + int(c.frame_end)) // 2
            posed = anim.deformed(mesh, arm, c, [middle, int(c.frame_end)])
            for frame in posed[:1] if c.get("woo_loop") else posed:
                moved = max((Vector(a) - Vector(b)).length for a, b in zip(rest, frame))
                self.assertGreater(moved, 0.01, c.name)

    def test_the_pipeline_passes_and_records_itself(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            self.assertEqual(lamp.main(["--out", tmp, "--size", "96", "--samples", "2"]), 0)
            out = Path(tmp)
            record = manifest.read(out / "test_lamp.json")
            self.assertTrue(record["passed"], record["checks"])
            self.assertEqual(validate.manifest_issues(out / "test_lamp.json"), [])
            self.assertEqual(record["rig"]["bones"], 4)
            self.assertEqual([(c["name"], c["frames"], c["loop"]) for c in record["rig"]["clips"]],
                             [("idle", [1, 48], True), ("reach", [1, 36], False)])
            for name in ("test_lamp.fbx", "test_lamp.blend", "test_lamp_rest.png", "test_lamp_idle.png",
                         "test_lamp_reach.png"):
                self.assertTrue((out / name).exists(), name)
