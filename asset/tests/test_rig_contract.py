import importlib.util
import unittest
from pathlib import Path

from asset import reset_scene, rig, validate

SCRIPT = Path(__file__).resolve().parents[1] / "examples" / "rigs.py"
spec = importlib.util.spec_from_file_location("rigs_example", SCRIPT)
example = importlib.util.module_from_spec(spec)
spec.loader.exec_module(example)


def edited(bones, name, **fields):
    return [{**b, **fields} if b["name"] == name else b for b in bones]


class Humanoid(unittest.TestCase):
    def setUp(self):
        reset_scene()

    def test_example_passes(self):
        arm = example.humanoid()
        self.assertEqual(validate.rig_contract_issues(arm, "humanoid"), [])
        self.assertEqual(validate.bone_issues(arm), [])
        self.assertEqual(len(arm.data.bones), 24)

    def test_missing_spine_names_the_bone(self):
        # Spine's children hang from Spine01 instead; only the missing bone is reported, not their parents.
        bones = [{**b, "parent": "Spine01", "connect": False} if b["parent"] == "Spine" else b
                 for b in example.humanoid_bones() if b["name"] != "Spine"]
        issues = validate.rig_contract_issues(rig.armature("NoSpine", bones), "humanoid")
        self.assertEqual(issues, ["missing required humanoid bone 'Spine'"])

    def test_wrong_parent(self):
        bones = edited(example.humanoid_bones(), "LeftArm", parent="Spine", connect=False)
        issues = validate.rig_contract_issues(rig.armature("Crooked", bones), "humanoid")
        self.assertEqual(issues, ["bone 'LeftArm' has parent 'Spine', the humanoid contract wants 'LeftShoulder'"])

    def test_rolled_bone(self):
        bones = edited(example.humanoid_bones(), "LeftForeArm", roll=0.3)
        issues = validate.rig_contract_issues(rig.armature("Rolled", bones), "humanoid")
        self.assertEqual(len(issues), 1)
        self.assertIn("'LeftForeArm' has rest roll 0.3000", issues[0])

    def test_extra_bones_pass(self):
        bones = example.humanoid_bones() + [rig.bone("Socket_Back", (0, 0.1, 1.1), (0, 0.2, 1.1), parent="Spine02")]
        self.assertEqual(validate.rig_contract_issues(rig.armature("Extra", bones), "humanoid"), [])


class Quadruped(unittest.TestCase):
    def setUp(self):
        reset_scene()

    def test_example_passes(self):
        arm = example.quadruped()
        self.assertEqual(validate.rig_contract_issues(arm, "quadruped"), [])
        self.assertEqual(validate.bone_issues(arm), [])

    def test_humanoid_fails_quadruped_contract(self):
        issues = validate.rig_contract_issues(example.humanoid(), "quadruped")
        self.assertIn("missing required quadruped bone 'Body'", issues)


class Contracts(unittest.TestCase):
    def test_every_bone_is_mapped_or_marked(self):
        for kind in ("humanoid", "quadruped"):
            contract = validate.rig_contract(kind)
            names = [b["name"] for b in contract["bones"]]
            self.assertEqual(len(names), len(set(names)), kind)
            for b in contract["bones"]:
                self.assertTrue(b["parent"] is None or b["parent"] in names, (kind, b["name"]))
                for engine in ("unity", "godot"):
                    self.assertTrue(b[engine], (kind, b["name"], engine))
                    if b[engine] == "unmapped":
                        self.assertTrue(b.get("why_unmapped") or contract.get("why_unmapped"), (kind, b["name"]))

    def test_humanoid_maps_unity_avatar_bones(self):
        bones = {b["name"]: b for b in validate.rig_contract("humanoid")["bones"]}
        self.assertEqual(len(bones), 24)
        self.assertEqual((bones["Spine02"]["unity"], bones["Spine01"]["unity"], bones["Spine"]["unity"]),
                         ("Spine", "Chest", "UpperChest"))
        self.assertEqual(bones["LeftToeBase"]["godot"], "LeftToes")
        self.assertEqual(bones["head_end"]["unity"], "unmapped")

    def test_unknown_type_raises(self):
        with self.assertRaisesRegex(ValueError, "humanoid"):
            validate.rig_contract("serpent")
