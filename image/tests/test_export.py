"""image/cli.py export, end to end: handoff, import, fit, consistency, provenance, export, then asset/cli.py
`reference record` reads the exported picture. Offline: urlopen is patched to raise in every CLI run."""
import json
import shutil
import subprocess
import sys
import unittest
from unittest import mock
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # the folder that holds image/ and common/
from image import export  # noqa: E402
from image.tests.test_handoff import Base, run  # noqa: E402
from image.tests.test_image import pixel_art  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
ENTRY = "3f1c2a7e-9b4d-4e1a-8c2f-5d6e7f809a1b"
APPEARANCE = "0a9b8c7d-6e5f-4a3b-9c2d-1e0f2a3b4c5d"


class ExportTest(Base):

    def setUp(self):
        super().setUp()
        self.assertEqual(self.handoff(issue={"image_provider": "openai"}, model="gpt-image-1",
                                      route="openai/chatgpt-plus")[0], 0)
        pixel_art(self.dir / "result.png")
        self.assertEqual(run("import", self.dir / "result.png", "--request", self.dir / "hero" / "request.json"),
                         (0, "PASS"))
        self.imported = self.dir / "art" / "hero.png"
        self.assertEqual(run("fit", self.imported, "--size", "32x32", "--out", self.dir / "fitted", "--filter",
                             "nearest", "--trim", "--pad", "--pivot", "bottom")[0], 0)
        self.fitted = self.dir / "fitted" / "hero.png"
        self.out = self.dir / "export"

    def export(self, *extra, file=None):
        code, line = run("export", file or self.fitted, "--out", self.out, *extra, "--report", self.report)
        return code, line, json.loads(self.report.read_text(encoding="utf-8"))

    def test_end_to_end_handoff_to_an_export_reference_record_accepts(self):
        (self.dir / "approved").mkdir()
        shutil.copy2(self.fitted, self.dir / "approved" / "hero.png")
        self.assertEqual(run("consistency", self.fitted.parent, "--reference", self.dir / "approved"), (0, "PASS"))
        self.assertEqual(run("provenance", self.fitted.parent)[0], 1)  # a fitted copy has no record of its own
        code, line, report = self.export("--source", self.imported, "--entry", ENTRY, "--appearance", APPEARANCE,
                                         "--note", "Hero, side view", "--image-id", "img-42")
        self.assertEqual((code, line), (0, "PASS"))
        exported = self.out / "hero.png"
        meta = json.loads((self.out / "hero.png.lorevolve.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["tool"], "propose_entry_image")
        self.assertEqual(meta["arguments"], {"entry": ENTRY, "appearance": APPEARANCE, "note": "Hero, side view",
                                             "image_file": "hero.png"})
        self.assertEqual((meta["mime_type"], meta["size"], meta["bytes"], meta["image_id"], meta["uploaded"]),
                         ("image/png", [32, 32], exported.stat().st_size, "img-42", False))
        self.assertEqual((meta["licence"], meta["source"]), ("openai/chatgpt-plus", "openai"))
        self.assertTrue(meta["base64_ok"])
        record = json.loads((self.out / "hero.png.provenance.json").read_text(encoding="utf-8"))
        self.assertEqual((record["file"], record["sha256"]), ("hero.png", meta["sha256"]))
        self.assertEqual((record["prompt"], record["model"]), ("a knight, side view", "gpt-image-1"))
        self.assertEqual(Path(record["derived_from"]["file"]), self.imported.resolve())
        self.assertEqual(report["output"], str(exported))
        self.assertEqual(run("provenance", self.out), (0, "PASS"))
        done = subprocess.run([sys.executable, str(ROOT / "asset" / "cli.py"), "reference", "record", str(exported),
                               "--entry", meta["entry"], "--image-id", meta["image_id"], "--pose", "none",
                               "--out", str(self.dir / "ref"), "--report", str(self.dir / "ref.json")],
                              capture_output=True, text=True, cwd=ROOT)
        self.assertEqual((done.returncode, done.stdout.strip()), (0, "PASS"), done.stderr)
        reference = json.loads((self.dir / "ref" / "reference.json").read_text(encoding="utf-8"))
        self.assertEqual((reference["entry"], reference["image_id"], reference["sha256"]),
                         (ENTRY, "img-42", meta["sha256"]))

    def test_imported_file_exports_with_its_own_record(self):
        code, line, report = self.export("--entry", ENTRY, file=self.imported)
        self.assertEqual((code, line), (0, "PASS"))
        self.assertEqual((report["image_id"], report["arguments"]), (None, {"entry": ENTRY, "image_file": "hero.png"}))
        self.assertNotIn("derived_from", json.loads((self.out / "hero.png.provenance.json").read_text()))

    def test_proposal_and_change_for_an_entry_a_proposal_creates(self):
        code, _, report = self.export("--source", self.imported, "--proposal", ENTRY, "--change", "img-1")
        self.assertEqual(code, 0)
        self.assertEqual(report["arguments"], {"proposal": ENTRY, "change": "img-1", "image_file": "hero.png"})

    def test_fitted_copy_without_source_fails_and_writes_nothing(self):
        code, line, _ = self.export("--entry", ENTRY)
        self.assertEqual(code, 1)
        self.assertIn("no provenance record", line)
        self.assertFalse(self.out.exists())

    def test_bad_targets_fail(self):
        for extra, text in [((), "give --entry <id>"), (("--entry", "wolf"), "--entry must be a LorEvolve id"),
                            (("--entry", ENTRY, "--proposal", ENTRY, "--change", "c"), "not both"),
                            (("--proposal", ENTRY), "give --entry <id>"),
                            (("--entry", ENTRY, "--image-id", " "), "--image-id is blank")]:
            with self.subTest(extra=extra):
                code, line, _ = self.export("--source", self.imported, *extra)
                self.assertEqual(code, 1)
                self.assertIn(text, line)
        self.assertFalse(self.out.exists())

    def test_format_lorevolve_refuses_fails(self):
        gif = self.dir / "fitted" / "hero.gif"
        Image.open(self.fitted).convert("P").save(gif)
        code, line, _ = self.export("--source", self.imported, "--entry", ENTRY, file=gif)
        self.assertEqual(code, 1)
        self.assertIn("LorEvolve takes PNG, JPEG or WebP", line)

    def test_over_the_file_limit_fails(self):
        with mock.patch.object(export, "MAX_FILE_BYTES", 10):
            code, line, _ = self.export("--source", self.imported, "--entry", ENTRY)
        self.assertEqual(code, 1)
        self.assertIn("LorEvolve takes up to 10", line)

    def test_never_overwrites_a_different_export(self):
        self.out.mkdir()
        Image.new("RGBA", (4, 4)).save(self.out / "hero.png")
        code, line, _ = self.export("--source", self.imported, "--entry", ENTRY)
        self.assertEqual(code, 1)
        self.assertIn("exists with different content", line)


if __name__ == "__main__":
    unittest.main()
