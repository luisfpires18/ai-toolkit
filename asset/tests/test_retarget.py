import importlib.util
import json
import unittest
from math import cos, radians, sin
from pathlib import Path

from mathutils import Vector

from asset import anim, reset_scene, rig, validate

SCRIPT = Path(__file__).resolve().parents[1] / "examples" / "rigs.py"
MESHY_BONES = Path(__file__).resolve().parent / "fixtures" / "providers" / "meshy" / "meshyrig_bones.json"
spec = importlib.util.spec_from_file_location("rigs_example", SCRIPT)
example = importlib.util.module_from_spec(spec)
spec.loader.exec_module(example)

SCALE = 1.2
ARM_BONES = ("Arm", "ForeArm", "Hand")


def reposed_copy(name, scale=SCALE, drop_degrees=40):
    """The humanoid with every bone length times scale and both arms lowered drop_degrees about the shoulder."""
    out, bones = [], example.humanoid_bones()
    heads = {b["name"]: Vector(b["head"]) * scale for b in bones}
    for b in bones:
        head, tail = Vector(b["head"]) * scale, Vector(b["tail"]) * scale
        side = next((s for s in ("Left", "Right") if b["name"] in [s + n for n in ARM_BONES]), None)
        if side:
            pivot = heads[side + "Arm"]
            sign = 1 if side == "Left" else -1
            a = -radians(drop_degrees) * sign

            def turn(v):
                d = v - pivot
                return pivot + Vector((d.x * cos(a) - d.z * sin(a), d.y, d.x * sin(a) + d.z * cos(a)))
            head, tail = turn(head), turn(tail)
        out.append({**b, "head": tuple(head), "tail": tuple(tail)})
    return rig.armature(name, out)


class Retarget(unittest.TestCase):
    def setUp(self):
        reset_scene()
        self.source = example.humanoid("Source")
        self.walk = example.walk(self.source)
        self.target = reposed_copy("Target")
        self.map = anim.contract_bone_map(self.source, "humanoid")

    def run_retarget(self, bone_map=None):
        result = anim.retarget(self.source, self.target, bone_map or self.map)
        return result, result["clips"][0]

    def test_foot_contact_stays_within_1cm_of_the_scaled_source(self):
        _, moved = self.run_retarget()
        worst = 0.0
        for frame in anim.frames(self.walk):
            want, got = anim.pose_at(self.source, self.walk, frame), anim.pose_at(self.target, moved, frame)
            for bone, end in (("LeftFoot", 0), ("RightFoot", 0), ("LeftToeBase", 1), ("RightToeBase", 1)):
                worst = max(worst, (Vector(want[bone][end]) * SCALE - Vector(got[bone][end])).length)
        print(f"retarget: worst foot error {worst * 1000:.4f} mm over {len(anim.frames(self.walk))} frames")
        self.assertLess(worst, 0.01)
        lifted = [anim.pose_at(self.source, self.walk, f)["LeftFoot"][0][2] for f in anim.frames(self.walk)]
        self.assertGreater(max(lifted) - min(lifted), 0.02)  # the walk really lifts the feet

    def test_frame_range_loop_flag_and_checks_are_kept(self):
        _, moved = self.run_retarget()
        self.assertEqual(tuple(moved.frame_range), tuple(self.walk.frame_range))
        self.assertTrue(moved.get("woo_loop"))
        self.assertEqual(validate.clip_issues(self.target, moved), [])
        self.assertEqual(moved.name, "walk@Target")

    def test_one_shot_stays_one_shot(self):
        reset_scene()
        source = example.humanoid("Source")
        example.walk(source, loop=False)
        target = reposed_copy("Target")
        moved = anim.retarget(source, target, anim.contract_bone_map(source, "humanoid"))["clips"][0]
        self.assertFalse(moved.get("woo_loop"))

    def test_unmapped_bones_are_listed(self):
        partial = {s: t for s, t in self.map.items() if s not in ("LeftHand", "headfront")}
        result, _ = self.run_retarget(partial)
        self.assertEqual(result["unmapped_source"], ["LeftHand", "headfront"])
        self.assertEqual(result["unmapped_target"], ["LeftHand", "headfront"])

    def test_extra_source_bone_is_reported(self):
        reset_scene()
        bones = [*example.humanoid_bones(), rig.bone("Tail", (0, 0.1, 0.9), (0, 0.4, 0.8), parent="Hips")]
        source = rig.armature("Source", bones)
        example.walk(source)
        target = reposed_copy("Target")
        result = anim.retarget(source, target, anim.contract_bone_map(source, "humanoid"))
        self.assertEqual(result["unmapped_source"], ["Tail"])
        self.assertEqual(result["unmapped_target"], [])

    def test_arms_follow_the_source_swing_from_their_own_rest_pose(self):
        _, moved = self.run_retarget()

        def swing(arm, action, bone):
            rest, posed = (Vector(p[1]) - Vector(p[0]) for p in (anim.pose_at(arm, None, 1)[bone],
                                                                 anim.pose_at(arm, action, 4)[bone]))
            return rest.angle(posed)
        self.assertGreater(swing(self.source, self.walk, "LeftArm"), 0.05)
        self.assertAlmostEqual(swing(self.target, moved, "LeftArm"), swing(self.source, self.walk, "LeftArm"), 2)

    def test_bad_maps_raise_before_changing_anything(self):
        before = len(anim.clips(self.target))
        with self.assertRaises(ValueError):
            anim.retarget(self.source, self.target, {**self.map, "Nope": "Hips"})
        with self.assertRaises(ValueError):
            anim.retarget(self.source, self.target, {"Hips": "Hips", "Spine": "Hips"})
        self.assertEqual(len(anim.clips(self.target)), before)


class MeshyRig(unittest.TestCase):
    """A skeleton with the recorded Meshy auto-rig names and parents (no provider file is shipped)."""

    def test_meshy_rig_clip_retargets_onto_the_humanoid_and_passes_the_animation_checks(self):
        reset_scene()
        recorded = json.loads(MESHY_BONES.read_text(encoding="utf-8"))
        self.assertEqual(recorded["count"], len(recorded["bones"]))
        to_contract = {b["meshy"]: b["name"] for b in validate.rig_contract("humanoid")["bones"]}
        self.assertEqual(sorted(to_contract), sorted(b["name"] for b in recorded["bones"]))  # every bone mapped
        shape = {b["name"]: b for b in example.humanoid_bones()}
        source = rig.armature("MeshySource", [{**shape[to_contract[b["name"]]], "name": b["name"],
                                                "parent": b["parent"]} for b in recorded["bones"]])
        walk = example.walk(source)
        bone_map = anim.contract_bone_map(source, "humanoid", "meshy")
        self.assertEqual(len(bone_map), 24)
        target = example.humanoid("Target")
        result = anim.retarget(source, target, bone_map)
        walk.name, result["clips"][0].name = "meshy walk", "walk"  # the contract checks the clip named walk
        self.assertEqual((result["unmapped_source"], result["unmapped_target"]), ([], []))
        self.assertEqual(tuple(result["clips"][0].frame_range), tuple(walk.frame_range))
        report = validate.animation_report(target, "humanoid")
        self.assertEqual(report["issues"], [])
        self.assertLess(report["clips"]["walk"]["foot_slide_m"], 0.02)

    def test_meshy_rig_map_needs_provider_names(self):
        reset_scene()
        with self.assertRaises(ValueError):
            anim.contract_bone_map(example.humanoid(), "humanoid", "tripo")
