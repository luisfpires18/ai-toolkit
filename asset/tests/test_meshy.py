"""Meshy adapter: plans from profiles, native operations, record. Offline: urlopen raises, fetch is mocked."""
import json
import tempfile
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

from asset import generation
from asset.providers import base, meshy
from asset.providers.base import ProviderError
from common import usage

REAL_BALANCE = meshy.Meshy.balance  # setUp mocks it; keyless tests need the real one

FIXTURES = Path(__file__).parent / "fixtures" / "providers" / "meshy"
CLASSES = ("building", "character", "environment", "prop", "weapon")
REFERENCE = {"entry": "warden", "image_id": "i1", "pose": "stance", "sha256": "0" * 64, "date": "2026-01-01"}


def fixture(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


class MeshyTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.image = self.dir / "ref.png"
        self.image.write_bytes(b"\x89PNG synthetic")
        self.reference = {**REFERENCE, "path": str(self.image)}
        self.env = {"MESHY_API_KEY": "k", "AI_TOOLKITS_STATE": str(self.dir / "state")}
        for patcher in (mock.patch.object(urllib.request, "urlopen", side_effect=AssertionError("network")),
                        mock.patch.object(meshy.Meshy, "balance", return_value=1000)):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.adapter = meshy.Meshy(self.env)

    def job(self, klass, **extra):
        profile = generation.load("meshy", klass)
        return {"operation": "image-to-3d", "model": profile["model"], "settings": profile, "class": klass,
                "reference": self.reference, "out": self.dir / "asset", "prompt": klass, **extra}

    def test_meshy_plan_matches_every_class_profile(self):
        for klass in CLASSES:
            profile = generation.load("meshy", klass)
            plan = self.adapter.plan(self.job(klass))
            args = plan["mcp"]["arguments"]
            self.assertEqual(plan["mcp"]["tool"], "meshy_image_to_3d")
            self.assertEqual((args["ai_model"], args["model_type"]), (profile["model"], "smart-topology"), klass)
            self.assertEqual(args["file_path"], str(self.image.resolve()))
            self.assertEqual((args["target_polycount"], args["topology"]),
                             (profile["target_polycount"], profile["topology"]), klass)
            self.assertEqual((args["texture_model"], args["texture_resolution"], args["enable_pbr"]),
                             (profile["texture_model"], "2k", False), klass)
            self.assertIs(args["should_texture"], True)
            self.assertEqual(args.get("pose_mode"), profile.get("pose_mode"), klass)
            self.assertEqual((plan["cost"], plan["unit"], plan["provider"]), (15, "credits", "meshy"))
            rest = plan["rest"]
            self.assertEqual((rest["method"], rest["url"]), ("POST", "https://api.meshy.ai/openapi/v1/image-to-3d"))
            self.assertTrue(rest["body"]["image_url"].startswith("data:image/png;base64,"))
            self.assertEqual(rest["body"]["ai_model"], profile["model"])
            self.assertNotIn("file_path", rest["body"])

    def test_meshy_character_is_t_pose_and_prop_is_not(self):
        self.assertEqual(self.adapter.plan(self.job("character"))["mcp"]["arguments"]["pose_mode"], "t-pose")
        self.assertNotIn("pose_mode", self.adapter.plan(self.job("prop"))["mcp"]["arguments"])

    def test_meshy_standard_model_remeshes_to_the_polycount(self):
        job = {**self.job("prop"), "model": "meshy-7.1", "settings": {**generation.load("meshy", "prop"),
                                                                       "model": "meshy-7.1"}}
        with self.assertRaises(ProviderError):  # in no profile: the adapter never plans a model a profile lacks
            self.adapter.plan(job)
        profile = {k: v for k, v in job["settings"].items() if k != "texture_model"}
        args = ({**job, "operation": "multi-image-to-3d", "model": None, "settings": profile,
                 "images": [str(self.image)]})
        plan = self.adapter.plan(args)
        self.assertEqual(plan["mcp"]["tool"], "meshy_multi_image_to_3d")
        self.assertEqual(plan["mcp"]["arguments"]["file_paths"], [str(self.image.resolve())])
        self.assertTrue(plan["mcp"]["arguments"]["should_remesh"])
        self.assertNotIn("model_type", plan["mcp"]["arguments"])
        self.assertEqual(plan["cost"], 30)  # meshy-7.1 with texture
        self.assertEqual(plan["rest"]["body"]["image_urls"][0][:22], "data:image/png;base64,")
        with self.assertRaises(ProviderError):  # smart topology is single image only
            self.adapter.plan({**args, "model": "meshy-t2"})

    def test_meshy_native_operations_follow_the_profile_and_class(self):
        job = self.job("character")
        rig = self.adapter.plan({**job, "operation": "rig", "input_task_id": "t1"})
        self.assertEqual(rig["mcp"], {"tool": "meshy_rig", "arguments": {"input_task_id": "t1", "height_meters": 1.7}})
        self.assertEqual((rig["cost"], rig["rest"]["url"]), (5, "https://api.meshy.ai/openapi/v1/rigging"))
        anim = self.adapter.plan({**job, "operation": "animate", "rig_task_id": "r1", "action_ids": [1, 4]})
        self.assertEqual((anim["mcp"]["arguments"]["action_ids"], anim["cost"], anim["rest"]), ([1, 4], 3, None))
        one = self.adapter.plan({**job, "operation": "animate", "rig_task_id": "r1", "action_ids": [92]})
        self.assertEqual(one["rest"]["body"], {"rig_task_id": "r1", "action_id": 92})
        remesh = self.adapter.plan({**job, "operation": "remesh", "input_task_id": "t1"})
        self.assertEqual(remesh["mcp"]["arguments"]["target_polycount"], 2500)
        self.assertEqual(remesh["cost"], 5)
        self.assertEqual(remesh["model"], "meshy-remesh")
        for op, extra in (("rig", {"input_task_id": "t1"}), ("animate", {"rig_task_id": "r", "action_ids": [1]})):
            with self.assertRaises(ProviderError, msg=op):  # a prop needs no rig
                self.adapter.plan({**self.job("prop"), "operation": op, **extra})
        with self.assertRaises(ProviderError):  # the profile has no segmentation
            self.adapter.plan({**job, "operation": "auto-split", "input_task_id": "t1"})
        split = {**job, "operation": "auto-split", "input_task_id": "t1",
                 "settings": {**job["settings"], "segmentation": "head, torso, arms, legs"}}
        plan = self.adapter.plan(split)
        self.assertEqual(plan["mcp"], {"tool": "meshy_auto_split", "arguments": {
            "input_task_id": "t1", "mode": "by_parts", "prompt": "head, torso, arms, legs", "target_formats": ["glb"]}})
        self.assertEqual((plan["cost"], plan["rest"]["url"]), (10, "https://api.meshy.ai/openapi/v1/print/split"))
        with self.assertRaises(ProviderError):  # no task to work on
            self.adapter.plan({**job, "operation": "rig"})

    def test_meshy_refuses_what_the_texture_model_cannot_do(self):
        job = self.job("prop")
        job["settings"] = {**job["settings"], "pbr": True}
        with self.assertRaises(ProviderError) as caught:
            self.adapter.plan(job)
        self.assertIn("meshy-n1", str(caught.exception))

    def test_meshy_plan_past_the_allowance_is_refused(self):
        state = self.dir / "state"
        state.mkdir()
        (state / "allowances.json").write_text(json.dumps({"meshy": 10}), encoding="utf-8")
        with self.assertRaises(ProviderError) as caught:
            self.adapter.plan(self.job("prop"))
        self.assertIn("refused", str(caught.exception))
        self.assertIn("allowance", str(caught.exception))

    def test_meshy_plan_without_reference_is_refused(self):
        with self.assertRaises(ProviderError):
            self.adapter.plan({**self.job("prop"), "reference": None})

    def test_meshy_mcp_plan_needs_no_key_and_rest_does(self):
        keyless = meshy.Meshy({"AI_TOOLKITS_STATE": self.env["AI_TOOLKITS_STATE"]})
        with mock.patch.object(meshy.Meshy, "balance", REAL_BALANCE):  # the real one: None without a key
            self.assertIsNone(keyless.balance())
            plan = keyless.plan(self.job("prop"))
        self.assertEqual(plan["mcp"]["tool"], "meshy_image_to_3d")
        self.assertIsNone(plan["rest"])
        self.assertIsNone(plan["balance"])
        self.assertEqual(plan["billing"], meshy.BILLING)
        self.assertIn("MCP server", plan["billing"]["mcp"])
        self.assertIn("MESHY_API_KEY", plan["billing"]["rest"])
        self.assertIsNotNone(self.adapter.plan(self.job("prop"))["rest"])  # with the key: REST too
        with self.assertRaises(ProviderError) as caught:
            keyless.submit(self.job("prop"))
        self.assertIn("MESHY_API_KEY not set", str(caught.exception))
        with self.assertRaises(ProviderError):  # text-to-3d is REST only
            keyless.plan({"operation": "text-to-3d", "prompt": "x"})

    def test_meshy_record_writes_provenance_and_settles_the_ledger(self):
        task = fixture("image_to_3d_task.json")
        plan = self.adapter.plan(self.job("character"))
        entry = usage.log_call("meshy", plan["cost"], plan["cost"], env=self.env, operation="image_to_3d")
        out = self.dir / "warden"

        def fetch(url, path):
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            Path(path).write_bytes(b"glb")
            return Path(path)
        with mock.patch.object(base, "fetch", side_effect=fetch) as got:
            found = self.adapter.record({
                "operation": "image-to-3d", "task_id": fixture("mcp_image_to_3d.json")["task_id"],
                "model": plan["model"], "settings": plan["mcp"]["arguments"], "model_urls": task["model_urls"],
                "out": out, "cost": plan["cost"], "actual": 15, "reference": self.reference, "prompt": "warden",
                "entry": entry})
        got.assert_called_once_with("https://assets.meshy.ai/synthetic/model.glb", out / "warden.glb")
        data = json.loads((out / "provenance.json").read_text(encoding="utf-8"))
        self.assertEqual((data["provider"], data["model_version"], data["task_id"], data["estimated_cost"],
                          data["actual_cost"], data["unit"]), ("meshy", "meshy-t2.5", "synthetic-i23d-0001", 15, 15,
                                                               "credits"))
        self.assertEqual(data["reference"], self.reference)
        self.assertEqual(data["settings"]["target_polycount"], 2500)
        self.assertNotIn("file_path", data["settings"])
        self.assertEqual((data["operation"], data["file"]), ("image-to-3d", "warden.glb"))
        self.assertEqual((found["source"], found["model"], found["task_id"]),
                         ("MeshyAI", "meshy-t2.5", "synthetic-i23d-0001"))
        line = usage.entries(self.env)[0]
        self.assertEqual((line["task_id"], line["actual"], line["estimated"]), ("synthetic-i23d-0001", 15, 15))

    def test_meshy_record_reads_rig_and_split_results_and_ingests_a_local_file(self):
        self.assertEqual(meshy.ops.url_of(fixture("rigging_task.json")), "https://assets.meshy.ai/synthetic/rigged.glb")
        self.assertEqual(meshy.ops.url_of(fixture("auto_split_task.json")), "https://assets.meshy.ai/synthetic/split.glb")
        local = self.dir / "downloads" / "model.glb"
        local.parent.mkdir()
        local.write_bytes(b"glb")
        with mock.patch.object(base, "fetch", side_effect=AssertionError("no download for a local file")):
            found = self.adapter.record({"operation": "rig", "task_id": "r1", "model": "meshy-rig", "file": str(local),
                                         "out": self.dir / "rigged"})
        self.assertTrue((self.dir / "rigged" / "model.glb").is_file())
        self.assertTrue(json.loads(Path(found["provenance"]).read_text(encoding="utf-8"))["file"], "model.glb")

    def test_meshy_rest_submit_posts_polls_and_fetches_through_the_mocks(self):
        job = {**self.job("prop"), "cost": 15}
        task = fixture("image_to_3d_task.json")
        with mock.patch.object(base, "http", side_effect=[{"result": task["id"]}, task]) as http,                 mock.patch.object(base, "fetch", return_value=self.dir / "asset" / "asset.glb") as got:
            result = self.adapter.submit(job)
        self.assertEqual(http.call_args_list[0].args[0], "https://api.meshy.ai/openapi/v1/image-to-3d")
        self.assertEqual(http.call_args_list[1].args[0], f"https://api.meshy.ai/openapi/v1/image-to-3d/{task['id']}")
        got.assert_called_once()
        self.assertEqual((result["task_id"], result["model"], result["operation"]), (task["id"], "meshy-t2", "image-to-3d"))

    def test_meshy_text_to_3d_plan_has_no_mcp_block(self):
        plan = self.adapter.plan({"operation": "text-to-3d", "prompt": "x"})
        self.assertNotIn("mcp", plan)
        self.assertEqual(plan["cost"], 30)


if __name__ == "__main__":
    unittest.main()
