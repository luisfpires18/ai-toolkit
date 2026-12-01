"""Tripo adapter: plans from profiles, native operations, billing account, record. Offline: urlopen raises, fetch and
upload are mocked."""
import json
import tempfile
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

from asset import generation
from asset.providers import base, tripo
from asset.providers.base import ProviderError
from common import usage

FIXTURES = Path(__file__).parent / "fixtures" / "providers" / "tripo"
CLASSES = ("building", "character", "environment", "prop", "weapon")
REFERENCE = {"entry": "warden", "image_id": "i1", "pose": "tpose", "sha256": "0" * 64, "date": "2026-01-01"}
MODEL_ID = "00000000-0000-4000-8000-0000000000a1"


def fixture(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


class TripoTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.image = self.dir / "ref.png"
        self.image.write_bytes(b"\x89PNG synthetic")
        self.reference = {**REFERENCE, "path": str(self.image)}
        self.env = {"TRIPO_API_KEY": "k", "AI_TOOLKITS_STATE": str(self.dir / "state")}
        for patcher in (mock.patch.object(urllib.request, "urlopen", side_effect=AssertionError("network")),
                        mock.patch.object(tripo.Tripo, "balance", return_value=1000)):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.adapter = tripo.Tripo(self.env)

    def job(self, klass, **extra):
        profile = generation.load("tripo", klass)
        return {"operation": "image-to-3d", "model": profile["model"], "settings": profile, "class": klass,
                "reference": self.reference, "out": self.dir / "asset", "prompt": klass, **extra}

    def test_tripo_plan_matches_every_class_profile(self):
        for klass in CLASSES:
            profile = generation.load("tripo", klass)
            self.assertEqual(profile["operation"], "image-to-3d")
            plan = self.adapter.plan(self.job(klass))
            args = plan["mcp"]["arguments"]
            self.assertEqual(plan["mcp"]["tool"], "tripo_image_to_model")
            self.assertEqual((args["family"], args["model_version"]), ("hd", "v3.1-20260211"), klass)
            self.assertEqual((args["face_limit"], args["quad"]), (profile["face_limit"], False), klass)
            self.assertEqual((args["texture"], args["texture_quality"], args["pbr"], args["delight"]),
                             (True, "standard", profile["pbr"], profile["delight"]), klass)
            self.assertEqual(args["image_key"], "<object_key of upload 1>")
            self.assertTrue(args["idempotency_key"].startswith("ai-toolkits-image-to-3d-"))
            upload = plan["mcp"]["uploads"][0]
            self.assertEqual((upload["tool"], upload["file"]),
                             ("tripo_create_image_upload_grant", str(self.image.resolve())))
            self.assertEqual(upload["arguments"], {"content_type": "image/png", "size_bytes": 14})
            self.assertEqual((plan["cost"], plan["unit"], plan["provider"], plan["model"]),
                             (25, "credits", "tripo", "v3.1-hd"))
            self.assertIn("Studio subscription", plan["billing"]["mcp"])
            self.assertIn("OpenAPI account", plan["billing"]["rest"])
            rest = plan["rest"]
            self.assertEqual((rest["method"], rest["url"]), ("POST", "https://api.tripo3d.ai/v2/openapi/task"))
            self.assertEqual(rest["body"]["type"], "image_to_model")
            self.assertEqual(rest["body"]["file"], {"type": "png", "file_token": "<image_token of upload 1>"})
            self.assertEqual((rest["body"]["model_version"], rest["body"]["face_limit"]),
                             ("v3.1-20260211", profile["face_limit"]))
            self.assertEqual(rest["uploads"][0]["url"], "https://api.tripo3d.ai/v2/openapi/upload")

    def test_tripo_building_rule_picks_smart_mesh_p2_and_p1_is_triangles_only(self):
        profile = generation.select(generation.load("tripo", "building"), {"parts": 12})
        plan = self.adapter.plan({**self.job("building"), "model": profile["model"], "settings": profile})
        args = plan["mcp"]["arguments"]
        self.assertEqual((args["family"], args["model_version"], args["quad"]),
                         ("smart_mesh", "Nexus-v2.0-20260801", False))
        self.assertEqual((plan["model"], plan["cost"]), ("smart-mesh-p2.0", 110))
        self.assertIsNone(plan["rest"])  # Smart Mesh has no single OpenAPI request here
        quads = {**profile, "topology": "quad"}
        with self.assertRaisesRegex(ProviderError, "triangles only"):
            self.adapter.request({**self.job("building"), "model": "smart-mesh-p1", "settings": quads})
        with self.assertRaisesRegex(ProviderError, "in no tripo image-to-3d profile"):
            self.adapter.plan({**self.job("building"), "model": "smart-mesh-p1"})  # priced, but no profile names it

    def test_tripo_texture_off_omits_pbr_quality_and_delight(self):
        job = self.job("prop")
        job["settings"] = {**job["settings"], "texture_model": "none"}
        args = self.adapter.plan(job)["mcp"]["arguments"]
        self.assertIs(args["texture"], False)
        for key in ("pbr", "texture_quality", "delight"):
            self.assertNotIn(key, args)

    def test_tripo_multi_image_builds_views_and_is_unpriced(self):
        views = []
        for name in ("front.png", "left.png"):
            (self.dir / name).write_bytes(b"png")
            views.append(str(self.dir / name))
        op, model, mcp, args, paths = self.adapter.request({**self.job("prop"), "operation": "multi-image-to-3d",
                                                            "images": views})
        self.assertEqual(mcp["tool"], "tripo_multiview_to_model")
        self.assertEqual((args["front"], args["left"]), ("<object_key of upload 1>", "<object_key of upload 2>"))
        self.assertEqual(len(mcp["uploads"]), 2)
        with self.assertRaisesRegex(ProviderError, "no price for tripo multi_image_to_3d"):
            self.adapter.plan({**self.job("prop"), "operation": "multi-image-to-3d", "images": views})
        with self.assertRaisesRegex(ProviderError, "2 to 4 images"):
            self.adapter.request({**self.job("prop"), "operation": "multi-image-to-3d", "images": views[:1]})

    def test_tripo_native_operations_follow_the_profile_and_stay_unpriced(self):
        base_job = {**self.job("building"), "source_model_id": MODEL_ID}
        with self.assertRaisesRegex(ProviderError, "no segment planned"):
            self.adapter.request({**base_job, "operation": "segment"})
        segment = {**base_job, "operation": "segment", "settings": {**base_job["settings"], "segmentation": "detailed"}}
        _, _, mcp, args, _ = self.adapter.request(segment)
        self.assertEqual((mcp["tool"], args["source_model_id"], args["segmentation_granularity"]),
                         ("tripo_segment_model", MODEL_ID, "detailed"))
        self.assertEqual(tripo.ops.rest("segment", args, {**segment, "input_task_id": "t1"}, [])["body"],
                         {"type": "mesh_segmentation", "original_model_task_id": "t1"})
        with self.assertRaisesRegex(ProviderError, "part_names"):
            self.adapter.request({**base_job, "operation": "smart-low-poly"})
        _, _, mcp, args, _ = self.adapter.request({**base_job, "operation": "smart-low-poly", "part_names": ["roof"]})
        self.assertEqual((mcp["tool"], args["face_limit"], args["quad"], args["do_bake"], args["part_names"]),
                         ("tripo_smart_low_poly_model", 2000, False, True, ["roof"]))
        _, _, mcp, args, _ = self.adapter.request({**base_job, "operation": "remesh"})
        self.assertEqual((mcp["tool"], args["face_limit"], args["quad"]), ("tripo_remesh_model", 2000, False))
        _, _, mcp, args, _ = self.adapter.request({**base_job, "operation": "texture"})
        self.assertEqual((mcp["tool"], args["texture_quality"], args["delight"], args["image_key"]),
                         ("tripo_texture_model", "standard", True, "<object_key of upload 1>"))
        with self.assertRaisesRegex(ProviderError, "source_model_id"):
            self.adapter.request({**self.job("building"), "operation": "remesh"})
        env = {**self.job("environment"), "source_model_id": MODEL_ID, "operation": "smart-low-poly",
               "part_names": ["a"]}
        with self.assertRaisesRegex(ProviderError, "500-20000"):
            self.adapter.request(env)  # face_limit 30000 is over the smart low-poly maximum
        for op in ("segment", "smart-low-poly", "texture", "remesh"):
            with self.assertRaisesRegex(ProviderError, f"no price for tripo {op.replace('-', '_')}"):
                self.adapter.plan({**segment, "operation": op, "part_names": ["roof"]})

    def test_tripo_plan_past_the_allowance_is_refused(self):
        state = self.dir / "state"
        state.mkdir()
        (state / "allowances.json").write_text(json.dumps({"tripo": 10}), encoding="utf-8")
        with self.assertRaises(ProviderError) as caught:
            self.adapter.plan(self.job("prop"))
        self.assertIn("refused", str(caught.exception))
        self.assertIn("allowance", str(caught.exception))

    def test_tripo_mcp_plan_needs_no_key_and_has_no_rest(self):
        plan = tripo.Tripo({"AI_TOOLKITS_STATE": self.env["AI_TOOLKITS_STATE"]}).plan(self.job("prop"))
        self.assertEqual((plan["mcp"]["tool"], plan["rest"], plan["cost"]), ("tripo_image_to_model", None, 25))
        with self.assertRaisesRegex(ProviderError, "reference"):
            self.adapter.plan({**self.job("prop"), "reference": None})
        with self.assertRaisesRegex(ProviderError, "no native pose mode"):
            self.adapter.plan({**self.job("character"), "reference": {**self.reference, "pose": "stance"}})

    def test_tripo_record_writes_provenance_and_settles_the_ledger(self):
        task, asset = fixture("mcp_model_task.json")["task"], fixture("mcp_model_asset.json")
        plan = self.adapter.plan(self.job("character"))
        entry = usage.log_call("tripo", plan["cost"], plan["cost"], env=self.env, operation="image_to_3d")
        out = self.dir / "warden"

        def fetch(url, path):
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            Path(path).write_bytes(b"glb")
            return Path(path)
        with mock.patch.object(base, "fetch", side_effect=fetch) as got:
            found = self.adapter.record({
                "operation": "image-to-3d", "task_id": task["task_id"], "model": plan["model"],
                "model_id": task["model_ids"][0], "settings": plan["mcp"]["arguments"], "model_url": asset["model_url"],
                "out": out, "cost": plan["cost"], "actual": 25, "reference": self.reference, "prompt": "warden",
                "entry": entry})
        got.assert_called_once_with("https://tripo-data.example.invalid/synthetic/model.glb", out / "warden.glb")
        data = json.loads((out / "provenance.json").read_text(encoding="utf-8"))
        self.assertEqual((data["provider"], data["model_version"], data["task_id"], data["estimated_cost"],
                          data["actual_cost"], data["unit"]), ("tripo", "v3.1-hd", task["task_id"], 25, 25, "credits"))
        self.assertEqual(data["reference"], self.reference)
        self.assertEqual((data["settings"]["model_id"], data["settings"]["face_limit"]), (MODEL_ID, 2500))
        self.assertNotIn("image_key", data["settings"])
        self.assertEqual((data["operation"], data["file"]), ("image-to-3d", "warden.glb"))
        self.assertEqual((found["source"], found["model"], found["task_id"]), ("Tripo AI", "v3.1-hd", task["task_id"]))
        line = usage.entries(self.env)[0]
        self.assertEqual((line["task_id"], line["actual"], line["estimated"]), (task["task_id"], 25, 25))

    def test_tripo_rest_submit_uploads_posts_polls_and_fetches_through_the_mocks(self):
        task = fixture("rest_task.json")
        with mock.patch.object(tripo.ops, "upload", return_value="tok") as up, \
                mock.patch.object(base, "http", side_effect=[{"data": {"task_id": "t9"}}, task]) as http, \
                mock.patch.object(base, "fetch", return_value=self.dir / "asset" / "asset.glb") as got:
            result = self.adapter.submit({**self.job("prop"), "cost": 25})
        up.assert_called_once_with(str(self.image.resolve()), "k")
        self.assertEqual(http.call_args_list[0].args[:2][0], "https://api.tripo3d.ai/v2/openapi/task")
        self.assertEqual(http.call_args_list[0].args[1]["file"], {"type": "png", "file_token": "tok"})
        self.assertEqual(http.call_args_list[1].args[0], "https://api.tripo3d.ai/v2/openapi/task/t9")
        got.assert_called_once_with("https://tripo-data.example.invalid/synthetic/rest.glb",
                                    self.dir / "asset" / "asset.glb")
        self.assertEqual((result["task_id"], result["model"], result["operation"]), ("t9", "v3.1-hd", "image-to-3d"))
        with self.assertRaisesRegex(ProviderError, "MCP"):
            tripo.Tripo({}).submit(self.job("prop"))

    def test_tripo_text_to_3d_plan_has_no_mcp_block(self):
        plan = self.adapter.plan({"operation": "text-to-3d", "prompt": "x"})
        self.assertNotIn("mcp", plan)
        self.assertEqual(plan["cost"], 25)


if __name__ == "__main__":
    unittest.main()
