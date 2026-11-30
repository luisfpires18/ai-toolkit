"""Animation contract checks (validate.animation_report) and the animation-check command."""
import importlib.util
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from mathutils import Vector

from asset import anim, export, reset_scene, validate

TOOLKIT = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


rigs = load("rigs_example", TOOLKIT / "examples" / "rigs.py")
cli = load("asset_cli_animation", TOOLKIT / "cli.py")


def moves(arm, bone, name, frames_world, loop=False):
    """A clip that moves one bone through (frame, world offset) keys, every other bone at rest."""
    to_local = arm.data.bones[bone].matrix_local.to_3x3().inverted()
    keys = {bone: [(f, {"location": tuple(to_local @ Vector(w))}) for f, w in frames_world]}
    return anim.clip(arm, name, keys, loop=loop, interpolation="LINEAR")


class AnimationChecksTest(unittest.TestCase):
    def setUp(self):
        reset_scene()
        self.arm = rigs.humanoid()

    def issues(self, contract=None):
        """The humanoid issues, optionally with a changed contract (a dict, patched in)."""
        if contract is None:
            return validate.animation_report(self.arm, "humanoid")["issues"]
        with mock.patch.object(validate.animation, "animation_contract", return_value=contract):
            return validate.animation_report(self.arm, "humanoid")["issues"]

    def no_feet(self):
        """The humanoid contract without feet: dragging the hips drags them, and these tests are about the root."""
        return {**validate.animation_contract("humanoid"), "feet": []}

    def test_animation_example_walk_passes_with_its_measurements(self):
        rigs.walk(self.arm)
        report = validate.animation_report(self.arm, "humanoid")
        self.assertEqual(report["issues"], [])
        self.assertEqual(report["clips"]["walk"]["frames"], [1, 25])
        self.assertLess(report["clips"]["walk"]["foot_slide_m"], 0.02)

    def test_animation_missing_required_clip_is_named(self):
        self.assertEqual(self.issues(), ["missing required clip 'walk'"])
        reset_scene()
        self.arm = rigs.quadruped()
        self.assertEqual(validate.animation_report(self.arm, "quadruped")["issues"], ["missing required clip 'walk'"])

    def test_animation_unknown_type_is_refused(self):
        with self.assertRaises(ValueError):
            validate.animation_contract("dragon")

    def test_animation_broken_loop_seam_names_the_clip(self):
        rigs.walk(self.arm)
        moves(self.arm, "Hips", "idle", [(1, (0, 0, 0)), (12, (0, 0, 0.05)), (25, (0, 0, 0.05))], loop=True)
        issues = self.issues()
        self.assertTrue(any(i.startswith("clip idle: loop seam") and "5.0 cm" in i for i in issues), issues)
        self.assertFalse(any("clip walk" in i for i in issues), issues)

    def test_animation_in_place_clip_with_root_travel_fails(self):
        rigs.walk(self.arm)
        moves(self.arm, "Hips", "idle", [(1, (0, 0, 0)), (25, (0, -0.5, 0))])
        self.assertTrue(any(i.startswith("clip idle: in place clip's root moves 0.5") for i in self.issues()))

    def test_animation_root_motion_clip_along_its_axis_passes(self):
        rigs.walk(self.arm)
        moves(self.arm, "Hips", "run", [(1, (0, 0, 0)), (25, (0, -1.0, 0))], loop=True)
        contract = self.no_feet()
        report = validate.animation_report(self.arm, "humanoid")  # real contract: only the dragged feet are wrong
        self.assertFalse([i for i in report["issues"] if "root" in i or "seam" in i], report["issues"])
        self.assertEqual([i for i in self.issues(contract) if "clip run" in i], [])

    def test_animation_root_motion_clip_the_wrong_way_fails(self):
        rigs.walk(self.arm)
        moves(self.arm, "Hips", "run", [(1, (0, 0, 0)), (25, (0, 1.0, 0))], loop=True)
        issues = self.issues(self.no_feet())
        self.assertTrue(any("clip run: root motion clip's root travels -1.000 m along -Y" in i for i in issues), issues)

    def test_animation_sliding_planted_foot_fails_with_the_distance(self):
        rigs.walk(self.arm)
        moves(self.arm, "LeftUpLeg", "idle", [(1, (0, 0, 0)), (13, (0, -0.1, 0)), (25, (0, 0, 0))], loop=True)
        issues = self.issues()
        self.assertTrue(any(i.startswith("clip idle: foot slide, LeftFoot moves") and " cm while planted" in i
                            for i in issues), issues)

    def test_animation_check_command_prints_pass_writes_report_and_one_preview_per_clip(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            reset_scene()
            model = rigs.export_humanoid(tmp / "humanoid.glb")
            out, report = io.StringIO(), tmp / "report.json"
            with redirect_stdout(out):
                code = cli.main(["animation-check", str(model), "--type", "humanoid", "--out", str(tmp / "previews"),
                                 "--report", str(report)])
            self.assertEqual((code, out.getvalue().strip().splitlines()[-1]), (0, "PASS"))
            data = json.loads(report.read_text())
            self.assertTrue(data["passed"])
            self.assertEqual(sorted(data["clips"]), ["walk"])
            self.assertEqual(sorted(p.name for p in (tmp / "previews").glob("*.png")), ["humanoid_walk.png"])
            self.assertGreater(Path(data["previews"]["walk"]).stat().st_size, 1000)

    def test_animation_check_command_fails_on_a_model_without_the_required_clip(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            export.gltf(tmp / "bare.glb", [self.arm])
            out = io.StringIO()
            with redirect_stdout(out):
                code = cli.main(["animation-check", str(tmp / "bare.glb"), "--type", "humanoid", "--report",
                                 str(tmp / "r.json")])
            self.assertEqual(code, 1)
            self.assertIn("FAIL: missing required clip 'walk'", out.getvalue())
            self.assertFalse(list(tmp.glob("*.png")))


if __name__ == "__main__":
    unittest.main()
