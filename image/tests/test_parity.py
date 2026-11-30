"""image/cli.py sheet-check gives the issues Blender `asset/cli.py sprite-check` gave on the same sheets.

fixtures/*.png and fixtures/expected.json come from fixtures/make_fixtures.py, run once in Blender 5.2.3.
"""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # the folder that holds image/ and common/
from image.tests.test_image import cli_run  # noqa: E402

FIXTURES = Path(__file__).resolve().parent / "fixtures"


class ParityTest(unittest.TestCase):
    def test_sheet_check_matches_sprite_check(self):
        cases = json.loads((FIXTURES / "expected.json").read_text())
        self.assertGreaterEqual(len(cases), 9)
        for case in cases:
            argv = ["sheet-check", FIXTURES / case["sheet"], "--frame", case["frame"]]
            argv += ["--grid", case["grid"]] if case["grid"] else []
            with self.subTest(**{k: case[k] for k in ("sheet", "frame", "grid")}):
                code, line, report = cli_run(*argv)
                self.assertEqual(report["issues"], case["issues"])
                self.assertEqual(code, 1 if case["issues"] else 0)
                self.assertEqual(line.split(" (+")[0], f"FAIL: {case['issues'][0]}" if case["issues"] else "PASS")

    def test_missing_sheet(self):
        code, line, _ = cli_run("sheet-check", FIXTURES / "nope.png", "--frame", "32")
        self.assertEqual(code, 1)
        self.assertIn("no such file", line)


if __name__ == "__main__":
    unittest.main()
