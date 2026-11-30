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


if __name__ == "__main__":
    unittest.main()
