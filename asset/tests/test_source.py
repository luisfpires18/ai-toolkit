"""asset source and provenance with the network mocked: no request leaves the machine, no credit is spent."""
import importlib.util
import io
import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from contextlib import redirect_stdout
from unittest import mock

from asset import source as src
from common import usage

POLYHAVEN = {"oak_tree_01": {"name": "Oak Tree 01", "tags": ["tree", "oak"], "categories": ["nature"]},
             "rock_02": {"name": "Rock 02", "tags": ["stone"], "categories": []}}


class Net:
    """Answers the Meshy, Tripo and Poly Haven URLs from canned replies and records every call."""

    def __init__(self, meshy=100, tripo=100):
        self.calls, self.meshy, self.tripo = [], meshy, tripo

    def http(self, url, data=None, key=None):
        self.calls.append(url)
        if url.endswith("/v1/balance"):
            return {"balance": self.meshy}
        if url.endswith("/v2/text-to-3d"):
            self.meshy -= 20 if data["mode"] == "preview" else 10
            return {"result": "pre" if data["mode"] == "preview" else "ref"}
        if "/v2/text-to-3d/" in url:
            return {"status": "SUCCEEDED", "model_urls": {"glb": "https://meshy/model.glb"}}
        if url.endswith("/user/balance"):
            return {"data": {"balance": self.tripo}}
        if url.endswith("/openapi/task"):
            return {"data": {"task_id": "t1"}}
        if "/openapi/task/" in url:
            return {"data": {"status": "success", "output": {"pbr_model": "https://tripo/model.glb"}}}
        if "assets?t=models" in url:
            return POLYHAVEN
        if "/files/" in url:
            return {"gltf": {"1k": {"gltf": {"url": "https://ph/oak.gltf",
                                             "include": {"textures/bark.jpg": {"url": "https://ph/bark.jpg"}}}}}}
        raise AssertionError(f"unexpected request {url}")

    def fetch(self, url, path):
        self.calls.append(url)
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_bytes(b"x")
        return Path(path)


class SourceTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.registry = self.dir / "assets.md"
        patch = mock.patch.dict(os.environ, {"AI_TOOLKITS_STATE": str(self.dir / "state")})
        patch.start()  # never the real home
        self.addCleanup(patch.stop)
        os.environ.pop("AI_TOOLKITS_ALLOWANCES", None)

    def allow(self, **limits):
        (self.dir / "state").mkdir(exist_ok=True)
        (self.dir / "state" / "allowances.json").write_text(json.dumps(limits))

    def run_source(self, net, name="Tree_Oak", **kwargs):
        with mock.patch.object(src, "http", net.http), mock.patch.object(src, "fetch", net.fetch), \
                mock.patch.object(src, "POLL", 0):
            return src.source(name, self.dir / "assets", self.registry, **kwargs)

    def test_meshy_needs_yes(self):
        net = Net()
        issues, _ = self.run_source(net, env={"MESHY_API_KEY": "k"})
        self.assertIn("owner's yes", issues[0])
        self.assertFalse(self.registry.exists())
        self.assertFalse(any("text-to-3d" in c for c in net.calls), "no credit spent without yes")

    def test_meshy_with_yes_records_row(self):
        issues, report = self.run_source(Net(), env={"MESHY_API_KEY": "k"}, yes=True)
        self.assertEqual(issues, [])
        self.assertTrue(report["file"].endswith("Tree_Oak.glb"))
        self.assertEqual(src.rows(self.registry)[0]["Source"], "MeshyAI")

    def test_meshy_run_writes_one_ledger_line(self):
        self.run_source(Net(), env={"MESHY_API_KEY": "secret-key"}, yes=True)
        found = usage.entries()
        self.assertEqual(len(found), 1)
        self.assertEqual((found[0]["provider"], found[0]["estimated"], found[0]["actual"], found[0]["task_id"]),
                         ("meshy", 30, 30, "ref"))
        self.assertNotIn("secret-key", usage.ledger_path().read_text())

    def test_source_refuses_past_the_allowance_even_with_yes(self):
        self.allow(meshy=50)
        usage.log_call("meshy", 30, 30)
        net = Net()
        issues, _ = self.run_source(net, env={"MESHY_API_KEY": "k"}, yes=True)
        self.assertIn("refused", issues[0])
        self.assertIn("allowance 50", issues[0])
        self.assertFalse(any("text-to-3d" in c for c in net.calls))
        self.assertEqual(len(usage.entries()), 1)

    def test_no_request_leaves_the_known_endpoints(self):
        net = Net()
        self.run_source(net, env={"MESHY_API_KEY": "k", "TRIPO_API_KEY": "t"}, yes=True)
        with mock.patch.object(src, "http", net.http):
            src.balances({"MESHY_API_KEY": "k", "TRIPO_API_KEY": "t"})
        allowed = (src.MESHY, src.TRIPO, src.POLYHAVEN, src.ELEVENLABS)
        self.assertTrue(net.calls)
        for url in [c for c in net.calls if "https://meshy/" not in c and "https://tripo/" not in c]:
            self.assertTrue(url.startswith(allowed), url)
        hosts = {"api.meshy.ai", "api.tripo3d.ai", "api.polyhaven.com", "api.elevenlabs.io", "sketchfab.com",
                 "poly.pizza"}
        for host in re.findall(r"https://([^/\"'{]+)", Path(src.__file__).read_text()):
            self.assertIn(host, hosts)

    def test_usage_command_labels_and_fails_over_allowance(self):
        spec = importlib.util.spec_from_file_location("asset_cli", Path(src.__file__).parent / "cli.py")
        cli = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cli)
        usage.log_call("meshy", 30, 30)
        self.allow(meshy=20)
        report, out = self.dir / "usage.json", io.StringIO()
        with mock.patch.object(src, "http", Net().http), redirect_stdout(out):
            code = cli.main(["usage", "--report", str(report)])
        text = out.getvalue()
        self.assertEqual(code, 1)
        self.assertIn("estimated 30 (this machine)", text)
        self.assertIn("no API: check the provider's page", text)
        self.assertIn("FAIL: meshy: this machine's estimated 30", text)

    def test_tripo_when_meshy_is_out_of_credits(self):
        issues, report = self.run_source(Net(meshy=0), env={"MESHY_API_KEY": "k", "TRIPO_API_KEY": "t"}, yes=True)
        self.assertEqual((issues, report["source"]), ([], "Tripo AI"))
        self.assertIn("balance 0", report["log"][0])

    def test_free_cc0_when_no_keys(self):
        issues, report = self.run_source(Net(), env={}, processing="Blender")
        self.assertEqual(issues, [])
        self.assertTrue((self.dir / "assets/Tree_Oak/textures/bark.jpg").exists())
        row = src.rows(self.registry)[0]
        self.assertEqual((row["Licence"], row["Processing"]), ("CC0", "Blender"))

    def test_no_cc0_match_asks_with_link(self):
        issues, report = self.run_source(Net(), name="Dragon_Statue", env={})
        self.assertIn("ask the owner", issues[0])
        self.assertIn("sketchfab.com", report["links"][0])
        self.assertFalse(self.registry.exists())

    def test_include_outside_folder_refused(self):
        net = Net()
        bad = {"gltf": {"1k": {"gltf": {"url": "u", "include": {"../../evil.py": {"url": "u"}}}}}}
        with mock.patch.object(src, "http", lambda url, data=None, key=None: bad), \
                mock.patch.object(src, "fetch", net.fetch):
            with self.assertRaises(ValueError):
                src.polyhaven_get("x", self.dir / "assets" / "x")

    def test_record_updates_row_and_keeps_issue(self):
        self.registry.write_text("# Assets\n\n| Name | Source | Processing | Licence | Issue |\n"
                                 "| Tree_Oak | ? | - | ? | #12 |\n| Rock | MeshyAI | - | Meshy terms | #3 |\n")
        src.record(self.registry, "Tree_Oak", "MeshyAI", "Meshy terms", "Blender")
        src.record(self.registry, "Bush", "Free asset (Poly Haven: bush)", "CC0")
        rows = {r["Name"]: r for r in src.rows(self.registry)}
        self.assertEqual((rows["Tree_Oak"]["Source"], rows["Tree_Oak"]["Issue"]), ("MeshyAI", "#12"))
        self.assertEqual(list(rows), ["Tree_Oak", "Rock", "Bush"])


class ProvenanceTest(unittest.TestCase):
    def test_gaps_and_pass(self):
        root = Path(tempfile.mkdtemp())
        files = ["assets/Tree_Oak/Tree_Oak.glb", "assets/Tree_Oak/textures/bark.png", "assets/Rock.fbx",
                 "assets/Rock.fbx.meta", "assets/.DS_Store", "assets/Lamp.glb"]
        for name in files:
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_bytes(b"x")
        registry = root / "assets.md"
        src.record(registry, "Tree_Oak", "MeshyAI", "Meshy terms")
        src.record(registry, "Rock", "Free asset", "?")
        issues = src.provenance_issues(registry, [root / "assets"])
        self.assertEqual(len(issues), 2, issues)
        self.assertIn("Lamp.glb", issues[0])
        self.assertIn("lacks a source or licence", issues[1])
        src.record(registry, "Rock", "Free asset (Poly Haven: rock)", "CC0")
        src.record(registry, "Lamp", "MeshyAI", "Meshy terms")
        self.assertEqual(src.provenance_issues(registry, [root / "assets"]), [])
        self.assertEqual(src.provenance_issues(root / "none.md", [root]), [f"no registry: {root / 'none.md'}"])


if __name__ == "__main__":
    unittest.main()
