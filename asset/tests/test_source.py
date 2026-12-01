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
from asset.providers import base, meshy, polyhaven, tripo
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
        with mock.patch.object(base, "http", net.http), mock.patch.object(base, "fetch", net.fetch), \
                mock.patch.object(base, "POLL", 0):
            return src.source(name, self.dir / "assets", self.registry, start=self.dir, **kwargs)

    def test_meshy_needs_yes(self):
        net = Net()
        issues, _ = self.run_source(net, env={"MESHY_API_KEY": "k"}, provider="meshy")
        self.assertIn("owner's yes", issues[0])
        self.assertFalse(self.registry.exists())
        self.assertFalse(any("text-to-3d" in c for c in net.calls), "no credit spent without yes")

    def test_meshy_with_yes_records_row(self):
        issues, report = self.run_source(Net(), env={"MESHY_API_KEY": "k"}, yes=True, provider="meshy")
        self.assertEqual(issues, [])
        self.assertTrue(report["file"].endswith("Tree_Oak.glb"))
        self.assertEqual(src.rows(self.registry)[0]["Source"], "MeshyAI")

    def test_meshy_run_writes_one_ledger_line(self):
        self.run_source(Net(), env={"MESHY_API_KEY": "secret-key"}, yes=True, provider="meshy")
        found = usage.entries()
        self.assertEqual(len(found), 1)
        self.assertEqual((found[0]["provider"], found[0]["estimated"], found[0]["actual"], found[0]["task_id"]),
                         ("meshy", 30, 30, "ref"))
        self.assertNotIn("secret-key", usage.ledger_path().read_text())

    def test_source_refuses_past_the_allowance_even_with_yes(self):
        self.allow(meshy=50)
        usage.log_call("meshy", 30, 30)
        net = Net()
        issues, _ = self.run_source(net, env={"MESHY_API_KEY": "k"}, yes=True, provider="meshy")
        self.assertIn("refused", issues[0])
        self.assertIn("allowance 50", issues[0])
        self.assertFalse(any("text-to-3d" in c for c in net.calls))
        self.assertEqual(len(usage.entries()), 1)

    def test_no_request_leaves_the_known_endpoints(self):
        net = Net()
        for provider in ("meshy", "tripo", "polyhaven"):
            self.run_source(net, env={"MESHY_API_KEY": "k", "TRIPO_API_KEY": "t"}, yes=True, provider=provider)
        with mock.patch.object(base, "http", net.http):
            src.balances({"MESHY_API_KEY": "k", "TRIPO_API_KEY": "t"})
        allowed = (meshy.MESHY, tripo.TRIPO, polyhaven.POLYHAVEN, src.ELEVENLABS)
        self.assertTrue(net.calls)
        for url in [c for c in net.calls if not c.startswith(("https://meshy/", "https://tripo/", "https://ph/"))]:
            self.assertTrue(url.startswith(allowed), url)
        hosts = {"api.meshy.ai", "api.tripo3d.ai", "api.polyhaven.com", "api.elevenlabs.io", "sketchfab.com",
                 "poly.pizza"}
        for path in [Path(src.__file__), *Path(base.__file__).parent.glob("*.py")]:
            for host in re.findall(r"https://([^/\"'{]+)", path.read_text()):
                self.assertIn(host, hosts, path)

    def test_usage_command_labels_and_fails_over_allowance(self):
        spec = importlib.util.spec_from_file_location("asset_cli", Path(src.__file__).parent / "cli.py")
        cli = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cli)
        usage.log_call("meshy", 30, 30)
        self.allow(meshy=20)
        report, out = self.dir / "usage.json", io.StringIO()
        with mock.patch.object(base, "http", Net().http), redirect_stdout(out):
            code = cli.main(["usage", "--report", str(report)])
        text = out.getvalue()
        self.assertEqual(code, 1)
        self.assertIn("estimated 30 (this machine)", text)
        self.assertIn("no API: check the provider's page", text)
        self.assertIn("FAIL: meshy: this machine's estimated 30", text)

    def test_source_meshy_run_writes_provenance_json(self):
        prompt = "low poly oak tree"
        self.run_source(Net(), env={"MESHY_API_KEY": "secret-key"}, yes=True, prompt=prompt, provider="meshy")
        data = json.loads((self.dir / "assets/Tree_Oak/provenance.json").read_text())
        self.assertEqual((data["provider"], data["task_id"], data["prompt"], data["licence"]),
                         ("meshy", "ref", prompt, "Meshy terms"))
        self.assertEqual((data["estimated_cost"], data["actual_cost"], data["unit"]), (30, 30, "credits"))
        self.assertIn("latest", data["model_version"])
        self.assertRegex(data["date"], r"^\d{4}-\d{2}-\d{2}$")
        self.assertRegex(data["toolkit"], r"^\d+\.\d+\.\d+")
        self.assertEqual((data["file"], len(data["sha256"])), ("Tree_Oak.glb", 64))
        self.assertNotIn("secret-key", json.dumps(data))

    def test_source_provider_tripo_uses_tripo_alone(self):
        net = Net()
        keys = {"MESHY_API_KEY": "k", "TRIPO_API_KEY": "t"}
        _, report = self.run_source(net, env=keys, yes=True, provider="tripo")
        self.assertEqual(report["source"], "Tripo AI")
        self.assertFalse(any("meshy" in c or "polyhaven" in c for c in net.calls), net.calls)
        self.assertEqual(json.loads((self.dir / "assets/Tree_Oak/provenance.json").read_text())["provider"], "tripo")

    def test_source_free_run_writes_no_provenance_json(self):
        issues, report = self.run_source(Net(), env={}, free=True)  # deprecated alias of provider="polyhaven"
        self.assertEqual((issues, report["provider"]), ([], "polyhaven"))
        self.assertFalse((self.dir / "assets/Tree_Oak/provenance.json").exists())

    def cli(self, *argv):
        spec = importlib.util.spec_from_file_location("asset_cli", Path(src.__file__).parent / "cli.py")
        cli = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cli)
        with redirect_stdout(io.StringIO()):
            return cli.main(["source", *argv, "--out", str(self.dir / "assets"), "--registry", str(self.registry)])

    def test_source_record_provider_writes_provenance_with_ledger_cost(self):
        entry = usage.log_call("tripo", 1, 1)
        usage.settle(entry, 2, "X")
        code = self.cli("Orc", "--record", "Tripo AI", "--licence", "Tripo terms", "--provider", "tripo",
                        "--task-id", "X", "--prompt", "an orc", "--model", "v3.0")
        data = json.loads((self.dir / "assets/Orc/provenance.json").read_text())
        self.assertEqual(code, 0)
        self.assertEqual((data["provider"], data["task_id"], data["prompt"], data["model_version"]),
                         ("tripo", "X", "an orc", "v3.0"))
        self.assertEqual((data["estimated_cost"], data["actual_cost"], data["licence"]), (1, 2, "Tripo terms"))
        self.assertEqual(src.rows(self.registry)[0]["Source"], "Tripo AI")

    def test_source_record_without_ledger_line_has_null_cost(self):
        self.cli("Orc", "--record", "Tripo AI", "--licence", "Tripo terms", "--provider", "tripo", "--task-id", "Y")
        data = json.loads((self.dir / "assets/Orc/provenance.json").read_text())
        self.assertEqual((data["estimated_cost"], data["actual_cost"], data["prompt"]), (None, None, None))

    def test_source_record_task_id_needs_provider(self):
        self.assertEqual(self.cli("Orc", "--record", "Tripo AI", "--licence", "x", "--task-id", "Y"), 1)
        self.assertFalse((self.dir / "assets/Orc").exists())

    def test_record_accepted_marks_the_ledger_line_and_unknown_task_fails(self):
        usage.settle(usage.log_call("tripo", 25, 25), 25, "X")
        args = ("Orc", "--record", "Tripo AI", "--licence", "t", "--provider", "tripo", "--accepted")
        self.assertEqual(self.cli(*args, "--task-id", "nope"), 1)
        self.assertEqual(self.cli(*args, "--task-id", "X"), 0)
        self.assertTrue(usage.entries()[0]["accepted"])
        self.assertEqual(self.cli("Orc", "--record", "x", "--licence", "t", "--accepted"), 1)

    def test_paid_run_records_operation_and_balances_and_usage_prints_euros(self):
        self.run_source(Net(), env={"MESHY_API_KEY": "k"}, yes=True, provider="meshy")
        line = usage.entries()[0]
        self.assertEqual((line["operation"], line["estimated"]), ("text_to_3d", 30))
        self.assertIsNotNone(line["balance_before"])
        self.assertTrue((self.dir / "state" / "balances.jsonl").exists())
        (self.dir / "state" / "plans.json").write_text(json.dumps(
            {"meshy": {"plan": "Pro", "eur_per_month": 20, "credits_per_period": 1000, "expires": "2999-01-01"}}))
        spec = importlib.util.spec_from_file_location("asset_cli", Path(src.__file__).parent / "cli.py")
        cli = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cli)
        out = io.StringIO()
        with mock.patch.object(base, "http", Net().http), redirect_stdout(out):
            cli.main(["usage"])
            cli.main(["usage", "reconcile"])
        self.assertIn("0.0200 EUR per credit", out.getvalue())
        self.assertIn("text_to_3d", out.getvalue())

    def test_source_meshy_out_of_credits_fails_without_fallback(self):
        net = Net(meshy=0)
        issues, report = self.run_source(net, env={"MESHY_API_KEY": "k", "TRIPO_API_KEY": "t"}, yes=True,
                                         provider="meshy")
        self.assertEqual(issues, ["MeshyAI: balance 0 below 30 credits"])
        self.assertNotIn("source", report)
        self.assertFalse(any("tripo" in c or "polyhaven" in c for c in net.calls), net.calls)
        self.assertFalse(self.registry.exists())
        self.assertEqual(usage.entries(), [])

    def test_free_cc0_when_no_keys(self):
        issues, report = self.run_source(Net(), env={}, processing="Blender", provider="polyhaven")
        self.assertEqual(issues, [])
        self.assertTrue((self.dir / "assets/Tree_Oak/textures/bark.jpg").exists())
        row = src.rows(self.registry)[0]
        self.assertEqual((row["Licence"], row["Processing"]), ("CC0", "Blender"))

    def test_no_cc0_match_asks_with_link(self):
        issues, report = self.run_source(Net(), name="Dragon_Statue", env={}, provider="polyhaven")
        self.assertIn("ask the owner", issues[0])
        self.assertIn("sketchfab.com", report["links"][0])
        self.assertFalse(self.registry.exists())

    def test_include_outside_folder_refused(self):
        net = Net()
        bad = {"gltf": {"1k": {"gltf": {"url": "u", "include": {"../../evil.py": {"url": "u"}}}}}}
        with mock.patch.object(base, "http", lambda url, data=None, key=None: bad), \
                mock.patch.object(base, "fetch", net.fetch):
            with self.assertRaises(ValueError):
                polyhaven.polyhaven_get("x", self.dir / "assets" / "x")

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
        self.assertEqual(len(issues), 3, issues)
        self.assertIn("Lamp.glb", issues[0])
        self.assertIn("lacks a source or licence", issues[1])
        self.assertIn("MeshyAI row Tree_Oak has no provenance.json", issues[2])
        src.record(registry, "Rock", "Free asset (Poly Haven: rock)", "CC0")
        src.record(registry, "Lamp", "MeshyAI", "Meshy terms")
        issues = src.provenance_issues(registry, [root / "assets"])  # paid rows without provenance.json
        self.assertEqual(len(issues), 2, issues)
        self.assertTrue(all("has no provenance.json" in i for i in issues))
        self.assertTrue(any("Tree_Oak" in i for i in issues) and any("Lamp" in i for i in issues))
        (root / "assets/Tree_Oak/provenance.json").write_text("{}")  # not a file that needs its own row
        (root / "assets/Lamp").mkdir()
        (root / "assets/Lamp/provenance.json").write_text("{}")
        self.assertEqual(src.provenance_issues(registry, [root / "assets"]), [])
        self.assertEqual(src.provenance_issues(root / "none.md", [root]), [f"no registry: {root / 'none.md'}"])


if __name__ == "__main__":
    unittest.main()
