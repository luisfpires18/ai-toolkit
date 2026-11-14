import math
import unittest

import bpy

from toolkit.blender import reset_scene, rig, validate

POINTS = [(0, 0, 0), (0, 0, 0.1), (0, 0, 0.3), (0, 0, 0.5)]


def column():
    """Three bones up +Z: base, middle, top."""
    return rig.armature("Rig", rig.chain(["base", "middle", "top"], POINTS))


def two_armed():
    """A centre bone with a .L arm of two bones, mirrored to .R."""
    bones = [rig.bone("spine", (0, 0, 0), (0, 0, 0.4)),
             *rig.chain(["arm.L", "hand.L"], [(0.05, 0, 0.35), (0.25, 0, 0.35), (0.35, 0, 0.35)], parent="spine")]
    return rig.armature("Twins", rig.mirror(bones))


class Skeleton(unittest.TestCase):
    def setUp(self):
        reset_scene()

    def assertVector(self, got, want, places=6):
        for g, w in zip(got, want):
            self.assertAlmostEqual(g, w, places)

    def test_bones_come_back_as_given(self):
        arm = rig.armature("Rig", [
            rig.bone("root", (0, 0, 0), (0, 0, 0.2), roll=0.3),
            rig.bone("tip", (0, 0, 0.2), (0, 0.1, 0.4), parent="root", connect=True),
            rig.bone("ctrl", (0, 0.2, 0), (0, 0.2, 0.1), parent="root", deform=False),
        ])
        bones = arm.data.bones
        self.assertEqual([b.name for b in bones], ["root", "tip", "ctrl"])
        self.assertVector(bones["tip"].head_local, (0, 0, 0.2))
        self.assertVector(bones["tip"].tail_local, (0, 0.1, 0.4))
        self.assertEqual(bones["tip"].parent.name, "root")
        self.assertTrue(bones["tip"].use_connect)
        self.assertFalse(bones["ctrl"].use_deform)
        self.assertAlmostEqual(rig.skeleton(arm)[0][4], 0.3, 5)

    def test_malformed_input_raises(self):
        cases = {
            "duplicate": [rig.bone("a", (0, 0, 0), (0, 0, 1)), rig.bone("a", (0, 0, 1), (0, 0, 2))],
            "unknown parent": [rig.bone("a", (0, 0, 0), (0, 0, 1), parent="ghost")],
            "later parent": [rig.bone("b", (0, 0, 1), (0, 0, 2), parent="a"), rig.bone("a", (0, 0, 0), (0, 0, 1))],
            "zero length": [rig.bone("a", (0, 0, 0), (0, 0, 0))],
            "disconnected": [rig.bone("a", (0, 0, 0), (0, 0, 1)),
                             rig.bone("b", (0, 0, 1.5), (0, 0, 2), parent="a", connect=True)],
            "unknown key": [{**rig.bone("a", (0, 0, 0), (0, 0, 1)), "colour": "red"}],
        }
        for case, bones in cases.items():
            with self.subTest(case), self.assertRaises(ValueError):
                rig.armature("Bad", bones)
        self.assertEqual([o for o in bpy.data.objects], [], "a refused armature leaves nothing behind")

    def test_chain_connects_each_bone_to_the_one_before(self):
        bones = rig.chain(["a", "b", "c"], POINTS, parent="root")
        self.assertEqual([(b["parent"], b["connect"]) for b in bones], [("root", False), ("a", True), ("b", True)])
        with self.assertRaises(ValueError):
            rig.chain(["a", "b"], POINTS)

    def test_mirror_adds_mirrored_twins(self):
        arm = two_armed()
        bones = arm.data.bones
        self.assertEqual(sorted(b.name for b in bones), ["arm.L", "arm.R", "hand.L", "hand.R", "spine"])
        self.assertVector(bones["hand.R"].tail_local, (-0.35, 0, 0.35))
        self.assertEqual(bones["hand.R"].parent.name, "arm.R")
        self.assertEqual(bones["arm.R"].parent.name, "spine")
        self.assertEqual(validate.bone_issues(arm), [])

    def test_organize_puts_bones_in_collections(self):
        arm = column()
        rig.organize(arm, {"Deform": ["base", "middle", "top"], "Tips": ["top"]})
        self.assertEqual([b.name for b in arm.data.collections["Tips"].bones], ["top"])
        self.assertEqual(len(arm.data.collections["Deform"].bones), 3)
        with self.assertRaises(ValueError):
            rig.organize(arm, {"Ghosts": ["ghost"]})
        self.assertNotIn("Ghosts", arm.data.collections)

    def test_bone_dict_collection_is_applied(self):
        arm = rig.armature("Rig", [rig.bone("a", (0, 0, 0), (0, 0, 1), collection="Body")])
        self.assertEqual([b.name for b in arm.data.collections["Body"].bones], ["a"])

    def test_skeleton_is_reproducible(self):
        first = rig.skeleton(column())
        reset_scene()
        self.assertEqual(rig.skeleton(column()), first)


class BoneIssues(unittest.TestCase):
    def setUp(self):
        reset_scene()

    def issues(self, bones, **kwargs):
        return validate.bone_issues(rig.armature("Rig", bones), **kwargs)

    def test_clean_rig_passes(self):
        self.assertEqual(validate.bone_issues(column()), [])

    def test_each_rule(self):
        a = rig.bone("a", (0, 0, 0), (0, 0, 1))
        cases = {
            "root bones": [a, rig.bone("b", (1, 0, 0), (1, 0, 1))],
            "names with spaces": [rig.bone("a b", (0, 0, 0), (0, 0, 1))],
            "no .R twin": [a, rig.bone("x.L", (1, 0, 0), (1, 0, 1), parent="a")],
            "not the mirror": [a, rig.bone("x.L", (1, 0, 0), (1, 0, 1), parent="a"),
                               rig.bone("x.R", (-0.5, 0, 0), (-1, 0, 1), parent="a")],
            "non-deform parents": [rig.bone("a", (0, 0, 0), (0, 0, 1), deform=False),
                                   rig.bone("b", (0, 0, 1), (0, 0, 2), parent="a")],
            "no deform bones": [rig.bone("a", (0, 0, 0), (0, 0, 1), deform=False)],
        }
        for expected, bones in cases.items():
            with self.subTest(expected):
                reset_scene()
                self.assertTrue(any(expected in i for i in self.issues(bones)), self.issues(bones))

    def test_budgets(self):
        arm = column()
        self.assertTrue(any("over the budget of 2" in i for i in validate.bone_issues(arm, max_bones=2)))
        self.assertTrue(any("3 bones deep" in i for i in validate.bone_issues(arm, max_depth=2)))
        self.assertEqual(validate.bone_issues(arm, max_bones=3, max_depth=3), [])

    def test_unapplied_armature_transform(self):
        arm = column()
        arm.rotation_euler.z = math.radians(30)
        self.assertTrue(any(i.startswith("armature unapplied rotation") for i in validate.bone_issues(arm)))

    def test_not_an_armature(self):
        mesh = bpy.data.objects.new("Empty", None)
        self.assertEqual(validate.bone_issues(mesh), ["Empty is a EMPTY, not an armature"])
