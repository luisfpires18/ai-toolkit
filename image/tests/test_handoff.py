"""image/cli.py handoff and import: provider resolution, the WAIT: request and the licence-checked import. Offline:
urlopen is patched to raise, so any network call fails the test."""
import contextlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # the folder that holds image/ and common/
from common import licences  # noqa: E402
from image import cli, handoff  # noqa: E402


def run(*argv):
    """(exit code, printed output) of the CLI run in process, with every network call refused."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out), \
            mock.patch("urllib.request.urlopen", side_effect=AssertionError("network call in a test")):
        code = cli.main([str(a) for a in argv])
    return code, out.getvalue().strip()


class Base(unittest.TestCase):

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        (self.dir / ".git").mkdir()  # the PROJECT.md search stops here, never in the folders above
        Image.new("RGBA", (8, 8), (200, 40, 40, 255)).save(self.dir / "ref.png")
        self.report = self.dir / "report.json"

    def project(self, text):
        (self.dir / ".ai").mkdir(exist_ok=True)
        (self.dir / ".ai" / "PROJECT.md").write_text(text, encoding="utf-8")

    def job(self, **extra):
        job = {"name": "hero", "prompt": "a knight, side view", "size": "64x64", "target": "art/hero.png",
               "references": ["ref.png"], "style_notes": "pixel art, 4 colours", **extra}
        path = self.dir / "job.json"
        path.write_text(json.dumps(job), encoding="utf-8")
        return path

    def handoff(self, **extra):
        return run("handoff", self.job(**extra), "--report", self.report)

    def request(self):
        return json.loads((self.dir / "hero" / "request.json").read_text(encoding="utf-8"))


class HandoffTest(Base):

    def test_unset_provider_fails_and_writes_no_request(self):
        code, line = self.handoff()
        self.assertEqual(code, 1)
        self.assertIn("no image_provider for image", line)
        self.assertFalse((self.dir / "hero" / "request.json").exists())

    def test_unknown_provider_fails(self):
        code, line = self.handoff(issue={"image_provider": "midjourney"})
        self.assertEqual(code, 1)
        self.assertIn("unknown image_provider 'midjourney' from issue", line)

    def test_handoff_writes_the_request_and_waits(self):
        code, line = self.handoff(issue={"image_provider": "openai"}, model="gpt-image-1",
                                  subscription="chatgpt-plus", route="openai/chatgpt-plus")
        self.assertEqual(code, 0)
        self.assertTrue(line.startswith("WAIT: make the image in ChatGPT"), line)
        request = self.request()
        self.assertEqual((request["provider"], request["provider_from"], request["size"], request["route"]),
                         ("openai", "issue", [64, 64], "openai/chatgpt-plus"))
        self.assertEqual((request["prompt"], request["style_notes"]), ("a knight, side view", "pixel art, 4 colours"))
        self.assertEqual(Path(request["references"][0]["file"]).name, "ref.png")
        self.assertEqual(Path(request["target"]), self.dir / "art" / "hero.png")
        self.assertEqual(request["licence_check"]["commercial"], "unknown")
        self.assertIn(str(self.dir / "hero" / "request.json"), line)

    def test_issue_wins_over_milestone_and_project(self):
        self.project("commercial: false\nimage_provider: gemini\n")
        self.assertEqual(self.handoff(issue={"image_provider": "openai"}, milestone={"image_provider": "gemini"})[0], 0)
        self.assertEqual((self.request()["provider"], self.request()["provider_from"]), ("openai", "issue"))
        self.handoff(milestone={"image_provider": "import"})
        self.assertEqual((self.request()["provider"], self.request()["provider_from"]), ("import", "milestone"))
        self.handoff()
        self.assertEqual(self.request()["provider"], "gemini")
        self.assertTrue(self.request()["provider_from"].endswith("PROJECT.md"))

    def test_commercial_project_refuses_an_unknown_route_before_writing(self):
        self.project("image_provider: gemini\nlicence_routes: gemini/app\n")
        code, line = self.handoff()
        self.assertEqual(code, 1)
        self.assertIn("licence: route gemini/app is unknown for commercial use", line)
        self.assertFalse((self.dir / "hero" / "request.json").exists())

    def test_missing_reference_fails(self):
        code, line = self.handoff(issue={"image_provider": "openai"}, references=["gone.png"])
        self.assertEqual((code, "no such reference" in line), (1, True))


class Imported(Base):

    def setUp(self):
        super().setUp()
        self.result = self.dir / "downloads" / "knight.png"
        self.result.parent.mkdir()
        Image.new("RGBA", (64, 64), (0, 0, 0, 0)).save(self.result)

    def import_(self, *extra):
        return run("import", self.result, *extra, "--report", self.report)


class ImportTest(Imported):

    def test_import_without_a_request_fails(self):
        code, line = self.import_()
        self.assertEqual(code, 1)
        self.assertIn("no request: import needs --request", line)
        self.assertFalse((self.dir / "art").exists())

    def test_import_copies_to_the_target_with_its_licence_record(self):
        self.handoff(issue={"image_provider": "openai"}, model="gpt-image-1", subscription="chatgpt-plus",
                     route="openai/chatgpt-plus")
        code, line = self.import_("--request", self.dir / "hero" / "request.json")
        self.assertEqual((code, line), (0, "PASS"))
        self.assertTrue((self.dir / "art" / "hero.png").is_file())
        self.assertTrue(self.result.is_file())  # copied, not moved
        record = json.loads((self.dir / "art" / "hero.png.provenance.json").read_text(encoding="utf-8"))
        self.assertEqual((record["provider"], record["model"], record["subscription"], record["route"]),
                         ("openai", "gpt-image-1", "chatgpt-plus", "openai/chatgpt-plus"))
        self.assertEqual(record["licence_check"]["route"], "openai/chatgpt-plus")

    def test_import_refuses_a_licence_disallowed_route(self):
        self.handoff(issue={"image_provider": "openai"}, route="openai/chatgpt-plus")
        self.project("commercial: true\n")  # the game turns commercial between handoff and import
        code, line = self.import_("--request", self.dir / "hero" / "request.json")
        self.assertEqual(code, 1)
        self.assertIn("licence: route openai/chatgpt-plus is unknown for commercial use", line)
        self.assertFalse((self.dir / "art" / "hero.png").exists())

    def test_import_passes_an_owner_approved_route_in_a_commercial_project(self):
        self.project("image_provider: openai\nlicence_routes: openai/api\n")
        with mock.patch.object(licences, "PATH", self.dir / "licences.json"):
            table = json.loads(Path(licences.__file__).with_name("licences.json").read_text(encoding="utf-8"))
            table["routes"]["openai/api"]["owner_approved"] = "2026-12-01"
            licences.PATH.write_text(json.dumps(table), encoding="utf-8")
            self.assertEqual(self.handoff()[0], 0)
            code, line = self.import_("--request", self.dir / "hero" / "request.json", "--dest", self.dir / "x")
        self.assertEqual((code, line), (0, "PASS"))
        self.assertTrue((self.dir / "x" / "knight.png").is_file())

    def test_import_never_overwrites_different_content(self):
        self.handoff(issue={"image_provider": "gemini"})
        (self.dir / "art").mkdir()
        Image.new("RGBA", (4, 4)).save(self.dir / "art" / "hero.png")
        code, line = self.import_("--request", self.dir / "hero" / "request.json")
        self.assertEqual(code, 1)
        self.assertIn("exists with different content", line)


class ProvenanceTest(Imported):

    def imported(self):
        self.handoff(issue={"image_provider": "openai"}, model="gpt-image-1", route="openai/chatgpt-plus")
        self.assertEqual(self.import_("--request", self.dir / "hero" / "request.json"), (0, "PASS"))
        return json.loads((self.dir / "art" / "hero.png.provenance.json").read_text(encoding="utf-8"))

    def test_import_writes_a_record_that_provenance_accepts(self):
        self.imported()
        self.assertEqual(run("provenance", self.dir / "art", "--report", self.report), (0, "PASS"))

    def test_record_has_the_shared_shape_with_prompt_and_references_by_hash(self):
        record = self.imported()
        self.assertLessEqual({"source", "licence", "date", "file", "sha256", "licence_check"}, set(record))
        self.assertEqual((record["source"], record["licence"], record["file"]),
                         ("openai", "openai/chatgpt-plus", "knight.png"))
        self.assertEqual((record["prompt"], record["model"], record["size"]), ("a knight, side view", "gpt-image-1",
                                                                              [64, 64]))
        self.assertIn("ChatGPT", record["tool"])
        self.assertTrue(record["request"].endswith("request.json"))
        self.assertEqual(record["references"], [{"file": str(self.dir / "ref.png"),
                                                 "sha256": handoff.sha256(self.dir / "ref.png")}])
        self.assertFalse((self.dir / "art" / "ref.png").exists())  # referenced, not copied

    def test_an_untracked_image_fails_with_its_path(self):
        self.imported()
        stray = self.dir / "art" / "sub" / "stray.png"
        stray.parent.mkdir()
        Image.new("RGBA", (4, 4)).save(stray)
        code, line = run("provenance", self.dir / "art", "--report", self.report)
        self.assertEqual(code, 1)
        self.assertIn(f"no provenance record: {stray}", line)
        self.assertNotIn("hero.png", line)

    def test_a_record_without_a_licence_fails(self):
        self.imported()
        record = self.dir / "art" / "hero.png.provenance.json"
        record.write_text(json.dumps({"source": "openai", "licence": "unknown"}), encoding="utf-8")
        code, line = run("provenance", self.dir / "art", "--report", self.report)
        self.assertEqual(code, 1)
        self.assertIn("provenance lacks a licence", line)


if __name__ == "__main__":
    unittest.main()
