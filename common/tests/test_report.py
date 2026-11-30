"""common.report: the one-line verdict and the JSON report the toolkit CLIs share."""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # the folder that holds common/
from common import report  # noqa: E402


def finish(*args, **kwargs):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = report.finish(*args, **kwargs)
    return code, out.getvalue()


class ReportTest(unittest.TestCase):
    def setUp(self):
        self.out = Path(tempfile.mkdtemp())

    def test_pass_prints_one_line_and_writes_the_default_report(self):
        self.assertEqual(finish("check", [], {"file": "a"}, out=self.out), (0, "PASS\n"))
        saved = json.loads((self.out / "check" / "report.json").read_text())
        self.assertEqual(saved, {"command": "check", "passed": True, "issues": [], "file": "a"})

    def test_fail_names_the_first_issue_and_counts_the_rest(self):
        path = self.out / "r.json"
        code, line = finish("check", ["a", "b", "c"], {}, path)
        self.assertEqual((code, line), (1, f"FAIL: a (+2 more, see {path})\n"))
        self.assertEqual(json.loads(path.read_text())["issues"], ["a", "b", "c"])

    def test_one_issue_has_no_count(self):
        self.assertEqual(finish("check", ["only"], {}, self.out / "r.json"), (1, "FAIL: only\n"))


if __name__ == "__main__":
    unittest.main()
