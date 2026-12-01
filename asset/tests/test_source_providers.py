"""The owner's provider choice for asset source: resolution order, no default, no fallback. Every request is mocked."""
import io
import importlib.util
import json
import os
import tempfile
import unittest
import urllib.request
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from asset import source as src
from asset import providers
from asset.providers import base
from common import licences, usage
from test_source import Net  # the tests folder is the discovery top level


class ResolveTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        (self.dir / ".git").mkdir()  # the repository root the PROJECT.md search stops at
        self.deep = self.dir / "games" / "rts"
        self.deep.mkdir(parents=True)

    def project(self, folder, text):
        (folder / ".ai").mkdir(parents=True, exist_ok=True)
        (folder / ".ai" / "PROJECT.md").write_text(text, encoding="utf-8")

    def test_source_provider_precedence_flag_env_project(self):
        self.project(self.dir, "# Project\n\n- **asset_provider:** `polyhaven`\n")
        env = {"ASSET_PROVIDER": "tripo"}
        self.assertEqual(providers.resolve("meshy", env, self.deep), ("meshy", "--provider"))
        self.assertEqual(providers.resolve(None, env, self.deep), ("tripo", "ASSET_PROVIDER"))
        name, where = providers.resolve(None, {}, self.deep)
        self.assertEqual((name, Path(where)), ("polyhaven", self.dir / ".ai" / "PROJECT.md"))

    def test_source_project_search_stops_at_the_repository_root(self):
        outside = self.dir / "inner"
        (outside / ".git").mkdir(parents=True)
        self.project(self.dir, "asset_provider: tripo\n")
        self.assertEqual(providers.project_provider(outside), (None, None))
        self.project(self.deep, "no provider line here\n")  # a PROJECT.md without the line: keep searching up
        self.assertEqual(providers.project_provider(self.deep)[0], "tripo")

    def test_source_none_set_names_the_three_places(self):
        with self.assertRaises(ValueError) as caught:
            providers.resolve(None, {}, self.deep)
        for place in ("--provider", "ASSET_PROVIDER", ".ai/PROJECT.md"):
            self.assertIn(place, str(caught.exception))

    def test_source_unknown_provider_names_where_it_came_from(self):
        with self.assertRaises(ValueError) as caught:
            providers.resolve(None, {"ASSET_PROVIDER": "sketchfab"}, self.deep)
        self.assertIn("'sketchfab' from ASSET_PROVIDER", str(caught.exception))


class SourceProviderTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        (self.dir / ".git").mkdir()
        self.registry = self.dir / "assets.md"
        keep = {k: v for k, v in os.environ.items() if k not in ("ASSET_PROVIDER", "MESHY_API_KEY", "TRIPO_API_KEY")}
        patch = mock.patch.dict(os.environ, {**keep, "AI_TOOLKITS_STATE": str(self.dir / "state")}, clear=True)
        patch.start()  # never the real home, keys or provider choice
        self.addCleanup(patch.stop)
        self.requests = []
        def refuse(request, *args, **kwargs):  # every copy of base.http and base.fetch ends here
            self.requests.append(getattr(request, "full_url", request))
            raise AssertionError(f"network request {self.requests[-1]}")
        guard = mock.patch.object(urllib.request, "urlopen", refuse)
        guard.start()
        self.addCleanup(guard.stop)

    def cli(self, *argv):
        spec = importlib.util.spec_from_file_location("asset_cli", Path(src.__file__).parent / "cli.py")
        cli = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cli)
        out, report = io.StringIO(), self.dir / "report.json"
        cwd = os.getcwd()
        os.chdir(self.dir)  # the .ai/PROJECT.md search starts here
        try:
            with redirect_stdout(out):
                code = cli.main(["source", *argv, "--out", str(self.dir / "assets"), "--registry", str(self.registry),
                                 "--report", str(report)])
        finally:
            os.chdir(cwd)
        return code, out.getvalue()

    def test_source_cli_without_provider_exits_1_naming_the_three_places(self):
        code, out = self.cli("Tree_Oak")
        self.assertEqual(code, 1)
        for place in ("--provider", "ASSET_PROVIDER", ".ai/PROJECT.md"):
            self.assertIn(place, out)
        self.assertEqual(self.requests, [])
        self.assertFalse(self.registry.exists())

    def test_source_cli_tripo_without_key_fails_naming_tripo_and_asks_no_one(self):
        os.environ["MESHY_API_KEY"] = "k"  # a usable Meshy key must not be tried
        code, out = self.cli("Tree_Oak", "--provider", "tripo", "--yes")
        self.assertEqual((code, out.strip()), (1, "FAIL: Tripo AI: TRIPO_API_KEY not set"))
        self.assertEqual(self.requests, [])

    def test_source_tripo_without_key_requests_nothing_on_the_mocked_log(self):
        net = Net()
        with mock.patch.object(base, "http", net.http), mock.patch.object(base, "fetch", net.fetch):
            issues, _ = src.source("Tree_Oak", self.dir / "assets", self.registry, env={"MESHY_API_KEY": "k"},
                                   yes=True, provider="tripo", start=self.dir)
        self.assertEqual(issues, ["Tripo AI: TRIPO_API_KEY not set"])
        self.assertEqual(net.calls, [])

    def test_source_provider_error_names_it_and_does_not_switch(self):
        net = Net()
        def broken(url, data=None, key=None):
            net.calls.append(url)
            if url.endswith("/openapi/task"):
                raise OSError("503")
            return net.http(url, data, key)
        with mock.patch.object(base, "http", broken), mock.patch.object(base, "fetch", net.fetch):
            issues, _ = src.source("Tree_Oak", self.dir / "assets", self.registry,
                                   env={"MESHY_API_KEY": "k", "TRIPO_API_KEY": "t"}, yes=True, provider="tripo",
                                   start=self.dir)
        self.assertEqual(issues, ["Tripo AI: OSError: 503"])
        self.assertFalse(any("meshy" in c or "polyhaven" in c for c in net.calls), net.calls)
        self.assertFalse(self.registry.exists())

    def test_source_free_conflicting_with_a_paid_provider_fails(self):
        code, out = self.cli("Tree_Oak", "--free", "--provider", "meshy")
        self.assertEqual((code, out.strip()), (1, "FAIL: --free means --provider polyhaven, not meshy"))

    def test_source_record_keeps_m1_files_unchanged(self):
        m1_registry = ("# Assets\n\n| Name | Source | Processing | Licence | Issue |\n|---|---|---|---|---|\n"
                       "| Rock | MeshyAI | - | Meshy terms | #3 |\n")
        self.registry.write_text(m1_registry, encoding="utf-8")
        rock = self.dir / "assets" / "Rock" / "provenance.json"
        rock.parent.mkdir(parents=True)
        rock.write_text('{"provider": "meshy"}\n', encoding="utf-8")
        entry = usage.log_call("tripo", 1, 1)
        usage.settle(entry, 2, "X")
        code, _ = self.cli("Orc", "--record", "Tripo AI", "--licence", "Tripo terms", "--provider", "tripo",
                           "--task-id", "X")
        self.assertEqual(code, 0)
        self.assertEqual(self.registry.read_text(encoding="utf-8"),
                         m1_registry + "| Orc | Tripo AI | - | Tripo terms | - |\n")
        self.assertEqual(rock.read_text(encoding="utf-8"), '{"provider": "meshy"}\n')
        data = json.loads((self.dir / "assets/Orc/provenance.json").read_text())
        self.assertEqual(list(data), ["provider", "model_version", "task_id", "prompt", "estimated_cost", "actual_cost",
                                      "unit", "licence", "date", "toolkit", "file", "sha256", "licence_check"])
        self.assertEqual((data["model_version"], data["estimated_cost"], data["actual_cost"]),
                         ("default (text_to_model)", 1, 2))

    def test_source_record_polyhaven_writes_the_row_without_provenance(self):
        code, _ = self.cli("Bush", "--record", "Free asset (Poly Haven: bush)", "--licence", "CC0",
                           "--provider", "polyhaven")
        self.assertEqual(code, 0)
        self.assertEqual(src.rows(self.registry)[0]["Licence"], "CC0")
        self.assertFalse((self.dir / "assets/Bush/provenance.json").exists())


def approve(folder, *routes):
    """A patch of common/licences.json with owner_approved on routes (the owner's step), in a copy under folder."""
    table = json.loads(licences.PATH.read_text(encoding="utf-8"))
    for route in routes:
        table["routes"][route]["owner_approved"] = "2026-12-01"
    path = Path(folder) / "licences.json"
    path.write_text(json.dumps(table), encoding="utf-8")
    return mock.patch.object(licences, "PATH", path)


class LicenceTest(unittest.TestCase):
    """A commercial game: .ai/PROJECT.md in the temp repository root, where cli() runs."""
    setUp, cli = SourceProviderTest.setUp, SourceProviderTest.cli

    def game(self, routes=""):
        (self.dir / ".ai").mkdir(exist_ok=True)
        (self.dir / ".ai" / "PROJECT.md").write_text(f"- **commercial:** `true`\n{routes}", encoding="utf-8")

    def test_source_refuses_a_provider_without_a_route_before_any_request(self):
        self.game()
        net = Net()
        with mock.patch.object(base, "http", net.http), mock.patch.object(base, "fetch", net.fetch):
            issues, report = src.source("Tree_Oak", self.dir / "assets", self.registry, env={"MESHY_API_KEY": "k"},
                                        yes=True, provider="meshy", start=self.dir)
        self.assertTrue(issues[0].startswith("licence: no licence route for meshy"), issues)
        self.assertEqual((net.calls, self.requests), ([], []))
        self.assertFalse(self.registry.exists() or (self.dir / "assets").exists())

    def test_source_cli_prints_the_licence_fail_line(self):
        self.game("licence_routes: tripo/api/free\n")
        code, out = self.cli("Tree_Oak", "--provider", "tripo", "--yes")
        self.assertEqual(code, 1)
        self.assertTrue(out.startswith("FAIL: licence: route tripo/api/free is unknown for commercial use"), out)
        self.assertEqual(self.requests, [])

    def test_source_record_refuses_before_the_row(self):
        self.game("licence_routes: meshy/free\n")
        code, out = self.cli("Orc", "--record", "Meshy", "--licence", "Meshy terms", "--provider", "meshy")
        self.assertEqual(code, 1)
        self.assertIn("licence: route meshy/free is unknown", out)
        self.assertFalse(self.registry.exists() or (self.dir / "assets").exists())

    def test_source_allowed_route_passes_and_stores_the_verdict(self):
        self.game("licence_routes: tripo/api/pro\n")
        entry = usage.log_call("tripo", 1, 1)
        usage.settle(entry, 2, "X")
        with approve(self.dir, "tripo/api/pro", "polyhaven"):
            code, out = self.cli("Orc", "--record", "Tripo AI", "--licence", "Tripo terms", "--provider", "tripo",
                                 "--task-id", "X")
            self.assertEqual((code, out.strip()), (0, "PASS"))
        stored = json.loads((self.dir / "assets/Orc/provenance.json").read_text())["licence_check"]
        self.assertEqual((stored["route"], stored["commercial"]), ("tripo/api/pro", "allowed"))
        net = Net()
        with mock.patch.object(base, "http", net.http), mock.patch.object(base, "fetch", net.fetch), \
                approve(self.dir, "polyhaven"):
            issues, _ = src.source("Tree_Oak", self.dir / "assets", self.registry, provider="polyhaven",
                                   start=self.dir)  # the provider's only route: no licence_routes entry needed
        self.assertEqual(issues, [])

    def test_provenance_keeps_m1_records_and_fails_a_stored_unlicensed_route(self):
        self.game()
        self.registry.write_text("| Name | Source | Processing | Licence | Issue |\n|---|---|---|---|---|\n"
                                 "| Rock | MeshyAI | - | Meshy terms | #3 |\n", encoding="utf-8")
        rock = self.dir / "assets" / "Rock"
        rock.mkdir(parents=True)
        (rock / "rock.glb").write_bytes(b"glb")
        (rock / "provenance.json").write_text('{"provider": "meshy"}\n', encoding="utf-8")  # M1: no licence_check
        argv = ["provenance", str(self.dir / "assets"), "--registry", str(self.registry)]
        code, out = self.run_cli(argv)
        self.assertEqual((code, out.strip()), (0, "PASS"))
        stored = {"provider": "meshy", "licence_check": {"route": "meshy/free"}}
        (rock / "provenance.json").write_text(json.dumps(stored))
        code, out = self.run_cli(argv)
        self.assertEqual(code, 1)
        self.assertIn("licence: route meshy/free is unknown", out)

    def run_cli(self, argv):
        spec = importlib.util.spec_from_file_location("asset_cli", Path(src.__file__).parent / "cli.py")
        cli = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cli)
        out, cwd = io.StringIO(), os.getcwd()
        os.chdir(self.dir)
        try:
            with redirect_stdout(out):
                code = cli.main([*argv, "--report", str(self.dir / "report.json")])
        finally:
            os.chdir(cwd)
        return code, out.getvalue()


if __name__ == "__main__":
    unittest.main()
