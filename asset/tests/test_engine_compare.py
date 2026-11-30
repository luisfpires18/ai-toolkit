"""engines/compare.py against the reports Unity, Unreal and Godot wrote in the recorded run (2026-11-14).

The engines do not run in CI; these tests prove the comparison passes a good run and catches each kind of fault,
by breaking a copy of a recorded report.
"""
import copy
import importlib.util
import json
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("compare", HERE.parent / "engines" / "compare.py")
compare = importlib.util.module_from_spec(spec)
spec.loader.exec_module(compare)
smoke_spec = importlib.util.spec_from_file_location("smoke", HERE.parent / "engines" / "smoke.py")
smoke = importlib.util.module_from_spec(smoke_spec)
smoke_spec.loader.exec_module(smoke)
RECORDED = HERE / "fixtures" / "engines"
EXPECTED = json.loads((RECORDED / "expected.json").read_text())
REPORTS = {e: json.loads((RECORDED / f"{e}.json").read_text()) for e in ("unity", "unreal", "godot")}


def failed(engine, report, check):
    rows = compare.compare(engine, report, EXPECTED)
    return [r for r in rows if r["status"] != "pass" and check in r["check"]]


def marker(report, engine):
    return compare._main_mesh(report["models"][EXPECTED["marker"][compare.FILES[engine]]])


class Recorded(unittest.TestCase):
    def test_every_engine_passes_its_recorded_run(self):
        for engine, report in REPORTS.items():
            with self.subTest(engine):
                rows = compare.compare(engine, report, EXPECTED)
                self.assertTrue(compare.passed(rows), [r for r in rows if r["status"] != "pass"])

    def test_axis_mapping(self):
        self.assertEqual(compare.to_engine([1, 2, 3], EXPECTED["axes"]["unity"]), [-1, 3, -2])
        self.assertEqual(compare.to_engine([1, 2, 3], EXPECTED["axes"]["godot"]), [1, 3, -2])
        self.assertEqual(compare.to_engine([1, 2, 3], EXPECTED["axes"]["unreal"]), [100, -200, 300])


class Faults(unittest.TestCase):
    def broken(self, engine):
        return copy.deepcopy(REPORTS[engine])

    def test_swapped_axes(self):
        report = self.broken("godot")
        for centre in marker(report, "godot")["centres"].values():
            centre[0], centre[2] = centre[2], centre[0]
        self.assertTrue(failed("godot", report, "axes"))
        self.assertTrue(failed("godot", report, "front"))

    def test_mirrored_axis(self):
        report = self.broken("unity")
        for centre in marker(report, "unity")["centres"].values():
            centre[0] = -centre[0]
        self.assertTrue(failed("unity", report, "axes: Right"))

    def test_scale_of_100(self):
        report = self.broken("unity")
        mesh = marker(report, "unity")
        mesh["size"] = [v * 100 for v in mesh["size"]]
        self.assertTrue(failed("unity", report, "scale"))

    def test_lost_material(self):
        report = self.broken("unreal")
        marker(report, "unreal")["materials"].pop()
        self.assertTrue(failed("unreal", report, "materials"))

    def test_inside_out_normals(self):
        report = self.broken("godot")
        mesh = marker(report, "godot")
        mesh["normals_along_winding"], mesh["normals_against_winding"] = \
            mesh["normals_against_winding"], mesh["normals_along_winding"]
        self.assertTrue(failed("godot", report, "normals"))

    def test_missing_lod_group(self):
        report = self.broken("unity")
        report["models"][EXPECTED["hammer_lods"]["fbx"]]["lod_group"] = 0
        self.assertTrue(failed("unity", report, "LOD group"))

    def test_wrong_texture_setting(self):
        report = self.broken("unreal")
        report["textures"]["test_panel_normal.png"]["flip_green_channel"] = False
        self.assertTrue(failed("unreal", report, "texture settings"))

    def test_missing_clip(self):
        report = self.broken("godot")
        report["models"][EXPECTED["lamp"]["glb"]]["clips"] = ["idle"]
        self.assertTrue(failed("godot", report, "clips"))

    def test_urp_material(self):
        report = self.broken("unity")
        report["urp"]["slots"]["_BumpMap"] = None
        self.assertTrue(failed("unity", report, "URP"))

    def test_engine_error_fails(self):
        report = self.broken("godot")
        report["error"] = "crashed"
        self.assertTrue(failed("godot", report, "run"))

    def test_not_run_is_not_a_pass(self):
        rows = compare.compare("unreal", None, EXPECTED)
        self.assertEqual([r["status"] for r in rows], ["not run"])
        self.assertFalse(compare.passed(rows))
        self.assertFalse(compare.passed([]))


class Incomplete(unittest.TestCase):
    def test_missing_fields_fail(self):
        cases = [("unity", "marker", "triangles"), ("godot", "marker", "centres"), ("unreal", "panel", "size"),
                 ("godot", "hammer_lods", "normals_along_winding"), ("unity", "panel", "rotation")]
        for engine, fixture, field in cases:
            with self.subTest(engine=engine, field=field):
                report = copy.deepcopy(REPORTS[engine])
                mesh = compare._main_mesh(report["models"][EXPECTED[fixture][compare.FILES[engine]]])
                del mesh[field]
                self.assertTrue(failed(engine, report, "report complete"))

    def test_malformed_and_missing_model_fields_fail(self):
        report = copy.deepcopy(REPORTS["unity"])
        compare._main_mesh(report["models"][EXPECTED["marker"]["fbx"]])["size"] = [1, 2]
        del report["models"][EXPECTED["lamp"]["fbx"]]["clips"]
        del report["models"][EXPECTED["hammer_lods"]["fbx"]]["lod_group"]
        rows = [r for r in compare.compare("unity", report, EXPECTED) if r["check"] == "report complete"]
        self.assertEqual(sorted(r["fixture"] for r in rows), ["hammer_lods", "lamp", "marker"])
        del report["urp"]
        self.assertTrue(failed("unity", report, "URP"))


class RunFailures(unittest.TestCase):
    def test_a_nonzero_exit_fails_the_run_even_with_a_report(self):
        report = smoke.finish(REPORTS["godot"], [("godot --import", 0), ("godot --import (settings)", 1),
                                                  ("godot smoke.gd", 0)])
        self.assertEqual(report["error"], "godot --import (settings) exited 1")
        self.assertTrue(failed("godot", report, "run"))
        self.assertNotIn("error", REPORTS["godot"], "the recorded report is not changed")

    def test_no_report_fails(self):
        self.assertEqual(smoke.finish(None, [("unity", 0)]), {"error": "no report written"})
        self.assertTrue(failed("unity", smoke.finish(None, [("unity", 0)]), "run"))

    def test_clean_exits_keep_the_report(self):
        self.assertEqual(smoke.finish(REPORTS["unreal"], [("unreal", 0)]), REPORTS["unreal"])


# Playback facts from the first playback run (2026-11-30, Unity 6000.5.7f1, Godot 4.7.2): the humanoid's expected
# clips and final pose, the sprite frame counts, and what Unity and Godot reported. Merged into the recorded run.
PLAYBACK = json.loads((RECORDED / "playback.json").read_text())


def with_playback(engine):
    return {**copy.deepcopy(REPORTS[engine]), **copy.deepcopy(PLAYBACK.get(engine, {}))}


def playback_rows(engine, report, expected=None):
    rows = compare.compare(engine, report, expected or {**EXPECTED, **PLAYBACK["expected"]})
    return [r for r in rows if r["fixture"] in ("humanoid", "sprites")]


class Playback(unittest.TestCase):
    def test_recorded_playback_passes(self):
        checks = {"unity": ["Humanoid avatar", "clip length: walk"],
                  "godot": ["clip length: walk", "final pose: walk", "SpriteFrames frame counts"], "unreal": []}
        for engine, want in checks.items():
            with self.subTest(engine):
                rows = playback_rows(engine, with_playback(engine))
                self.assertEqual([r["check"] for r in rows], want)
                self.assertTrue(all(r["status"] == "pass" for r in rows), rows)

    def test_wrong_clip_length_fails(self):
        expected = {**EXPECTED, **copy.deepcopy(PLAYBACK["expected"])}
        expected["humanoid"]["clips"]["walk"] = 1.5
        for engine in ("unity", "godot"):
            with self.subTest(engine):
                rows = [r for r in playback_rows(engine, with_playback(engine), expected) if "length" in r["check"]]
                self.assertEqual([r["status"] for r in rows], ["fail"])
                self.assertIn("vs 1.5 s", rows[0]["detail"])

    def test_one_frame_lead_fails(self):
        report = with_playback("godot")
        report["playback"]["humanoid.glb"]["walk"]["length"] = 25 / 24
        self.assertTrue([r for r in playback_rows("godot", report) if r["status"] == "fail"])

    def test_rest_pose_after_playback_fails(self):
        report = with_playback("godot")
        pose = report["playback"]["humanoid.glb"]["walk"]["pose"]
        pose["LeftFoot"] = [0.1, 0.08, 0.0]  # the rest position: the clip did not move the leg
        rows = [r for r in playback_rows("godot", report) if r["check"] == "final pose: walk"]
        self.assertEqual(rows[0]["status"], "fail")
        self.assertIn("LeftFoot", rows[0]["detail"])

    def test_generic_avatar_fails(self):
        report = with_playback("unity")
        report["playback"]["avatar"]["human"] = False
        rows = [r for r in playback_rows("unity", report) if r["check"] == "Humanoid avatar"]
        self.assertEqual(rows[0]["status"], "fail")

    def test_missing_sprite_frame_fails(self):
        report = with_playback("godot")
        report["sprites"]["frames.tres"]["box_bob_down"]["frames"] = 3
        rows = [r for r in playback_rows("godot", report) if r["check"] == "SpriteFrames frame counts"]
        self.assertEqual(rows[0]["status"], "fail")
        self.assertIn("box_bob_down", rows[0]["detail"])

    def test_no_playback_report_fails(self):
        for engine in ("unity", "godot"):
            with self.subTest(engine):
                rows = playback_rows(engine, copy.deepcopy(REPORTS[engine]))
                self.assertTrue(rows and all(r["status"] == "fail" for r in rows))
