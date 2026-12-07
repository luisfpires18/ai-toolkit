"""common.usage: ledger, allowances, report. Pure files in a temp state dir; no network."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # the folder that holds common/
from common import usage  # noqa: E402


class UsageTest(unittest.TestCase):
    def setUp(self):
        self.state = Path(tempfile.mkdtemp())
        self.env = {"AI_TOOLKITS_STATE": str(self.state)}

    def allow(self, text):
        (self.state / "allowances.json").write_text(text)

    def test_paths_follow_the_environment(self):
        self.assertEqual(usage.ledger_path(self.env), self.state / "usage.jsonl")
        self.assertEqual(usage.allowances_path(self.env), self.state / "allowances.json")
        env = {**self.env, "AI_TOOLKITS_ALLOWANCES": "x.json"}
        self.assertEqual(usage.allowances_path(env), Path("x.json"))
        self.assertEqual(usage.ledger_path({}), Path.home() / ".ai-toolkits" / "usage.jsonl")

    def test_runner_gets_event_lines_only_when_its_file_exists(self):
        import os
        repo, start = Path(tempfile.mkdtemp()), os.getcwd()
        (repo / ".git").mkdir()
        (repo / "sub").mkdir()
        os.chdir(repo / "sub")
        try:
            usage.settle(usage.log_call("meshy", 30, 30, env=self.env, operation="text_to_3d"), 28, env=self.env)
            self.assertFalse((repo / ".git" / "runner-events.log").exists())
            (repo / ".git" / "runner-events.log").write_text("")
            usage.settle(usage.log_call("meshy", 30, 30, env=self.env, operation="text_to_3d"), 28, env=self.env,
                         balance_after=470)
        finally:
            os.chdir(start)
        self.assertEqual((repo / ".git" / "runner-events.log").read_text().splitlines(),
                         ["meshy is running text_to_3d: about 30 credits", "meshy done: cost 28 credits, 470 left"])

    def test_event_follows_a_worktree_to_its_git_folder(self):
        import os
        tree, real, start = Path(tempfile.mkdtemp()), Path(tempfile.mkdtemp()), os.getcwd()
        (tree / ".git").write_text(f"gitdir: {real}\n")
        (real / "runner-events.log").write_text("")
        os.chdir(tree)
        try:
            usage.event("tripo done")
        finally:
            os.chdir(start)
        self.assertEqual((real / "runner-events.log").read_text(), "tripo done\n")

    def test_log_then_settle_keeps_estimated(self):
        entry = usage.log_call("meshy", 30, 30, repo="r", issue="#6", env=self.env)
        first = usage.entries(self.env)[0]
        self.assertEqual((first["actual"], first["estimated"], first["repo"], first["issue"]), (None, 30, "r", "#6"))
        usage.settle(entry, 28, "t1", self.env)
        got = usage.entries(self.env)[0]
        self.assertEqual((got["actual"], got["estimated"], got["task_id"]), (28, 30, "t1"))
        self.assertEqual(set(got), {"id", "time", "provider", "task_id", "units", "unit", "estimated", "actual",
                                    "repo", "issue", "operation", "balance_before", "balance_after"})

    def test_missing_allowances_show_no_allowance_and_pass(self):
        usage.log_call("meshy", 30, 30, env=self.env)
        issues, rows = usage.report(env=self.env)
        self.assertEqual(issues, [])
        self.assertIn("allowance no allowance set", usage.lines(rows)[0])

    def test_report_labels_and_google_has_no_api(self):
        usage.log_call("meshy", 30, 30, env=self.env)
        _, rows = usage.report({"meshy": 470}, self.env)
        text = usage.lines(rows)
        self.assertIn("estimated 30 (this machine)", text[0])
        self.assertIn("actual 0 (this machine)", text[0])
        self.assertIn("balance 470 credits (account)", text[0])
        self.assertIn("(placeholder price)", text[1])
        self.assertIn("no API: check the provider's page", text[2])

    def test_fail_when_estimated_passes_allowance(self):
        self.allow(json.dumps({"meshy": 50}))
        usage.log_call("meshy", 30, 30, env=self.env)
        self.assertEqual(usage.report(env=self.env)[0], [])
        usage.log_call("meshy", 30, 30, env=self.env)
        issues, _ = usage.report(env=self.env)
        self.assertIn("estimated 60 credits passes the allowance 50", issues[0])

    def test_refusal_is_exact_at_the_limit(self):
        self.allow(json.dumps({"meshy": 60}))
        usage.log_call("meshy", 30, 30, env=self.env)
        self.assertIsNone(usage.refusal("meshy", 30, self.env))
        self.assertIn("would pass", usage.refusal("meshy", 31, self.env))
        self.assertIsNone(usage.refusal("tripo", 1000, self.env))  # no allowance for tripo

    def test_malformed_allowances_raise(self):
        for text in ("[1]", '{"meshy": "lots"}', "not json"):
            self.allow(text)
            with self.assertRaises(ValueError):
                usage.allowances(self.env)

    def test_code_never_writes_allowances(self):
        usage.log_call("meshy", 30, 30, env=self.env)
        usage.report(env=self.env)
        self.assertFalse((self.state / "allowances.json").exists())

    def test_every_price_has_source_and_unit(self):
        for name in usage.PROVIDERS:
            self.assertTrue(usage.price(name)["source"].startswith("https://"))
            self.assertIn("checked", usage.price(name))
        self.assertEqual((usage.price("meshy")["cost"], usage.price("tripo")["cost"]), (30, 1))
        self.assertTrue(usage.price("tripo")["placeholder"])


if __name__ == "__main__":
    unittest.main()
