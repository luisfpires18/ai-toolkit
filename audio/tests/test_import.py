"""audio/cli.py import and provenance. Needs ffmpeg to make a test tone; AI_TOOLKITS_STATE points at a temp dir."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # the folder that holds audio/ and common/
from audio.tests.test_audio import SKIP, TOOLS, cli_run, digest, tone  # noqa: E402
from common import licences  # noqa: E402

def approve(folder, *routes):
    """A patch of common/licences.json with owner_approved on routes (the owner's step), in a copy under folder."""
    table = json.loads(licences.PATH.read_text(encoding="utf-8"))
    for route in routes:
        table["routes"][route]["owner_approved"] = "2026-12-01"
    path = Path(folder) / "licences.json"
    path.write_text(json.dumps(table), encoding="utf-8")
    return mock.patch.object(licences, "PATH", path)



@unittest.skipUnless(TOOLS, SKIP)
class ImportTest(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        patch = mock.patch.dict(os.environ, {"AI_TOOLKITS_STATE": str(self.folder / "state")})
        patch.start()
        self.addCleanup(patch.stop)
        self.source = tone(self.folder / "line.wav")
        self.dest, self.registry = self.folder / "audio", self.folder / "assets.md"

    def run_import(self, *extra, licence="ElevenLabs Starter, commercial"):
        return cli_run("import", self.source, "--source", "elevenlabs", "--licence", licence, "--dest", self.dest,
                       "--registry", self.registry, *extra)

    def test_empty_or_unknown_licence_exits_1_and_copies_nothing(self):
        for licence in ("", "unknown"):
            code, line, _ = self.run_import(licence=licence)
            self.assertEqual(code, 1)
            self.assertTrue(line.startswith("FAIL"))
        self.assertFalse(self.dest.exists() or self.registry.exists())

    def test_import_copies_records_and_leaves_the_original_unchanged(self):
        before = digest(self.source)
        code, line, _ = self.run_import("--voice-id", "v1", "--prompt", "hello", "--issue", "7")
        self.assertEqual((code, line), (0, "PASS"))
        self.assertEqual(digest(self.source), before)
        self.assertEqual(digest(self.dest / "line.wav"), before)
        record = json.loads((self.dest / "line.wav.provenance.json").read_text())
        self.assertEqual((record["source"], record["voice_id"], record["sha256"], record["issue"]),
                         ("elevenlabs", "v1", before, "7"))
        self.assertIn("| line | elevenlabs | - | ElevenLabs Starter, commercial | -", self.registry.read_text())

    def test_elevenlabs_characters_add_one_ledger_line_with_actual(self):
        self.run_import("--characters", "120")
        lines = (self.folder / "state" / "usage.jsonl").read_text().splitlines()
        self.assertEqual(len(lines), 1)
        entry = json.loads(lines[0])
        self.assertEqual((entry["provider"], entry["actual"]), ("elevenlabs", 120))

    def test_provenance_fails_on_a_file_without_a_record(self):
        self.assertEqual(cli_run("provenance", self.folder)[0], 1)
        self.run_import()
        self.assertEqual(cli_run("provenance", self.dest)[:2], (0, "PASS"))
        (self.dest / "line.wav.provenance.json").unlink()
        code, line, _ = cli_run("provenance", self.dest)
        self.assertEqual(code, 1)
        self.assertIn("no provenance record", line)


@unittest.skipUnless(TOOLS, SKIP)
class LicenceTest(unittest.TestCase):
    """A commercial game (.ai/PROJECT.md above --dest) and common/licences.json, with every request refused."""

    def setUp(self):
        self.game = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.game, ignore_errors=True)
        (self.game / ".git").mkdir()
        (self.game / ".ai").mkdir()
        (self.game / ".ai" / "PROJECT.md").write_text("- **commercial:** `true`\n", encoding="utf-8")
        for patch in (mock.patch.dict(os.environ, {"AI_TOOLKITS_STATE": str(self.game / "state")}),
                      mock.patch("urllib.request.urlopen", side_effect=AssertionError("network request"))):
            patch.start()
            self.addCleanup(patch.stop)
        (self.game / "made").mkdir()
        self.source = tone(self.game / "made" / "line.wav")
        self.dest, self.registry = self.game / "Assets" / "Audio", self.game / "assets.md"

    def run_import(self, source, *extra):
        return cli_run("import", self.source, "--source", source, "--licence", "terms of the route", "--dest",
                       self.dest, "--registry", self.registry, *extra)

    def test_an_unknown_route_is_refused_before_any_copy(self):
        code, line, report = self.run_import("lyria", "--route", "lyria/gemini-app")
        self.assertEqual(code, 1)
        self.assertTrue(line.startswith("FAIL: licence: route lyria/gemini-app is unknown for commercial use"), line)
        self.assertEqual(report["licence_check"]["commercial"], "unknown")
        self.assertFalse(self.dest.exists() or self.registry.exists() or (self.game / "state").exists())

    def test_a_tiered_provider_without_a_declared_route_is_refused(self):
        code, line, _ = self.run_import("elevenlabs")
        self.assertEqual(code, 1)
        self.assertIn("no licence route for elevenlabs", line)
        self.assertFalse(self.dest.exists())

    def test_an_allowed_route_imports_and_keeps_the_verdict(self):
        (self.game / ".ai" / "PROJECT.md").write_text("commercial: true\nlicence_routes: elevenlabs/api/creator\n")
        self.assertIn("not owner_approved", self.run_import("elevenlabs")[1])  # the terms alone are not enough
        self.assertFalse(self.dest.exists())
        with approve(self.game, "elevenlabs/api/creator"):
            self.assertEqual(self.run_import("elevenlabs")[:2], (0, "PASS"))
        record = json.loads((self.dest / "line.wav.provenance.json").read_text())
        self.assertEqual((record["licence_check"]["route"], record["licence_check"]["owner_approved"]),
                         ("elevenlabs/api/creator", "2026-12-01"))
        with approve(self.game, "elevenlabs/api/creator"):
            self.assertEqual(cli_run("provenance", self.dest)[:2], (0, "PASS"))

    def test_an_older_record_without_a_verdict_still_validates(self):
        self.dest.mkdir(parents=True)
        shutil.copy2(self.source, self.dest / "old.wav")
        (self.dest / "old.wav.provenance.json").write_text(json.dumps({"source": "lyria", "licence": "M2 import"}))
        self.assertEqual(cli_run("provenance", self.dest)[:2], (0, "PASS"))

    def test_provenance_fails_on_a_stored_route_that_is_not_allowed(self):
        self.dest.mkdir(parents=True)
        shutil.copy2(self.source, self.dest / "song.wav")
        (self.dest / "song.wav.provenance.json").write_text(json.dumps(
            {"source": "lyria", "licence": "x", "licence_check": {"route": "lyria/gemini-app"}}))
        code, line, _ = cli_run("provenance", self.dest)
        self.assertEqual(code, 1)
        self.assertIn("lyria/gemini-app is unknown", line)


if __name__ == "__main__":
    unittest.main()
