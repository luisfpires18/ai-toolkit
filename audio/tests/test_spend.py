"""audio/cli.py plan and usage: price, API billing, allowance and budget refusals (AIT-033). urlopen raises, no network."""
import contextlib
import io
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # the folder that holds audio/ and common/
sys.path.insert(0, str(Path(__file__).resolve().parent))
from audio import cli  # noqa: E402
from common import usage  # noqa: E402
from test_plan import BUDGET, OWNER, PlanCase  # noqa: E402


class SpendTest(PlanCase):
    def setUp(self):
        super().setUp()
        self.project(OWNER, "commercial: false")
        self.state = self.root / "state"

    def write(self, name, value):
        (self.state / name).write_text(json.dumps(value), encoding="utf-8")

    def assert_fail(self, result, start):
        code, line, plan = result
        self.assertEqual(code, 1)
        self.assertTrue(line.startswith("FAIL: " + start), line)
        self.assertIsNone(plan)  # no plan.json, so nothing can act on it

    def test_over_allowance_fails_with_no_plan(self):
        self.write("allowances.json", {"elevenlabs": 100})
        self.assert_fail(self.run_plan(issue={"budget": BUDGET}), "elevenlabs allowance 100 credits")
        (self.state / "allowances.json").unlink()
        self.assertNotIn("allowance", self.run_plan(issue={"budget": BUDGET})[1])  # none set: the balance is the limit

    def test_over_budget_fails_and_counts_spend_since_approval(self):
        self.assert_fail(self.run_plan(issue={"budget": {"approved": "2026-12-01", "credits": 150}}),
                         "over budget: issue budget 150 credits; spent 200 credits")
        usage.log_call("elevenlabs", 4900, 4900, issue="66")
        self.assert_fail(self.run_plan(issue={"budget": BUDGET}), "over budget: issue budget 5000 credits")
        other = {**BUDGET, "ref": "70"}  # a budget for another issue does not count issue 66's spend
        self.assertEqual(self.run_plan(issue={"budget": other})[:2], (0, "PASS"))
        later = {**BUDGET, "approved": "2999-01-01"}  # spend before the approved date does not count
        self.assertEqual(self.run_plan(issue={"budget": later})[:2], (0, "PASS"))

    def test_eur_budget_needs_the_owner_plan_price(self):
        eur = {"approved": "2026-12-01", "eur": 5}
        self.assert_fail(self.run_plan(issue={"budget": eur}), "over budget: the issue budget is in eur")
        self.write("plans.json", {"elevenlabs": {"plan": "Creator", "eur_per_month": 22, "credits_per_period": 121000}})
        code, line, plan = self.run_plan(issue={"budget": eur})
        self.assertEqual((code, line, plan["estimate"]["total"]), (0, "PASS", 200))

    def test_unauthorized_api_billing_fails(self):
        job = {"category": "music", "model": "lyria-3.5", "issue": {"budget": {"approved": "2026-12-01", "usd": 1}}}
        self.assert_fail(self.run_plan(**job), "api billing not authorized: lyria/gemini-api")
        self.write("billing.json", {"lyria/gemini-api": "2026-12-02"})  # the owner's step
        code, line, plan = self.run_plan(**job)
        self.assertEqual((code, line), (0, "PASS"))
        self.assertEqual((plan["estimate"]["total"], plan["estimate"]["unit"]), (0.08, "usd"))
        job["issue"]["budget"] = BUDGET  # credits only: an API call needs a usd budget
        self.assert_fail(self.run_plan(**job), "over budget: the issue budget has no usd amount")

    def test_unpriced_operation_fails(self):
        self.assert_fail(self.run_plan(model="eleven_unknown", issue={"budget": BUDGET}), "unpriced: no price")
        self.assert_fail(self.run_plan(category="voice", model="eleven_v3", issue={"budget": BUDGET}),
                         "unpriced: text_to_speech is priced per character")
        self.assert_fail(self.run_plan(category="music", model="lyria-002", route="lyria/gemini-api"),
                         "unpriced: lyria lyria-002 is priced for lyria/vertex-ai")

    def test_price_scales_with_text_and_seconds(self):
        code, _, plan = self.run_plan(category="voice", model="eleven_flash_v2_5", prompt="Hold the line!")
        self.assertEqual((code, plan["status"], plan["estimate"]["total"]), (0, "WAIT", 7))  # 14 chars x 0.5
        _, _, plan = self.run_plan(seconds=3)
        self.assertEqual(plan["estimate"]["total"], 120)  # 40 credits per second with a set duration

    def test_usage_lists_audio_lines_with_estimated_and_actual_apart(self):
        settled = usage.log_call("elevenlabs", 200, 200, operation="sound_effects", category="sfx")
        usage.settle(settled, actual=180)
        usage.log_call("elevenlabs", 40, 40, operation="sound_effects", category="sfx")
        usage.log_call("meshy", 30, 30)  # not audio
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli.main(["usage", "--report", str(self.root / "usage.json")])
        self.assertEqual(code, 0)
        self.assertEqual(out.getvalue().splitlines(), [
            "elevenlabs sfx sound_effects: estimated 240 credits | actual 180 credits (1 unsettled) (this machine)",
            "PASS"])
