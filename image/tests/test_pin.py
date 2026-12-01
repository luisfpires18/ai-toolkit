"""The README "Pin a tag" extract gives a copy where image/cli.py runs (AIT-043)."""
import shutil
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from common import pincheck  # noqa: E402


@unittest.skipUnless(shutil.which("git"), "needs git to list tracked files")
class PinStepsTest(unittest.TestCase):
    def test_readme_extract_runs_cli(self):
        code, out = pincheck.run_help("image")
        self.assertEqual(code, 0, out)
        self.assertIn("usage:", out)


if __name__ == "__main__":
    unittest.main()
