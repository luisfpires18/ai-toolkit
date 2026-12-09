"""audio/cli.py find: matches audio paths across the owner's repos, skips empty repos. gh is faked, no network."""
import contextlib
import io
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from audio import cli  # noqa: E402

TREES = {"game-a": "audio/swing_01.ogg\naudio/swing_01.ogg.provenance.json\nart/swing.png",
         "game-b": "Assets/Audio/sfx/Swing_Axe.wav\nAssets/Audio/sfx/hit.wav"}


def fake_gh(call, **_):
    if call[1] == "repo":
        return subprocess.CompletedProcess(call, 0, "game-a\ngame-b\nempty\n", "")
    repo = call[2].split("/")[2]
    if repo == "empty":
        return subprocess.CompletedProcess(call, 1, "", "gh: Git Repository is empty. (HTTP 409)")
    return subprocess.CompletedProcess(call, 0, TREES[repo], "")


class FindTest(unittest.TestCase):
    def test_lists_only_matching_sounds(self):
        out = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(cli.subprocess, "run", fake_gh), \
                contextlib.redirect_stdout(out):
            code = cli.main(["find", "swing", "--owner", "me", "--report", str(Path(tmp) / "r.json")])
        self.assertEqual(code, 0)
        self.assertIn("game-a/audio/swing_01.ogg\ngame-b/Assets/Audio/sfx/Swing_Axe.wav\n", out.getvalue())
        self.assertNotIn("png", out.getvalue())


if __name__ == "__main__":
    unittest.main()
