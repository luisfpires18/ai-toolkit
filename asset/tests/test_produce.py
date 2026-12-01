"""produce: one job through every stage for a recorded Meshy and Tripo result (synthetic meshes). Offline: urlopen
raises and the balances are mocked."""
import io
import json
import os
import shutil
import tempfile
import unittest
import urllib.request
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

import bmesh
import bpy
import numpy as np

from asset import cli, export, materials, palette, produce, reference, reset_scene
from asset.providers import meshy, tripo

REAL_BALANCE = meshy.Meshy.balance  # setUp mocks it; keyless tests need the real one
from test_autorig import figure


def texture(path, colours):
    """A 16x16 PNG, left half one colour, right half the other."""
    pixels = np.ones((16, 16, 4), dtype=np.float32)
    pixels[:, :8, :3], pixels[:, 8:, :3] = colours
    return palette.write(pixels, path)


def crate(path, albedo):
    """A 1 m cube off the origin, each face split 6x6 (flat, so LODs lose nothing), with an image texture; as GLB."""
    reset_scene()
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(1.0, 2.0, 0.7))
    obj = bpy.context.active_object
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bmesh.ops.subdivide_edges(bm, edges=bm.edges[:], cuts=5, use_grid_fill=True)
    bm.to_mesh(obj.data)
    bm.free()
    mat = materials.pbr("Wood", (1.0, 1.0, 1.0))
    node = mat.node_tree.nodes.new("ShaderNodeTexImage")
    node.image = bpy.data.images.load(str(albedo))
    mat.node_tree.links.new(node.outputs["Color"], materials.principled(mat).inputs["Base Color"])
    obj.data.materials.append(mat)
    return export.gltf(path, [obj])


class Produce(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp())
        image = texture(cls.dir / "ref.png", ((0.55, 0.35, 0.2), (0.3, 0.2, 0.1)))
        cls.reference = reference.record(image, "crate", "img-1", "tpose", cls.dir)[0]
        crate(cls.dir / "crate.glb", texture(cls.dir / "crate_albedo.png", ((0.5, 0.4, 0.3), (0.25, 0.2, 0.15))))
        reset_scene()
        export.gltf(cls.dir / "warden.glb", [figure(voxel=0.03)])
        (cls.dir / "character_budget.json").write_text(json.dumps({"max_triangles": 6000}))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def setUp(self):
        self.env = {"MESHY_API_KEY": "k", "TRIPO_API_KEY": "k", "AI_TOOLKITS_STATE": str(self.dir / "state")}
        for patcher in (mock.patch.object(urllib.request, "urlopen", side_effect=AssertionError("network")),
                        mock.patch.object(meshy.Meshy, "balance", return_value=1000),
                        mock.patch.object(tripo.Tripo, "balance", return_value=1000)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def job(self, folder, **fields):
        path = self.dir / f"{folder}.json"
        path.write_text(json.dumps({"name": "crate", "class": "prop", "reference": self.reference.name,
                                    "out": folder, **fields}))
        return path

    def run_job(self, folder, provider, **fields):
        model = {"meshy": "meshy-t2", "tripo": "v3.1-hd"}[provider]
        fields.setdefault("input", {"file": "crate.glb", "task_id": f"{provider}-1", "model": model})
        report = produce.produce(self.job(folder, provider=provider, **fields), self.env)
        return report, self.dir / folder

    def test_produce_meshy_and_tripo_run_every_stage_with_one_layout(self):
        runs = {p: self.run_job(f"{p}_crate", p) for p in ("meshy", "tripo")}
        layouts = {}
        for provider, (report, out) in runs.items():
            self.assertEqual(report["issues"], [], provider)
            self.assertEqual(report["status"], "PASS")
            self.assertEqual([s["name"] for s in report["stages"]], list(produce.STAGES))
            status = {s["name"]: s["status"] for s in report["stages"]}
            self.assertEqual({k for k, v in status.items() if v == "SKIP"}, {"plan", "rig", "animation"})
            layouts[provider] = sorted(p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file())
            self.assertEqual(json.loads((out / "source" / "provenance.json").read_text())["provider"], provider)
            self.assertEqual(json.loads((out / "report.json").read_text())["status"], "PASS")
        self.assertEqual(layouts["meshy"], layouts["tripo"])
        for want in ("metrics.json", "report.json", "source/provenance.json", "export/crate.fbx", "export/crate.json",
                     "export/crate_albedo.png", "renders/crate_front.png", "renders/crate_three_quarter.png"):
            self.assertIn(want, layouts["meshy"])
        metrics = json.loads((runs["meshy"][1] / "metrics.json").read_text())
        self.assertEqual(metrics["texture"], {"map": "base_color", "size": [256, 256]})
        self.assertEqual(set(metrics["palette"]), {"gain", "hue_shift_degrees", "before", "after"})
        self.assertEqual(len(metrics["lods"]), 2)

        # switching provider changes only the adapter and recipe stages
        rows = {p: r["stages"] for p, (r, _) in runs.items()}
        shared = {p: [(s["name"], s["status"], s["notes"], s["issues"]) for s in r if not s["provider_specific"]]
                  for p, r in rows.items()}
        self.assertEqual(shared["meshy"], shared["tripo"])
        differ = [m["name"] for m, t in zip(rows["meshy"], rows["tripo"]) if m != t]
        self.assertTrue(differ)
        self.assertEqual(set(differ) - set(produce.PROVIDER_STAGES), set())
        self.assertEqual([s["name"] for s in rows["meshy"] if s["provider_specific"]], ["plan", "record", "correct"])

    def test_produce_refuses_an_unlicensed_route_in_a_commercial_game_before_any_stage(self):
        game = self.dir / "game"
        (game / ".git").mkdir(parents=True, exist_ok=True)
        (game / ".ai").mkdir(exist_ok=True)
        (game / ".ai" / "PROJECT.md").write_text("commercial: true\nlicence_routes: meshy/free\n")
        job = game / "job.json"
        job.write_text(json.dumps({"name": "crate", "class": "prop", "reference": f"../{self.reference.name}",
                                   "provider": "meshy", "out": "licence"}))
        report = produce.produce(job, self.env)
        self.assertEqual(report["status"], "FAIL")
        self.assertTrue(report["issues"][0].startswith("licence: route meshy/free is unknown"), report["issues"])
        self.assertEqual(report["stages"], [])
        self.assertFalse((game / "licence" / "plan.json").exists())

    def test_produce_rerun_writes_identical_metrics(self):
        report, out = self.run_job("rerun", "meshy")
        self.assertEqual(report["status"], "PASS", report["issues"])
        first = (out / "metrics.json").read_bytes()
        self.assertEqual(self.run_job("rerun", "meshy")[0]["status"], "PASS")
        self.assertEqual((out / "metrics.json").read_bytes(), first)

    def test_produce_without_input_writes_the_plan_and_waits(self):
        report = produce.produce(self.job("wait", provider="tripo"), self.env)
        self.assertEqual((report["status"], report["issues"]), ("WAIT", []))
        self.assertEqual([s["name"] for s in report["stages"]], ["reference", "plan"])
        plan = json.loads((self.dir / "wait" / "plan.json").read_text())
        self.assertEqual(plan["mcp"]["tool"], "tripo_image_to_model")
        self.assertFalse((self.dir / "wait" / "metrics.json").exists())
        from asset import cli
        with mock.patch.dict(os.environ, self.env):
            self.assertEqual(cli.main(["produce", str(self.job("wait_cli", provider="meshy"))]), 0)
        self.assertTrue((self.dir / "wait_cli" / "plan.json").is_file())

    def test_produce_meshy_waits_without_a_key(self):
        with mock.patch.object(meshy.Meshy, "balance", REAL_BALANCE):  # the real one: None without a key
            report = produce.produce(self.job("wait_nokey", provider="meshy"),
                                     {"AI_TOOLKITS_STATE": self.env["AI_TOOLKITS_STATE"]})
        self.assertEqual((report["status"], report["issues"]), ("WAIT", []))
        plan = json.loads((self.dir / "wait_nokey" / "plan.json").read_text())
        self.assertEqual(plan["mcp"]["tool"], "meshy_image_to_3d")
        self.assertIsNone(plan["rest"])
        self.assertEqual(set(plan["billing"]), {"mcp", "rest"})

    def test_produce_polyhaven_plans_a_free_library_fetch_without_a_profile(self):
        report = produce.produce(self.job("ph", provider="polyhaven", asset_id="wooden_crate_01"), {})
        self.assertEqual((report["status"], report["issues"], report["provider"]), ("WAIT", [], "polyhaven"))
        plan = json.loads((self.dir / "ph" / "plan.json").read_text())
        self.assertEqual((plan["operation"], plan["cost"], plan["licence"]), ("library-fetch", 0, "CC0"))
        self.assertEqual((plan["search"], plan["asset_id"]), (["crate"], "wooden_crate_01"))
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"ASSET_PROVIDER": "meshy"}), redirect_stdout(out):  # the job's wins
            self.assertEqual(cli.main(["produce", str(self.job("ph_cli", provider="polyhaven"))]), 0)
        self.assertTrue(out.getvalue().startswith("WAIT: "), out.getvalue())
        plan = json.loads((self.dir / "ph_cli" / "plan.json").read_text())
        self.assertEqual((plan["provider"], plan["cost"], plan["asset_id"]), ("polyhaven", 0, None))

    def test_produce_refuses_a_changed_reference_and_no_provider(self):
        report = produce.produce(self.job("noprov"), {})
        self.assertIn("no asset provider set", report["issues"][0])
        bad = self.dir / "bad"
        bad.mkdir()
        image = texture(bad / "ref.png", ((0.1, 0.1, 0.1), (0.2, 0.2, 0.2)))
        ref = reference.record(image, "crate", "img-1", "tpose", bad)[0]
        texture(image, ((0.9, 0.1, 0.1), (0.2, 0.2, 0.2)))
        report = produce.produce(self.job("changed", provider="meshy", reference=str(ref)), self.env)
        self.assertEqual(report["status"], "FAIL")
        self.assertIn("changed since reference.json", report["issues"][0])
        self.assertEqual([s["name"] for s in report["stages"]], ["reference"])

    def test_produce_character_auto_rigs_and_passes_the_contract(self):
        report, out = self.run_job("warden", "meshy", input={"file": "warden.glb", "task_id": "m-2",
                                                             "model": "meshy-t2.5"},
                                   overrides={"contract": "character_budget.json"}, name="warden", **{"class": "character"})
        self.assertEqual(report["issues"], [])
        status = {s["name"]: s for s in report["stages"]}
        self.assertEqual(status["rig"]["data"]["source"], "autorig")
        self.assertEqual(status["animation"]["status"], "SKIP")
        self.assertIn("input has no texture: bake skipped", status["uv_bake"]["notes"])
        self.assertEqual(status["palette"]["status"], "SKIP")
        metrics = json.loads((out / "metrics.json").read_text())
        self.assertEqual(metrics["rig"]["bones"], 24)
        self.assertEqual(json.loads((out / "export" / "warden.json").read_text())["rig"]["bones"], 24)


if __name__ == "__main__":
    unittest.main()
