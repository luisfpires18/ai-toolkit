"""audio/cli.py plan: provider per category, licence stop, budget WAIT. No ffmpeg; urlopen raises, so no network.
Price, allowance and budget refusals are in test_spend.py."""
import contextlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # the folder that holds audio/ and common/
from audio import cli  # noqa: E402
from common import licences  # noqa: E402

BUDGET = {"approved": "2026-12-01", "credits": 5000}
SFX = "eleven_text_to_sound_v2"
OWNER = "audio_provider: {music: lyria, sfx: elevenlabs, voice: elevenlabs, ambience: elevenlabs}"


class PlanCase(unittest.TestCase):
    """A temp project, state folder (ElevenLabs allowance 10000) and job runner; no tests of its own."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        (self.root / ".git").mkdir()  # PROJECT.md search stops here
        net = mock.patch("urllib.request.urlopen", side_effect=AssertionError("network call in a test"))
        net.start()
        self.addCleanup(net.stop)
        state = self.root / "state"
        env = mock.patch.dict("os.environ", {"AI_TOOLKITS_STATE": str(state),
                                             "AI_TOOLKITS_ALLOWANCES": str(state / "allowances.json")})
        env.start()
        self.addCleanup(env.stop)
        state.mkdir()
        (state / "allowances.json").write_text('{"elevenlabs": 10000}', encoding="utf-8")

    def project(self, *lines):
        (self.root / ".ai").mkdir(exist_ok=True)
        (self.root / ".ai" / "PROJECT.md").write_text("\n".join(("# Game",) + lines) + "\n", encoding="utf-8")

    def approve(self, *routes):
        """A copy of common/licences.json with owner_approved on routes (the owner's step)."""
        table = json.loads(licences.PATH.read_text(encoding="utf-8"))
        for route in routes:
            table["routes"][route]["owner_approved"] = "2026-12-01"
        path = self.root / "licences.json"
        path.write_text(json.dumps(table), encoding="utf-8")
        patch = mock.patch.object(licences, "PATH", path)
        patch.start()
        self.addCleanup(patch.stop)

    def run_plan(self, **job):
        path = self.root / "job.json"
        path.write_text(json.dumps({"name": "hit", "category": "sfx", "model": SFX, **job}), encoding="utf-8")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli.main(["plan", str(path), "--report", str(self.root / "report.json")])
        plan = self.root / job.get("out", "hit") / "plan.json"
        return code, out.getvalue().strip(), json.loads(plan.read_text()) if plan.exists() else None


class PlanTest(PlanCase):
    def test_unset_category_fails_with_no_plan(self):
        self.project("audio_provider: {music: lyria}", "commercial: false")
        code, line, plan = self.run_plan(issue={"budget": BUDGET})
        self.assertEqual((code, line, plan), (1, "FAIL: no audio_provider for sfx", None))

    def test_issue_overrides_milestone_and_project_per_category(self):
        self.project(OWNER, "commercial: false")
        milestone = {"audio_provider": "lyria", "budget": BUDGET}
        code, line, plan = self.run_plan(category="music", issue={"audio_provider": {"music": "elevenlabs"}},
                                         milestone=milestone, model="music_v1", seconds=30)
        self.assertEqual((code, line), (0, "PASS"))
        self.assertEqual((plan["provider"], plan["provider_from"], plan["operation"]), ("elevenlabs", "issue", "music"))
        code, line, plan = self.run_plan(category="voice", issue={"audio_provider": {"music": "elevenlabs"}},
                                         model="eleven_multilingual_v2", prompt="Halt!",
                                         milestone={"audio_provider": {"music": "lyria"}, "budget": BUDGET})
        self.assertEqual((plan["provider"], plan["operation"]), ("elevenlabs", "text_to_speech"))
        self.assertTrue(plan["provider_from"].endswith("PROJECT.md"))

    def test_without_approved_budget_waits_with_exit_0(self):
        self.project(OWNER, "commercial: false")
        for job in ({}, {"issue": {"budget": {"credits": 10}}}, {"milestone": {"budget": {"approved": "2026-12-01"}}}):
            code, line, plan = self.run_plan(**job)
            self.assertEqual(code, 0)
            self.assertTrue(line.startswith("WAIT: no approved task or milestone budget"), line)
            self.assertEqual((plan["status"], plan["budget"]), ("WAIT", None))

    def test_inside_approved_budget_the_plan_is_ready(self):
        self.project(OWNER, "commercial: false")
        code, line, plan = self.run_plan(prompt="sword hit",
                                         milestone={"budget": {"approved": "2026-12-01", "eur": 20}},
                                         issue={"budget": BUDGET})
        self.assertEqual((code, line), (0, "PASS"))
        self.assertEqual({k: plan[k] for k in ("category", "provider", "operation", "model", "status")},
                         {"category": "sfx", "provider": "elevenlabs", "operation": "sound_effects",
                          "model": "eleven_text_to_sound_v2", "status": "READY"})
        self.assertEqual(plan["budget"]["from"], "issue")
        self.assertEqual((plan["estimate"]["total"], plan["estimate"]["unit"]), (200, "credits"))
        self.assertIn("commercial", plan["licence"])

    def test_licence_refusal_stops_a_production_plan(self):
        self.project(OWNER, "licence_routes: lyria/gemini-api, elevenlabs/api/creator")  # commercial by default
        code, line, plan = self.run_plan(category="music", issue={"budget": BUDGET})
        self.assertEqual(code, 1)
        self.assertTrue(line.startswith("FAIL: licence: route lyria/gemini-api"), line)
        self.assertIsNone(plan)
        self.approve("elevenlabs/api/creator")  # allowed in licences.json; owner_approved is the owner's step
        code, line, plan = self.run_plan(issue={"budget": BUDGET})
        self.assertEqual((code, line), (0, "PASS"))
        self.assertEqual(plan["route"], "elevenlabs/api/creator")

    def test_provider_without_the_category_operation_fails(self):
        self.project("audio_provider: lyria", "commercial: false")
        code, line, plan = self.run_plan(issue={"budget": BUDGET})
        self.assertEqual(code, 1)
        self.assertTrue(line.startswith("FAIL: lyria has no sfx operation"), line)
        self.assertIsNone(plan)

    def test_bad_job_fails(self):
        self.project(OWNER, "commercial: false")
        code, line, _ = self.run_plan(category="drums")
        self.assertEqual(code, 1)
        self.assertIn("category", line)


if __name__ == "__main__":
    unittest.main()
