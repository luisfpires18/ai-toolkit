import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from common import economics, prices, usage  # noqa: E402


class EconomicsTest(unittest.TestCase):
    def setUp(self):
        self.state = Path(tempfile.mkdtemp())
        self.env = {"AI_TOOLKITS_STATE": str(self.state)}

    def put(self, name, rows):
        (self.state / name).write_text("".join(json.dumps(r) + "\n" for r in rows))

    def line(self, time, task, estimated=25, actual=None, **more):
        return {"id": task, "time": time, "provider": "meshy", "task_id": task, "units": estimated, "unit": "credits",
                "estimated": estimated, "actual": actual, "repo": "r", "issue": None, **more}

    def test_price_has_source_and_date_and_unknown_raises(self):
        got = prices.price("meshy", "image_to_3d", "meshy-t2.5")
        self.assertEqual((got["cost"], got["checked"]), (15, "2026-10-12"))
        self.assertTrue(got["source"].startswith("https://"))
        self.assertEqual(prices.price("meshy", "rig")["cost"], 5)
        self.assertFalse(prices.price("tripo", "text_to_model", "smart-mesh-p1")["verified"])
        with self.assertRaises(ValueError):
            prices.price("meshy", "teleport")

    def test_every_price_and_tier_has_source_and_check_date(self):
        table = json.loads(prices.PATH.read_text(encoding="utf-8"))
        found = [entry for ops in table.values() for models in ops.values() for entry in models.values()]
        self.assertGreater(len(found), 30)
        for entry in found:
            self.assertTrue(entry["source"].startswith("https://"), entry)
            self.assertRegex(entry["checked"], r"^\d{4}-\d{2}-\d{2}$")
        self.assertEqual(prices.tiers()["elevenlabs"]["creator"]["credits_per_month"], 121000)
        got = prices.price("lyria", "music", "lyria-3.5")
        self.assertEqual((got["cost"], got["unit"], got["billing"]), (0.08, "usd", "api"))

    def test_api_billing_is_authorized_only_by_the_owner_file(self):
        self.assertIsNone(prices.api_authorized("lyria/gemini-api", self.env))
        prices.billing_path(self.env).parent.mkdir(parents=True, exist_ok=True)
        prices.billing_path(self.env).write_text('{"lyria/gemini-api": "2026-12-02", "lyria/vertex-ai": "yes"}')
        self.assertEqual(prices.api_authorized("lyria/gemini-api", self.env), "2026-12-02")
        self.assertIsNone(prices.api_authorized("lyria/vertex-ai", self.env))  # not a date: not authorized

    def test_balance_drop_of_75_with_two_lines_of_25_leaves_25_unexplained(self):
        self.put("balances.jsonl", [{"time": "2026-12-01T10:00:00Z", "provider": "meshy", "balance": 500},
                                    {"time": "2026-12-01T12:00:00Z", "provider": "meshy", "balance": 425}])
        self.put("usage.jsonl", [self.line("2026-12-01T10:30:00Z", "a"), self.line("2026-12-01T11:00:00Z", "b")])
        issues, windows = economics.reconcile_report(self.env)
        self.assertEqual(windows[0]["unexplained"], 25)
        self.assertIn("25 credits unexplained", issues[0])

    def test_plan_prices_an_accepted_asset(self):
        (self.state / "plans.json").write_text(json.dumps(
            {"meshy": {"plan": "Pro", "eur_per_month": 20, "credits_per_period": 1000, "expires": "2027-01-01"}}))
        self.put("usage.jsonl", [self.line("2026-12-01T10:00:00Z", "a", actual=25, operation="text_to_3d",
                                           accepted=True)])
        text = economics.economics(self.env, "2026-12")[0]
        self.assertIn("0.50 EUR per accepted asset", text)
        self.assertIn("0.50 EUR spent this period", text)
        self.assertIn("text_to_3d 25", text)

    def test_no_plan_keeps_credit_figures(self):
        self.put("usage.jsonl", [self.line("2026-12-01T10:00:00Z", "a", actual=25)])
        text = economics.economics(self.env)[0]
        self.assertIn("no plan price set", text)
        self.assertIn("unknown 25", text)

    def test_accept_marks_by_task_id_and_old_lines_load(self):
        old = self.line("2026-12-01T10:00:00Z", "a")
        self.put("usage.jsonl", [old, self.line("2026-12-01T10:00:00Z", "b")])
        self.assertTrue(usage.accept("meshy", "a", self.env))
        self.assertFalse(usage.accept("meshy", "zzz", self.env))
        got = usage.entries(self.env)
        self.assertEqual([e.get("accepted") for e in got], [True, None])
        self.assertEqual(usage.totals(self.env)["meshy"]["estimated"], 50)

    def test_bad_plans_file_raises(self):
        (self.state / "plans.json").write_text('{"meshy": {"eur_per_month": 20}}')
        with self.assertRaises(ValueError):
            economics.plans(self.env)

    def test_code_never_writes_plans(self):
        economics.snapshot("meshy", 5, self.env)
        economics.snapshot("tripo", "no key", self.env)
        self.assertFalse((self.state / "plans.json").exists())
        self.assertEqual(len((self.state / "balances.jsonl").read_text().splitlines()), 1)


if __name__ == "__main__":
    unittest.main()
