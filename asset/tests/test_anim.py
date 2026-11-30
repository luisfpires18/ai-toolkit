import json
import struct
import tempfile
import unittest
from pathlib import Path

import bpy

from asset import anim, export, geometry as geo, manifest, reset_scene, rig, validate

POINTS = [(0, 0, 0), (0, 0, 0.1), (0, 0, 0.3), (0, 0, 0.5)]

# The static preset as v0.3.0 shipped it: rig support must not change what static assets export.
FBX_SETTINGS_V030 = dict(
    use_selection=True, object_types={"MESH"}, use_mesh_modifiers=True, use_triangles=True,
    apply_unit_scale=True, apply_scale_options="FBX_SCALE_ALL", axis_forward="-Z", axis_up="Y",
    bake_space_transform=True, mesh_smooth_type="FACE", use_tspace=False, use_custom_props=True,
    add_leaf_bones=False, bake_anim=False, path_mode="STRIP", embed_textures=False,
)


def by_height(co):
    if co.z < 0.1:
        return {"base": 1.0}
    if co.z < 0.3:
        return {"middle": 1.0} if co.z > 0.11 else {"base": 0.5, "middle": 0.5}
    return {"top": 1.0} if co.z > 0.31 else {"middle": 0.5, "top": 0.5}


def scene():
    """A column bound to three bones, with a looping bend and a one-way lift."""
    arm = rig.armature("Rig", rig.chain(["base", "middle", "top"], POINTS))
    mesh = geo.loft("Column", [(i * 0.025, geo.rect(0.03, 0.03)) for i in range(21)])
    rig.bind(mesh, arm, weights=by_height)
    bend = anim.clip(arm, "bend", {"middle": [(1, {"rotation": (0, 0, 0)}), (10, {"rotation": (0.6, 0, 0)}),
                                              (20, {"rotation": (0, 0, 0)})]}, loop=True)
    lift = anim.clip(arm, "lift", {"base": [(1, {"location": (0, 0, 0)}), (12, {"location": (0, 0.05, 0)})],
                                   "top": [(1, {"rotation": (0, 0, 0)}), (12, {"rotation": (0, 0.8, 0)})]})
    return mesh, arm, bend, lift


def moved(first, second):
    return max(abs(a - b) for bone in first for p, q in zip(first[bone], second[bone]) for a, b in zip(p, q))


class Clips(unittest.TestCase):
    def setUp(self):
        reset_scene()
        self.mesh, self.arm, self.bend, self.lift = scene()

    def test_clip_keys_through_the_layered_api_on_its_own_track(self):
        self.assertTrue(self.bend.is_action_layered)
        paths = {(f.data_path, len(f.keyframe_points)) for f in anim.fcurves(self.bend)}
        self.assertEqual(paths, {('pose.bones["middle"].rotation_quaternion', 3)})
        self.assertEqual(tuple(self.bend.frame_range), (1.0, 20.0))
        self.assertEqual([t.name for t in self.arm.animation_data.nla_tracks], ["bend", "lift"])
        self.assertEqual(anim.clips(self.arm), [self.bend, self.lift])
        self.assertIsNone(self.arm.animation_data.action)
        self.assertTrue(self.bend["woo_loop"] and self.bend.use_cyclic)

    def test_clips_do_not_affect_each_other(self):
        rest = anim.pose_at(self.arm, None, 1)
        bent = anim.pose_at(self.arm, self.bend, 10)
        self.assertGreater(moved(rest, bent), 0.05)
        self.assertLess(moved({"base": bent["base"]}, {"base": rest["base"]}), 1e-6, "bend leaves base still")
        lifted = anim.pose_at(self.arm, self.lift, 12)
        direction = [[t - h for h, t in zip(*pose["middle"])] for pose in (rest, lifted)]
        self.assertLess(max(abs(a - b) for a, b in zip(*direction)), 1e-6, "lift leaves middle unbent")
        self.assertAlmostEqual(lifted["base"][0][2], 0.05, 5)  # pose location is along the bone, its +Y is world +Z

    def test_solo_restores_action_slot_and_tracks_even_on_error(self):
        data = self.arm.animation_data
        data.action = self.lift
        slot = data.action_slot
        self.assertIsNotNone(slot)
        data.nla_tracks["lift"].mute = True
        with self.assertRaises(KeyError), anim.solo(self.arm, self.bend):
            self.assertEqual(data.action, self.bend)
            raise KeyError("inside")
        self.assertEqual((data.action, data.action_slot), (self.lift, slot))
        self.assertEqual([t.mute for t in data.nla_tracks], [False, True])
        anim.clip(self.arm, "more", {"top": [(1, {"rotation": (0, 0, 0)}), (3, {"rotation": (0.1, 0, 0)})]})
        self.assertEqual((data.action, data.action_slot), (self.lift, slot), "clip() restores them too")
        data.action = None
        anim.pose_at(self.arm, self.bend, 5)
        self.assertIsNone(data.action)

    def test_frames(self):
        self.assertEqual(anim.frames(self.bend, 7), [1, 8, 15, 20])
        for bad in (0, -2, 1.5, True):
            with self.subTest(bad), self.assertRaises(ValueError):
                anim.frames(self.bend, bad)

    def test_bad_input_raises_before_changing_anything(self):
        cases = {"unknown bone": {"ghost": [(1, {"rotation": (0, 0, 0)})]},
                 "half frame": {"base": [(1.5, {"rotation": (0, 0, 0)})]},
                 "unknown channel": {"base": [(1, {"spin": 1})]},
                 "no keys": {}}
        for case, keys in cases.items():
            with self.subTest(case), self.assertRaises(ValueError):
                anim.clip(self.arm, case, keys)
            self.assertNotIn(case, bpy.data.actions)
        with self.assertRaises(ValueError):
            anim.clip(self.arm, "bend", {"base": [(1, {"rotation": (0, 0, 0)})]})
        self.assertEqual(len(self.arm.animation_data.nla_tracks), 2)

    def test_clean_clips_pass(self):
        self.assertEqual(validate.clip_issues(self.arm, self.bend), [])
        self.assertEqual(validate.clip_issues(self.arm, self.lift), [])

    def test_loop_that_does_not_close_is_reported(self):
        broken = anim.clip(self.arm, "sway", {"middle": [(1, {"rotation": (0, 0, 0)}), (8, {"rotation": (0.4, 0, 0)})]},
                           loop=True)
        self.assertTrue(any("ends" in i and "away from its first pose" in i
                            for i in validate.clip_issues(self.arm, broken)))

    def test_each_clip_rule(self):
        action = anim.clip(self.arm, "odd", {"base": [(1, {"rotation": (0, 0, 0)}), (5, {"rotation": (0, 0, 1)})]})
        bag = action.layers[0].strips[0].channelbags[0]
        bag.fcurves.new('pose.bones["ghost"].location', index=0).keyframe_points.insert(2, 0.0)
        bag.fcurves.new("location", index=0).keyframe_points.insert(3, 0.0)
        bag.fcurves.find('pose.bones["base"].rotation_quaternion', index=0).keyframe_points.insert(9, 1.0)
        issues = validate.clip_issues(self.arm, action)
        for text in ("bone 'ghost'", "animates location, which is not a pose-bone", "keys outside 1..5"):
            self.assertTrue(any(text in i for i in issues), (text, issues))
        loose = bpy.data.actions.new("a|b")
        loose.frame_range = (1, 1)
        issues = validate.clip_issues(self.arm, loose)
        for text in ("not on one of Rig's NLA tracks", "has '|'", "fewer than two frames", "no curves"):
            self.assertTrue(any(text in i for i in issues), (text, issues))


class RigExport(unittest.TestCase):
    def setUp(self):
        reset_scene()
        self.mesh, self.arm, self.bend, self.lift = scene()
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.path = export.fbx_rig(Path(self.tmp.name) / "rig.fbx", self.arm, [self.mesh])

    def tearDown(self):
        self.tmp.cleanup()

    def assertReports(self, text):
        issues = validate.fbx_rig_issues(self.path, self.arm, [self.mesh])
        self.assertTrue(any(text in i for i in issues), issues)

    def test_round_trip_is_clean_and_leaves_no_trace(self):
        counts = {k: len(getattr(bpy.data, k)) for k in ("objects", "meshes", "armatures", "actions", "scenes")}
        self.assertEqual(validate.fbx_rig_issues(self.path, self.arm, [self.mesh]), [])
        self.assertEqual({k: len(getattr(bpy.data, k)) for k in counts}, counts)
        self.assertEqual(bpy.context.scene.frame_current, 1)

    def test_static_preset_is_unchanged(self):
        self.assertEqual(export.FBX_SETTINGS, FBX_SETTINGS_V030)
        self.assertEqual(export.FBX_RIG_SETTINGS["object_types"], {"ARMATURE", "MESH"})

    def test_a_missing_clip_is_reported(self):
        anim.clip(self.arm, "extra", {"top": [(1, {"rotation": (0, 0, 0)}), (4, {"rotation": (0.2, 0, 0)})]})
        self.assertReports("clip extra is not in the FBX")

    def test_a_renamed_bone_is_reported(self):
        self.arm.data.bones["top"].name = "tip"
        self.assertReports("bone tip is missing from the FBX")

    def test_a_moved_rest_head_is_reported(self):
        self.arm.location.x = 0.01
        self.assertReports("rest head moved 0.01000 m")

    def test_a_changed_pose_is_reported(self):
        curve = anim.fcurves(self.bend)[1]  # rotation_quaternion x of middle
        curve.keyframe_points[1].co.y += 0.05
        self.assertReports("Column in bend at frame")

    def test_rig_report_passes(self):
        report = validate.rig_report(self.arm, [self.mesh])
        self.assertTrue(validate.passed(report), report)
        self.assertEqual(sorted(report), ["Column: mesh", "Column: skin", "Column: transforms", "bones", "clip bend",
                                          "clip lift"])


class RigGltf(unittest.TestCase):
    def setUp(self):
        reset_scene()

    def test_a_clip_from_frame_1_exports_with_length_frames_over_fps(self):
        mesh, arm, bend, lift = scene()
        frames = {a.name: a.frame_range[1] - a.frame_range[0] for a in (bend, lift)}
        fps = bpy.context.scene.render.fps / bpy.context.scene.render.fps_base
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            path = export.gltf(Path(tmp) / "rig.glb", [mesh, arm], export_animations=True,
                               export_animation_mode="NLA_TRACKS")
            data = path.read_bytes()
            gltf = json.loads(data[20:20 + struct.unpack_from("<I", data, 12)[0]])
            for clip in gltf["animations"]:
                times = [gltf["accessors"][s["input"]] for s in clip["samplers"]]
                self.assertEqual(min(t["min"][0] for t in times), 0, clip["name"])
                self.assertAlmostEqual(max(t["max"][0] for t in times), frames[clip["name"]] / fps, 6, clip["name"])
            reset_scene()
            bpy.ops.import_scene.gltf(filepath=str(path))
        self.assertEqual({a.name: tuple(a.frame_range) for a in bpy.data.actions},
                         {name: (0.0, n) for name, n in frames.items()})


class RigManifest(unittest.TestCase):
    def setUp(self):
        reset_scene()

    def test_rig_entry_is_valid_and_checked(self):
        mesh, arm, bend, lift = scene()
        entry = manifest.rig_entry(arm)
        self.assertEqual((entry["bones"], entry["root"]), (3, "base"))
        self.assertEqual(entry["clips"][0], {"name": "bend", "frames": [1, 20], "fps": 24.0, "loop": True})
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            path = Path(tmp) / "rig.json"
            fbx = export.fbx_rig(Path(tmp) / "rig.fbx", arm, [mesh])
            manifest.write(path, manifest.build("rig", {"file": fbx.name}, [], rig=entry))
            self.assertEqual(validate.manifest_issues(path), [])
            broken = json.loads(path.read_text())
            broken["rig"].update(bones=0, skeleton_sha256="nope")
            broken["rig"]["clips"][0].update(frames=[5, 1], loop="yes")
            path.write_text(json.dumps(broken))
            issues = validate.manifest_issues(path)
            for text in ("bones is not", "skeleton_sha256", "frames are not", "loop is not"):
                self.assertTrue(any(text in i for i in issues), (text, issues))

    def test_static_manifest_has_no_rig_entry(self):
        self.assertNotIn("rig", manifest.build("static", {"file": "x.fbx"}, []))
