"""common.providers: per-category provider choice, Issue > Milestone > .ai/PROJECT.md. Temp folders; no network."""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from common import providers  # noqa: E402

CATS = ("music", "sfx", "voice", "ambience")


class ProvidersTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        (self.root / ".git").mkdir()  # the search stops here

    def project(self, line):
        (self.root / ".ai").mkdir(exist_ok=True)
        (self.root / ".ai" / "PROJECT.md").write_text(f"# Game\n{line}\n", encoding="utf-8")

    def resolve(self, category, issue=None, milestone=None):
        return providers.resolve("audio_provider", category, CATS, issue, milestone, self.root)

    def test_unset_category_fails(self):
        with self.assertRaisesRegex(ValueError, "^no audio_provider for music$"):
            self.resolve("music")
        self.project("audio_provider: {sfx: elevenlabs}")
        with self.assertRaisesRegex(ValueError, "^no audio_provider for music$"):
            self.resolve("music")

    def test_project_map_and_single_value(self):
        self.project("audio_provider: {music: lyria, sfx: elevenlabs, voice: elevenlabs, ambience: elevenlabs}")
        self.assertEqual(self.resolve("music")[0], "lyria")
        self.assertEqual(self.resolve("ambience"), ("elevenlabs", str(self.root / ".ai" / "PROJECT.md")))
        self.project("- audio_provider: `ElevenLabs`")
        self.assertEqual({c: self.resolve(c)[0] for c in CATS}, dict.fromkeys(CATS, "elevenlabs"))

    def test_issue_over_milestone_over_project_per_category(self):
        self.project("audio_provider: elevenlabs")
        milestone = {"music": "lyria", "voice": "lyria"}
        self.assertEqual(self.resolve("music", None, milestone), ("lyria", "milestone"))
        self.assertEqual(self.resolve("music", "music: elevenlabs", milestone), ("elevenlabs", "issue"))
        self.assertEqual(self.resolve("voice", {"music": "elevenlabs"}, milestone), ("lyria", "milestone"))
        self.assertEqual(self.resolve("sfx", {"music": "elevenlabs"}, milestone)[0], "elevenlabs")  # PROJECT

    def test_bad_values_raise(self):
        for bad in ({"drums": "lyria"}, "{drums: lyria}", "a b", "{}"):
            with self.assertRaises(ValueError, msg=bad):
                self.resolve("music", bad)
        with self.assertRaisesRegex(ValueError, "unknown category"):
            self.resolve("drums")

    def test_project_value_stops_at_repository_root(self):
        inner = self.root / "game"
        (inner / ".git").mkdir(parents=True)
        self.project("audio_provider: lyria")
        self.assertEqual(providers.project_value("audio_provider", inner), (None, None))
        self.assertEqual(providers.project_value("audio_provider", self.root)[0], "lyria")


if __name__ == "__main__":
    unittest.main()
