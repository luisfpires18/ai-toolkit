import unittest

from toolkit.blender import geometry as geo, reset_scene, rig, validate

POINTS = [(0, 0, 0), (0, 0, 0.1), (0, 0, 0.3), (0, 0, 0.5)]


def scene():
    """A square column 0.5 m tall in rings every 2.5 cm, and three bones up its middle."""
    arm = rig.armature("Rig", rig.chain(["base", "middle", "top"], POINTS))
    mesh = geo.loft("Column", [(i * 0.025, geo.rect(0.03, 0.03)) for i in range(21)])
    return mesh, arm


def by_height(co):
    """Rigid weights with a 2 cm blend at each joint."""
    if co.z < 0.09:
        return {"base": 1.0}
    if co.z < 0.11:
        return {"base": 0.5, "middle": 0.5}
    if co.z < 0.29:
        return {"middle": 1.0}
    if co.z < 0.31:
        return {"middle": 0.5, "top": 0.5}
    return {"top": 1.0}


class Bind(unittest.TestCase):
    def setUp(self):
        reset_scene()

    def assertClean(self, mesh, arm, max_influences=4):
        for v in rig.weights(mesh):
            self.assertTrue(v)
            self.assertAlmostEqual(sum(v.values()), 1.0, 6)
            self.assertLessEqual(len(v), max_influences)
        self.assertEqual(validate.skin_issues(mesh, arm, max_influences=max_influences), [])

    def test_automatic_weights_are_clean(self):
        mesh, arm = scene()
        rig.bind(mesh, arm)
        self.assertClean(mesh, arm)
        self.assertEqual(mesh.parent, arm)

    def test_influences_are_limited(self):
        mesh, arm = scene()
        rig.bind(mesh, arm, max_influences=1)
        self.assertClean(mesh, arm, max_influences=1)

    def test_scripted_weights_land_where_asked(self):
        mesh, arm = scene()
        rig.bind(mesh, arm, weights=by_height)
        self.assertClean(mesh, arm)
        for v, w in zip(mesh.data.vertices, rig.weights(mesh)):
            want = by_height(v.co)
            self.assertEqual(set(w), set(want))
            for name in want:
                self.assertAlmostEqual(w[name], want[name], 6)

    def test_scripted_weights_refuse_a_bone_that_is_not_deform(self):
        mesh, arm = scene()
        with self.assertRaises(ValueError):
            rig.bind(mesh, arm, weights=lambda co: {"ghost": 1.0} if co.z > 0.25 else {"base": 1.0})
        self.assertEqual((mesh.parent, len(mesh.modifiers), len(mesh.vertex_groups)), (None, 0, 0))

    def test_an_unweighted_vertex_raises(self):
        mesh, arm = scene()
        with self.assertRaises(RuntimeError):
            rig.bind(mesh, arm, weights=lambda co: {"base": 1.0} if co.z < 0.25 else {})
        self.assertEqual((mesh.parent, len(mesh.modifiers), len(mesh.vertex_groups)), (None, 0, 0))

    def test_a_failed_bind_keeps_the_groups_the_mesh_already_had(self):
        mesh, arm = scene()
        mask = mesh.vertex_groups.new(name="base")
        mask.add([0, 1], 0.25, "REPLACE")
        with self.assertRaises(RuntimeError):
            rig.bind(mesh, arm, weights=lambda co: {"base": 1.0} if co.z < 0.25 else {})
        self.assertEqual([g.name for g in mesh.vertex_groups], ["base"])
        self.assertEqual([w for w in rig.weights(mesh) if w], [{"base": 0.25}, {"base": 0.25}])
        self.assertEqual((mesh.parent, len(mesh.modifiers)), (None, 0))

    def test_invalid_influence_count_refuses_before_changing_the_mesh(self):
        mesh, arm = scene()
        for bad in (0, -1, 2.5, True, None):
            with self.subTest(bad), self.assertRaises(ValueError):
                rig.bind(mesh, arm, max_influences=bad)
            self.assertEqual((mesh.parent, len(mesh.modifiers), len(mesh.vertex_groups)), (None, 0, 0))

    def test_binding_twice_refuses(self):
        mesh, arm = scene()
        rig.bind(mesh, arm)
        with self.assertRaises(ValueError):
            rig.bind(mesh, arm)

    def test_binding_is_reproducible(self):
        mesh, arm = scene()
        first = rig.weights(rig.bind(mesh, arm))
        reset_scene()
        mesh, arm = scene()
        self.assertEqual(rig.weights(rig.bind(mesh, arm)), first)


class SkinIssues(unittest.TestCase):
    def setUp(self):
        reset_scene()
        self.mesh, self.arm = scene()
        rig.bind(self.mesh, self.arm, weights=by_height)

    def assertReports(self, text, **kwargs):
        issues = validate.skin_issues(self.mesh, self.arm, **kwargs)
        self.assertTrue(any(text in i for i in issues), issues)

    def test_clean_passes(self):
        self.assertEqual(validate.skin_issues(self.mesh, self.arm), [])

    def test_no_modifier(self):
        self.mesh.modifiers.clear()
        self.assertReports("no Armature modifier")

    def test_two_modifiers(self):
        self.mesh.modifiers.new("Again", "ARMATURE").object = self.arm
        self.assertReports("2 Armature modifiers")

    def test_wrong_target(self):
        other = rig.armature("Other", [rig.bone("x", (0, 0, 0), (0, 0, 1))])
        self.mesh.modifiers["Armature"].object = other
        self.assertReports("targets Other")

    def test_no_parent(self):
        self.mesh.parent = None
        self.assertReports("not parented")

    def test_unweighted_vertex(self):
        for g in self.mesh.vertex_groups:
            g.remove([0])
        self.assertReports("1 vertices with no weight")

    def test_sum_not_one(self):
        self.mesh.vertex_groups["base"].add([0], 0.7, "REPLACE")  # weights clamp to 1, so a short sum
        self.assertReports("do not sum to 1")

    def test_too_many_influences(self):
        self.mesh.vertex_groups["middle"].add([0], 0.25, "REPLACE")
        self.mesh.vertex_groups["top"].add([0], 0.25, "REPLACE")
        self.mesh.vertex_groups["base"].add([0], 0.5, "REPLACE")
        self.assertReports("on more than 2 bones", max_influences=2)

    def test_group_for_a_missing_bone(self):
        self.mesh.vertex_groups.new(name="ghost")
        self.assertReports("named after no bone: ['ghost']")

    def test_group_for_a_non_deform_bone(self):
        self.arm.data.bones["top"].use_deform = False
        self.assertReports("non-deform bones: ['top']")

    def test_idle_deform_bone(self):
        self.mesh.vertex_groups.remove(self.mesh.vertex_groups["top"])
        self.mesh.vertex_groups["middle"].add([v.index for v in self.mesh.data.vertices if v.co.z >= 0.29], 1.0,
                                              "REPLACE")
        self.assertReports("move no vertex: ['top']")
