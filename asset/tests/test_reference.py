"""LorEvolve reference record, the pose gate and the reference block in provenance.json. No network."""
import hashlib
import importlib.util
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from asset import source as src
from asset import reference
from asset import providers
from asset.providers import base
from common import usage


def run_cli(*argv):
    spec = importlib.util.spec_from_file_location("asset_cli", Path(src.__file__).parent / "cli.py")
    cli = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cli)
    with redirect_stdout(io.StringIO()):
        return cli.main(list(argv))


class ReferenceTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        patch = mock.patch.dict(os.environ, {"AI_TOOLKITS_STATE": str(self.dir / "state")})
        patch.start()
        self.addCleanup(patch.stop)
        self.image = self.dir / "warden.png"
        self.image.write_bytes(b"png bytes")
        self.out = self.dir / "ref"

    def record(self, pose="tpose", entry="e1", *extra):
        return run_cli("reference", "record", str(self.image), "--entry", entry, "--image-id", "i9", "--pose", pose,
                       "--out", str(self.out), "--report", str(self.dir / "r.json"), *extra)

    def test_reference_record_writes_sha256_and_ids(self):
        self.assertEqual(self.record(), 0)
        data = json.loads((self.out / "reference.json").read_text())
        self.assertEqual(data["sha256"], hashlib.sha256(b"png bytes").hexdigest())
        self.assertEqual((data["entry"], data["image_id"], data["pose"]), ("e1", "i9", "tpose"))
        self.assertEqual((data["path"], len(data["date"])), (str(self.image), 10))
        self.assertEqual(reference.load(self.out / "reference.json"), data)

    def test_reference_record_refuses_missing_entry_id_image_and_pose(self):
        self.assertEqual(self.record(entry=" "), 1)
        self.assertFalse((self.out / "reference.json").exists())
        self.image.unlink()
        self.assertEqual(self.record(), 1)
        with self.assertRaises(SystemExit):  # argparse: no --entry at all
            run_cli("reference", "record", str(self.image), "--image-id", "i", "--pose", "none")

    def job(self, pose, klass="character"):
        ref = {"path": "p", "sha256": "s", "entry": "e1", "image_id": "i9", "pose": pose, "date": "2026-01-01"}
        return {"provider": "tripo", "operation": "text-to-3d", "model": None, "settings": {}, "reference": ref,
                "class": klass, "prompt": "a warden", "name": "Warden", "out": self.dir}

    def plan(self, name, job):
        adapter = providers.get(name, {"MESHY_API_KEY": "k", "TRIPO_API_KEY": "k"})
        with mock.patch.object(type(adapter), "balance", return_value=1000):  # no HTTP: the balance is mocked
            return adapter.plan(job)

    def test_reference_character_stance_fails_without_native_pose_and_passes_with_it(self):
        with self.assertRaises(base.ProviderError) as caught:
            self.plan("tripo", self.job("stance"))
        self.assertIn("Tripo AI", str(caught.exception))
        self.assertIn("stance", str(caught.exception))
        self.assertEqual(self.plan("meshy", self.job("stance"))["provider"], "meshy")

    def test_reference_tpose_and_non_rigged_class_and_no_reference_pass(self):
        self.assertEqual(self.plan("tripo", self.job("tpose"))["provider"], "tripo")
        self.assertEqual(self.plan("tripo", self.job("stance", klass="prop"))["provider"], "tripo")
        job = self.job("stance")
        del job["reference"]
        self.assertEqual(self.plan("tripo", job)["provider"], "tripo")
        self.assertIn("no native pose mode", reference.pose_issues(self.job("none"), None, providers.get("tripo", {}))[0])

    def test_reference_block_lands_in_provenance_json(self):
        run_cli("reference", "record", str(self.image), "--entry", "e1", "--image-id", "i9", "--pose", "stance",
                "--out", str(self.out))
        code = run_cli("source", "Warden", "--record", "Tripo AI", "--licence", "Tripo terms", "--provider", "tripo",
                       "--task-id", "X", "--reference", str(self.out / "reference.json"),
                       "--out", str(self.dir / "assets"), "--registry", str(self.dir / "assets.md"))
        data = json.loads((self.dir / "assets/Warden/provenance.json").read_text())
        self.assertEqual(code, 0)
        self.assertEqual((data["reference"]["entry"], data["reference"]["pose"]), ("e1", "stance"))
        self.assertEqual(data["reference"], reference.load(self.out / "reference.json"))

    def test_reference_provenance_without_reference_has_no_key_and_bad_file_fails(self):
        args = ("source", "Warden", "--record", "Tripo AI", "--licence", "t", "--provider", "tripo",
                "--out", str(self.dir / "assets"), "--registry", str(self.dir / "assets.md"))
        self.assertEqual(run_cli(*args), 0)
        self.assertNotIn("reference", json.loads((self.dir / "assets/Warden/provenance.json").read_text()))
        self.assertEqual(run_cli(*args, "--reference", str(self.dir / "nope.json")), 1)


if __name__ == "__main__":
    unittest.main()
