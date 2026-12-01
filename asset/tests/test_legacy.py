"""Legacy assets (AIT-042): a game's legacy list, manifests without the toolkit schema or the engines block, and
assets.md glob rows. The fixtures copy the shapes of two adopting games: a {name: {triangles, kind}} model index, a
schema 1 manifest without engines, paid rows without provenance.json and rows that group files. Offline."""
import io
import json
import shutil
import tempfile
import unittest
import urllib.request
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from asset import cli, legacy
from asset import source as src


class LegacyTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)
        patcher = mock.patch.object(urllib.request, "urlopen", side_effect=AssertionError("network"))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.list = self.write("Art/toolkit/legacy.json", {"assets": {
            "Assets/Models/manifest.json": {"source": "game model index", "reason": "the game's own format"},
            "Bastion": {"source": "MeshyAI image-to-3D", "reason": "made before asset 0.9.0"},
            "sword_meshy": {"source": "MeshyAI image-to-3D", "reason": "made before asset 0.9.0"}}})

    def write(self, name, data):
        path = self.dir / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
        return path

    def cli(self, *argv):
        out = io.StringIO()
        with redirect_stdout(out):
            code = cli.main([*map(str, argv), "--report", str(self.dir / "report.json")])
        return code, out.getvalue(), json.loads((self.dir / "report.json").read_text())

    def test_schemaless_manifest_on_the_list_passes_with_what_it_skipped(self):
        index = self.write("Assets/Models/manifest.json", {"pillar": {"triangles": 942, "kind": "module"},
                                                          "arch": {"triangles": 1608, "kind": "module"}})
        before = index.read_bytes()
        self.assertEqual(self.cli("validate", index)[0], 1)  # not listed: today's schema failure
        code, out, report = self.cli("validate", index, "--legacy", self.list, "--contract", "prop")
        self.assertEqual(code, 0, out)
        self.assertIn("LEGACY: Assets/Models/manifest.json: the game's own format", out)
        self.assertIn("not checked: schema, listed files on disk", out)
        self.assertEqual(report["legacy"]["not_checked"][0], "schema")
        self.assertEqual(index.read_bytes(), before)  # never rewritten
        code, out, _ = self.cli("validate", index, "--legacy", self.list, "--contract", "character",
                                "--override", self.write("tiny.json", {"max_triangles": 1000}))
        self.assertEqual(code, 1)  # what it can show is still checked
        self.assertIn("FAIL: arch has 1608 triangles, over the character budget of 1000", out)

    def test_unlisted_schemaless_manifest_still_fails_and_a_bad_list_fails(self):
        other = self.write("Assets/Other/manifest.json", {"rock": {"triangles": 10}})
        code, out, _ = self.cli("validate", other, "--legacy", self.list)
        self.assertEqual(code, 1)
        self.assertIn("is schema None, this toolkit writes 1", out)
        bad = self.write("bad.json", {"assets": {"x": {"source": "s"}}})
        self.assertIn("needs exactly a non-empty source and reason", self.cli("validate", other, "--legacy", bad)[1])

    def test_manifest_without_engines_on_the_list_skips_only_the_engine_check(self):
        self.write("Bastion/Bastion.fbx", "x")
        record = self.write("Bastion/Bastion.json", {"schema": 1, "asset_id": "Bastion", "materials": [],
                                                    "mesh": {"file": "Bastion.fbx", "triangles": 900},
                                                    "provenance": {}})
        code, out, _ = self.cli("validate", record, "--contract", "prop")
        self.assertIn("no unity entry in engines", out)
        code, out, report = self.cli("validate", record, "--contract", "prop", "--legacy", self.list)
        self.assertEqual(code, 0, out)
        self.assertEqual(report["legacy"]["not_checked"], ["engines"])

    def registry(self):
        files = ["Assets/Models/sword_meshy.fbx", "Assets/Models/sword_meshy.fbx.meta", "Assets/Models/axe_meshy.fbx",
                 "Assets/Audio/sfx/hit.ogg", "Assets/Audio/sfx/ui/click.ogg", "Assets/Kit/forge_wall.fbx",
                 "Assets/Kit/forge_arch.fbx", "Assets/Kit/gate_post.fbx"]
        for name in files:
            self.write(name, "x")
        return self.write("assets.md", "\n".join([
            "| Name | Source | Processing | Licence | Issue |", "|---|---|---|---|---|",
            "| sword_meshy | MeshyAI (task 1) | Blender | Meshy terms | - |",
            "| axe_meshy | MeshyAI (task 2) | Blender | Meshy terms | - |",
            "| Sound effects (`glob:Assets/Audio/sfx/`) | Kenney | None | CC0-1.0 | - |",
            "| Forge kit (2 FBX `forge_*`, `glob:Assets/Kit/forge_*`) | Procedural | Blender | Project-made | - |",
            "| Assets/Kit/gate_post.fbx | Procedural | Blender | Project-made | - |"]) + "\n")

    def test_provenance_legacy_list_and_glob_rows(self):
        registry = self.registry()
        folders = [self.dir / "Assets"]
        issues = src.provenance_issues(registry, folders)
        self.assertEqual(len(issues), 3, issues)  # two paid rows without provenance.json, gate_post has no row
        self.assertIn("no assets.md row", issues[0])
        self.assertIn("gate_post.fbx", issues[0])  # a plain row keeps the exact-name match: a path is no name
        self.assertTrue(all("has no provenance.json" in i for i in issues[1:]))
        notes = []
        issues = src.provenance_issues(registry, folders, legacy.load(self.list), notes)
        self.assertEqual(len(issues), 2, issues)
        self.assertIn("MeshyAI (task 2) row axe_meshy has no provenance.json", issues[1])  # not listed: fails
        self.assertEqual(len(notes), 1)
        self.assertTrue(notes[0].startswith("LEGACY: sword_meshy: made before asset 0.9.0"), notes)
        code, out, report = self.cli("provenance", *folders, "--registry", registry, "--legacy", self.list)
        self.assertEqual(code, 1)
        self.assertIn("LEGACY: sword_meshy", out)
        self.assertEqual(report["legacy"], notes)

    def test_listed_paid_row_without_provenance_passes(self):
        registry = self.registry()
        (self.dir / "Assets/Models/axe_meshy.fbx").unlink()
        (self.dir / "Assets/Kit/gate_post.fbx").unlink()
        code, out, _ = self.cli("provenance", self.dir / "Assets", "--registry", registry)
        self.assertEqual(code, 1)
        self.assertIn("row sword_meshy has no provenance.json", out)
        code, out, _ = self.cli("provenance", self.dir / "Assets", "--registry", registry, "--legacy", self.list)
        self.assertEqual(code, 0, out)
        self.assertEqual(out.splitlines()[-1], "PASS")

    def test_glob_needs_the_marker(self):
        row = {"Name": "Sound effects (`Assets/Audio/sfx/`)"}  # a path in backticks without glob: is just a label
        self.assertFalse(src.covers(row, "assets/audio/sfx/hit.ogg"))
        self.assertTrue(src.covers({"Name": "`glob:Assets/Audio/sfx/*.ogg`"}, "assets/audio/sfx/ui/click.ogg"))
        self.assertFalse(src.covers({"Name": "`glob:Assets/Audio/sfx/*.ogg`"}, "assets/audio/sfx/hit.wav"))


if __name__ == "__main__":
    unittest.main()
