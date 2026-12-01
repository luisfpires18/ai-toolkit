"""common/licences.py: the licence table, the project's commercial flag and the refusal before production use."""
import io
import json
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # the folder that holds common/
from common import licences  # noqa: E402

TABLE = {"routes": {
    "acme/api/pro": {"commercial": "allowed", "source": "https://acme.test/terms", "verified": "2026-12-01",
                     "owner_approved": "2026-12-01"},
    "acme/api/team": {"commercial": "allowed", "source": "https://acme.test/terms", "verified": "2026-12-01"},
    "acme/api/free": {"commercial": "refused", "source": "https://acme.test/terms", "verified": "2026-12-01"},
    "vague/app": {"commercial": "unknown", "source": "https://vague.test/terms", "verified": "2026-12-01"},
}}


class TableTest(unittest.TestCase):
    def test_every_real_entry_has_a_state_an_official_https_source_and_a_date(self):
        routes = licences.load()  # raises on a bad entry
        self.assertGreater(len(routes), 10)
        for route, entry in routes.items():
            self.assertIn(entry["commercial"], licences.STATES, route)
            self.assertTrue(entry["source"].startswith("https://"), route)
            self.assertRegex(entry["verified"], r"^\d{4}-\d{2}-\d{2}$", route)

    def test_routes_the_owner_must_decide_are_not_allowed(self):
        routes = licences.load()
        for route in ("lyria/gemini-api", "lyria/vertex-ai", "lyria/gemini-app", "flow-music", "elevenlabs/api/free"):
            self.assertNotEqual(routes[route]["commercial"], "allowed", route)

    def test_an_entry_without_source_or_date_is_refused(self):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        bad = folder / "licences.json"
        bad.write_text(json.dumps({"routes": {"x": {"commercial": "allowed", "source": "", "verified": "2026"}}}))
        with self.assertRaises(ValueError) as caught:
            licences.load(bad)
        self.assertIn("x needs commercial", str(caught.exception))


class CheckTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        (self.dir / ".git").mkdir()  # the repository root the PROJECT.md search stops at
        self.deep = self.dir / "Assets" / "Audio"
        self.deep.mkdir(parents=True)
        table = self.dir / "licences.json"
        table.write_text(json.dumps(TABLE), encoding="utf-8")
        patch = mock.patch.object(licences, "PATH", table)
        patch.start()
        self.addCleanup(patch.stop)

    def project(self, text):
        (self.dir / ".ai").mkdir(exist_ok=True)
        (self.dir / ".ai" / "PROJECT.md").write_text(text, encoding="utf-8")

    def test_outside_a_project_nothing_is_blocked(self):
        found, refused = licences.check("vague", self.deep)
        self.assertEqual((found["production"], found["commercial"], refused), (False, "unknown", None))

    def test_a_non_commercial_project_is_not_blocked(self):
        self.project("- **commercial:** `false`\n")
        self.assertIsNone(licences.check("acme", self.deep, "acme/api/free")[1])

    def test_a_commercial_project_refuses_unknown_and_refused_routes(self):
        self.project("commercial: true\nlicence_routes: vague/app, acme/api/free\n")
        for provider in ("vague", "acme"):
            refused = licences.check(provider, self.deep)[1]
            self.assertTrue(refused.startswith("licence: route "), refused)
            self.assertIn("refused for commercial project", refused)
        self.assertIn("is unknown for commercial use", licences.check("vague", self.deep)[1])

    def test_a_missing_commercial_line_counts_as_commercial(self):
        self.project("asset_provider: meshy\n")
        found, refused = licences.check("vague", self.deep, "vague/app")
        self.assertTrue(found["production"])
        self.assertIsNotNone(refused)

    def test_an_allowed_route_passes_in_a_commercial_project(self):
        self.project("- **commercial:** `true`\n- **licence_routes:** `acme/api/pro`\n")
        found, refused = licences.check("ACME", self.deep)
        self.assertEqual((found["route"], found["commercial"], refused), ("acme/api/pro", "allowed", None))

    def test_allowed_terms_without_the_owners_approval_are_refused(self):
        self.project("commercial: true\nlicence_routes: acme/api/team\n")
        refused = licences.check("acme", self.deep)[1]
        self.assertIn("allowed by its terms", refused)
        self.assertIn("not owner_approved", refused)

    def test_no_real_entry_is_owner_approved_by_this_toolkit(self):
        with mock.patch.object(licences, "PATH", Path(licences.__file__).with_name("licences.json")):
            self.assertFalse([k for k, v in licences.load().items() if "owner_approved" in v])

    def test_a_flag_route_wins_over_the_project_line(self):
        self.project("commercial: true\nlicence_routes: acme/api/pro\n")
        self.assertIsNotNone(licences.check("acme", self.deep, "acme/api/free")[1])

    def test_no_route_for_a_tiered_provider_names_the_choices(self):
        self.project("commercial: true\n")
        refused = licences.check("acme", self.deep)[1]
        self.assertIn("no licence route for acme", refused)
        self.assertIn("acme/api/pro, acme/api/team, acme/api/free", refused)

    def test_a_route_missing_from_the_table_is_unknown(self):
        self.project("commercial: true\n")
        self.assertIn("is not a common/licences.json route of other", licences.check("other", self.deep, "other/x")[1])

    def test_another_providers_route_never_counts(self):
        self.project("commercial: true\n")
        found, refused = licences.check("vague", self.deep, "acme/api/pro")
        self.assertEqual(found["commercial"], "unknown")
        self.assertIn("is not a common/licences.json route of vague", refused)

    def test_record_issues_rechecks_only_records_with_a_licence_check(self):
        self.project("commercial: true\n")
        old = ("a/provenance.json", {"provider": "vague", "licence": "x"})  # an M1/M2 record: not rewritten
        new = ("b/provenance.json", {"provider": "vague", "licence_check": {"route": "vague/app"}})
        ok = ("c/provenance.json", {"provider": "acme", "licence_check": {"route": "acme/api/pro"}})
        issues = licences.record_issues([old, new, ok], self.deep)
        self.assertEqual(len(issues), 1)
        self.assertTrue(issues[0].endswith(": b/provenance.json"), issues)

    def test_command_prints_one_fail_line(self):
        self.project("commercial: true\n")
        args = mock.Mock(provider="vague", route=None, project=str(self.deep), report=str(self.dir / "r.json"))
        out = io.StringIO()
        with redirect_stdout(out):
            code = licences.command(args, lambda name, issues, data, path: print(issues[0] if issues else "PASS")
                                    or (1 if issues else 0))
        self.assertEqual(code, 1)
        self.assertTrue(out.getvalue().startswith("licence: route vague/app is unknown"))


if __name__ == "__main__":
    unittest.main()
