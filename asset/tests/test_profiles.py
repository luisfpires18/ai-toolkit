"""Generation profiles: the ten shipped profiles against their class contracts, overrides, rules and plan. No network."""
import importlib.util
import io
import json
import tempfile
import unittest
import urllib.request
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from asset import generation
from asset import validate
from asset.providers import base, tripo

CLASSES = ("prop", "weapon", "character", "building", "environment")


def run_cli(*argv):
    spec = importlib.util.spec_from_file_location("asset_cli", Path(generation.__file__).parent / "cli.py")
    cli = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cli)
    with redirect_stdout(io.StringIO()) as out:
        return cli.main(list(argv)), out.getvalue()


class ProfileTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        offline = mock.patch.object(urllib.request, "urlopen", side_effect=AssertionError("no network in tests"))
        offline.start()
        self.addCleanup(offline.stop)

    def write(self, name, data):
        path = self.dir / name
        path.write_text(json.dumps(data))
        return str(path)

    def test_profile_ten_shipped_pass_their_class_contract(self):
        files = sorted(generation.PROFILES.glob("*/*.json"))
        self.assertEqual(len(files), 10)
        for provider in ("meshy", "tripo"):
            for klass in CLASSES:
                profile = generation.load(provider, klass)
                self.assertEqual(validate.profile_issues(profile, klass), [], f"{provider}/{klass}")
                for key in set(profile) - {"provider", "class", "rules", "why"}:
                    self.assertIn("http", profile["why"][key], f"{provider}/{klass} {key}")

    def test_profile_weapon_face_limit_8000_fails_naming_budget(self):
        for provider, key in (("tripo", "face_limit"), ("meshy", "target_polycount")):
            profile = {**generation.load(provider, "weapon"), key: 8000}
            issues = generation.profile_issues(profile, "weapon")
            self.assertEqual(len(issues), 1, issues)
            self.assertIn("face limit 8000", issues[0])
            self.assertIn("weapon budget of 3500", issues[0])
        quads = {**generation.load("tripo", "weapon"), "face_limit": 2000, "topology": "quad"}
        self.assertIn("4000 triangles", generation.profile_issues(quads, "weapon")[0])

    def test_profile_texture_unpriced_model_and_missing_source_fail(self):
        profile = generation.load("meshy", "prop")
        bad = {**profile, "texture_size": 4096, "model": "meshy-unknown",
               "why": {k: v for k, v in profile["why"].items() if k != "pbr"}}
        issues = generation.profile_issues(bad, "prop")
        self.assertTrue(any("texture size 4096" in i for i in issues), issues)
        self.assertTrue(any("no price for meshy image_to_3d meshy-unknown" in i for i in issues), issues)
        self.assertTrue(any(i.startswith("pbr has no source") for i in issues), issues)
        self.assertIn("profile is for class prop, not weapon", generation.profile_issues(profile, "weapon"))

    def test_profile_rules_pick_p2_for_many_parts(self):
        profile = generation.load("tripo", "building")
        self.assertEqual(generation.select(profile, {"parts": 3})["model"], "v3.1-hd")
        chosen = generation.select(profile, {"parts": 12})
        self.assertEqual(chosen["model"], "smart-mesh-p2.0")
        self.assertIn("110 credits", chosen["why"]["model"])
        report = self.dir / "r.json"
        self.assertEqual(run_cli("profile", "tripo", "building", "--parts", "12", "--report", str(report))[0], 0)
        self.assertEqual(json.loads(report.read_text())["profile"]["model"], "smart-mesh-p2.0")

    def test_profile_cli_override_fails_then_contract_override_passes(self):
        face = self.write("face.json", {"face_limit": 8000})
        report = self.dir / "r.json"
        code, out = run_cli("profile", "tripo", "weapon", "--override", face, "--report", str(report))
        self.assertEqual(code, 1)
        self.assertIn("3500", out + report.read_text())
        budget = self.write("budget.json", {"max_triangles": 9000})
        self.assertEqual(run_cli("profile", "tripo", "weapon", "--override", face, "--contract-override", budget)[0], 0)
        self.assertEqual(run_cli("profile", "tripo", "weapon", "--override", self.write("x.json", {"class": "prop"}))[0],
                         1)
        self.assertEqual(run_cli("profile", "tripo", "dragon")[0], 1)

    def test_profile_plan_accepts_profile_models_only(self):
        adapter = tripo.Tripo({"TRIPO_API_KEY": "test"})
        job = {"operation": "image-to-3d", "model": "smart-mesh-p2.0", "class": "building"}
        plan = base.Provider.plan  # the model gate only; test_tripo covers the MCP arguments
        with mock.patch.object(tripo.Tripo, "balance", return_value=1000):
            self.assertEqual((plan(adapter, job)["model"], plan(adapter, job)["cost"]), ("smart-mesh-p2.0", 110))
            self.assertEqual(plan(adapter, {**job, "model": None})["model"], tripo.Tripo.capabilities["image-to-3d"])
            with self.assertRaisesRegex(base.ProviderError, "in no tripo image-to-3d profile"):
                plan(adapter, {**job, "model": "smart-mesh-p1"})  # priced, but no profile names it


if __name__ == "__main__":
    unittest.main()
