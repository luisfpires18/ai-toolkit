"""Free humanoid auto-rig on synthetic figures: boxes voxel-remeshed into one closed surface, as a generator returns."""
import importlib.util
import unittest
from pathlib import Path

import bmesh
import bpy
from mathutils import Vector

from asset import anim, autorig, geometry as geo, reset_scene, validate

SCRIPT = Path(__file__).resolve().parents[1] / "examples" / "rigs.py"
spec = importlib.util.spec_from_file_location("rigs_example", SCRIPT)
example = importlib.util.module_from_spec(spec)
spec.loader.exec_module(example)

# (centre, size) in metres: a 1.8 m figure in T-pose facing -Y, left on +X; the joints it was built around follow.
T_POSE = [((0, 0, 1.17), (0.34, 0.20, 0.58)), ((0, 0, 1.51), (0.10, 0.10, 0.14)), ((0, -0.01, 1.68), (0.20, 0.22, 0.24))]
for _x in (1, -1):
    T_POSE += [((0.10 * _x, 0, 0.50), (0.12, 0.12, 0.84)), ((0.10 * _x, -0.06, 0.04), (0.11, 0.26, 0.08)),
               ((0.43 * _x, 0, 1.40), (0.56, 0.09, 0.09)), ((0.73 * _x, 0, 1.40), (0.12, 0.10, 0.05))]
JOINTS = {"Lefthip": (0.10, 0, 0.94), "Leftankle": (0.10, 0, 0.09), "Leftshoulder": (0.17, 0, 1.40),
          "Leftwrist": (0.67, 0, 1.40), "Lefthand_tip": (0.79, 0, 1.40), "Leftknee": (0.10, 0, 0.51),
          "neck": (0, 0, 1.46), "head": (0, 0, 1.58), "head_top": (0, 0, 1.80)}
LIMIT = 0.05  # metres: placed joints within this of the joints the figure was built around
WALK_LIMIT = 0.08  # metres: skinned walk vs each vertex carried rigidly by its nearest bone (blending at joints)
# Arms hanging beside the body, joined at the shoulder and welded to the thigh at the wrist: one handle per arm.
FUSED = [b for b in T_POSE if abs(b[0][0]) < 0.3] + [
    b for x in (1, -1) for b in (((0.27 * x, 0, 1.12), (0.08, 0.08, 0.64)), ((0.21 * x, 0, 1.40), (0.16, 0.08, 0.08)),
                                 ((0.19 * x, 0, 0.84), (0.20, 0.06, 0.06)))]


def figure(boxes=T_POSE, name="Figure", voxel=0.02):
    """Boxes joined into one mesh and voxel-remeshed into one closed, genus-0 surface (for a tree of boxes)."""
    verts, faces = [], []
    for centre, size in boxes:
        base = len(verts)
        verts += [tuple(c + s * (k >> i & 1) - s / 2 for i, (c, s) in enumerate(zip(centre, size))) for k in range(8)]
        faces += [tuple(base + i for i in f) for f in ((0, 2, 6, 4), (1, 5, 7, 3), (0, 4, 5, 1), (2, 3, 7, 6),
                                                       (0, 1, 3, 2), (4, 6, 7, 5))]
    obj = geo.mesh_object(name, verts, faces)
    remesh = obj.modifiers.new("Remesh", "REMESH")
    remesh.mode, remesh.voxel_size = "VOXEL", voxel
    geo.apply_modifiers(obj)
    return obj


class Place(unittest.TestCase):
    def setUp(self):
        reset_scene()

    def test_autorig_t_pose_passes_the_contract(self):
        arm = autorig.place(figure())
        self.assertEqual(validate.rig_contract_issues(arm, "humanoid"), [])
        self.assertEqual(validate.bone_issues(arm), [])
        self.assertEqual(len(arm.data.bones), 24)

    def test_autorig_landmarks_land_on_the_built_joints(self):
        marks = autorig.landmarks(figure())
        for name, expected in JOINTS.items():
            for key in (name, name.replace("Left", "Right")):
                want = Vector(expected) * Vector((-1, 1, 1)) if key.startswith("Right") else Vector(expected)
                off = (Vector(marks[key]) - want).length
                self.assertLess(off, LIMIT, f"{key} at {marks[key]} is {off:.3f} m from {tuple(want)}")

    def test_autorig_scaled_and_moved_figure(self):
        scale, shift = 0.6, Vector((0.3, 0.2, 0.1))
        boxes = [(tuple(Vector(c) * scale + shift), tuple(Vector(s) * scale)) for c, s in T_POSE]
        marks = autorig.landmarks(figure(boxes, voxel=0.012))
        for name in ("Leftshoulder", "Rightwrist", "Righthip", "head_top"):
            want = Vector(JOINTS[name.replace("Right", "Left")]) * Vector((-1 if "Right" in name else 1, 1, 1))
            self.assertLess((Vector(marks[name]) - (want * scale + shift)).length, LIMIT * scale, name)

    def test_autorig_toes_point_forward(self):
        marks = autorig.landmarks(figure())
        for side in ("Left", "Right"):
            self.assertLess(marks[f"{side}toe"][1], marks[f"{side}ankle"][1] - 0.1)
            self.assertLess(marks[f"{side}toe"][2], 0.01)

    def test_autorig_refuses_a_box(self):
        with self.assertRaisesRegex(ValueError, "legs"):
            autorig.place(figure([((0, 0, 0.9), (0.4, 0.3, 1.8))]))

    def test_autorig_refuses_arms_down(self):
        boxes = [b for b in T_POSE if abs(b[0][0]) < 0.3] + [((0.25 * x, 0, 1.1), (0.08, 0.08, 0.6)) for x in (1, -1)]
        with self.assertRaisesRegex(ValueError, "T-pose"):
            autorig.place(figure(boxes))

    def test_autorig_refuses_feet_pointing_back(self):
        boxes = [((c[0], 0.06, c[2]) if s[1] > 0.25 else c, s) for c, s in T_POSE]
        with self.assertRaisesRegex(ValueError, "face -Y"):
            autorig.place(figure(boxes))
        self.assertEqual([o.type for o in bpy.data.objects], ["MESH"])


def degenerate(mesh):
    """Collapse every third edge to a point: zero-area faces on which Blender's bone heat finds no solution."""
    bm = bmesh.new()
    bm.from_mesh(mesh.data)
    for edge in list(bm.edges)[::3]:
        a, b = edge.verts
        b.co = a.co.copy()
    bm.to_mesh(mesh.data)
    bm.free()
    return mesh


def walk_error(mesh, arm):
    """Largest distance over the walk's frames between each skinned vertex and the same rest vertex carried rigidly
    by the deform bone nearest to it at rest."""
    from mathutils.geometry import intersect_point_line

    def gap(co, bone):
        point, t = intersect_point_line(co, bone.head_local, bone.tail_local)
        return (co - (bone.head_local if t < 0 else bone.tail_local if t > 1 else point)).length

    rest = [mesh.matrix_world @ v.co for v in mesh.data.vertices]
    deform = [b for b in arm.data.bones if b.use_deform]
    nearest = [min(deform, key=lambda b: gap(co, b)).name for co in rest]
    action = example.walk(arm)
    worst = 0.0
    with anim.solo(arm, action) as scene:
        for frame in anim.frames(action, step=3):
            scene.frame_set(frame)
            moved = mesh.evaluated_get(bpy.context.evaluated_depsgraph_get()).data.vertices
            carry = {b.name: b.matrix @ b.bone.matrix_local.inverted() for b in arm.pose.bones}
            worst = max(worst, max((mesh.matrix_world @ v.co - carry[n] @ co).length
                                   for v, co, n in zip(moved, rest, nearest)))
    return worst


class Weigh(unittest.TestCase):
    def setUp(self):
        reset_scene()

    def assertUntouched(self, mesh):
        self.assertEqual((list(mesh.vertex_groups), list(mesh.modifiers), mesh.parent), ([], [], None))

    def test_autorig_heat_weights_every_vertex_and_walks(self):
        mesh = figure()
        arm = autorig.place(mesh)
        report = autorig.weigh(mesh, arm)
        self.assertEqual((report["status"], report["method"], report["heat_unweighted"]), ("PASS", "heat", 0))
        self.assertEqual(autorig.unweighted(mesh, arm), [])
        self.assertEqual(validate.skin_issues(mesh, arm), [])
        error = walk_error(mesh, arm)
        print(f"walk: worst vertex {error:.4f} m from its nearest bone's rigid motion")
        self.assertLess(error, WALK_LIMIT)

    def test_autorig_fused_stance_fails_preflight(self):
        arm = autorig.place(figure())
        mesh = figure(FUSED, name="Fused")
        report = autorig.weigh(mesh, arm)
        self.assertEqual((report["status"], report["method"]), ("FAIL", None))
        self.assertIn("preflight: fused surface", report["reason"])
        self.assertUntouched(mesh)

    def test_autorig_falls_back_to_the_donor(self):
        donor = figure(name="Donor")
        arm = autorig.place(donor)
        self.assertEqual(autorig.weigh(donor, arm)["status"], "PASS")
        mesh = degenerate(figure(name="Degenerate"))
        report = autorig.weigh(mesh, arm, donor=donor)
        self.assertEqual((report["status"], report["method"]), ("PASS", "donor"))
        self.assertEqual((report["heat_unweighted"], report["donor_unweighted"]), (report["vertices"], 0))
        self.assertEqual(validate.skin_issues(mesh, arm), [])

    def test_autorig_fails_without_a_donor_and_leaves_the_mesh(self):
        mesh = degenerate(figure())
        arm = autorig.place(figure(name="Clean"))
        report = autorig.weigh(mesh, arm)
        self.assertEqual(report["status"], "FAIL")
        self.assertIn(f"left {report['vertices']} of {report['vertices']} vertices unweighted", report["reason"])
        self.assertUntouched(mesh)


if __name__ == "__main__":
    unittest.main()
