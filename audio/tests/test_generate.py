"""audio/cli.py generate on ElevenLabs (AIT-034): sfx, ambience and voice against a mocked API. urlopen is patched;
no network, no paid call. The loop test renders its fake ambience with ffmpeg and skips without it."""
import contextlib
import io
import json
import subprocess
import sys
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # the folder that holds audio/ and common/
sys.path.insert(0, str(Path(__file__).resolve().parent))
from audio import cli  # noqa: E402
from common import usage  # noqa: E402
from test_audio import SKIP, TOOLS  # noqa: E402
from test_plan import BUDGET, OWNER, PlanCase  # noqa: E402

AUDIO = b"ID3fake-mp3-bytes" * 64


class Reply(io.BytesIO):
    def __init__(self, data, size=None):
        super().__init__(data)
        self.headers = {"Content-Length": str(len(data) if size is None else size)}


class FakeElevenLabs:
    """Answers /user/subscription and the two audio endpoints; every request is kept in calls."""

    def __init__(self, audio=AUDIO, error=None, size=None):
        self.audio, self.error, self.size, self.used, self.calls = audio, error, size, 1000, []

    def __call__(self, request, timeout=None):
        url = request.full_url
        body = json.loads(request.data) if request.data else None
        self.calls.append((url, body, request.get_header("Xi-api-key")))
        if url.endswith("/user/subscription"):
            return Reply(json.dumps({"character_limit": 121000, "character_count": self.used}).encode())
        if self.error:
            raise urllib.error.HTTPError(url, self.error, "Unprocessable", {}, io.BytesIO(b"{}"))
        self.used += 40 * body["duration_seconds"] if "duration_seconds" in body else (
            200 if "sound-generation" in url else len(body["text"]))
        return Reply(self.audio, self.size)

    def paid(self):
        return [c for c in self.calls if not c[0].endswith("/user/subscription")]


class GenerateTest(PlanCase):
    def setUp(self):
        super().setUp()
        self.project(OWNER, "licence_routes: elevenlabs/api/creator")  # a commercial game
        self.approve("elevenlabs/api/creator")
        self.dest, self.registry = self.root / "game" / "audio", self.root / "game" / "assets.md"
        key = mock.patch.dict("os.environ", {"ELEVENLABS_API_KEY": "test-key"})
        key.start()
        self.addCleanup(key.stop)

    def generate(self, fake, replan=True, **job):
        """Plan the job, then generate it with fake as the network. Returns (code, line, report)."""
        if replan:
            self.run_plan(**job)
        report, out = self.root / "generate.json", io.StringIO()
        with mock.patch("urllib.request.urlopen", fake), contextlib.redirect_stdout(out):
            code = cli.main(["generate", str(self.root / job.get("out", "hit") / "plan.json"), "--dest",
                             str(self.dest), "--registry", str(self.registry), "--report", str(report)])
        return code, out.getvalue().strip(), json.loads(report.read_text())

    def assert_imported(self, report, category, actual):
        self.assertEqual(report["file"], str(self.dest / "hit.mp3"))
        record = json.loads((self.dest / "hit.mp3.provenance.json").read_text())
        self.assertEqual((record["source"], record["category"], record["credits_actual"]), ("elevenlabs", category,
                                                                                             actual))
        self.assertEqual(record["licence_check"]["route"], "elevenlabs/api/creator")
        self.assertIn("| hit | elevenlabs |", self.registry.read_text())
        [line] = usage.entries()
        self.assertEqual((line["category"], line["actual"], line["id"]), (category, actual, record["ledger_id"]))
        return line

    def test_sfx_imports_the_file_with_a_ledger_line_and_provenance(self):
        fake = FakeElevenLabs()
        code, line, report = self.generate(fake, prompt="sword hit", issue={"budget": {**BUDGET, "ref": "67"}})
        self.assertEqual((code, line), (0, "PASS"), report["issues"])
        [(url, body, key)] = fake.paid()
        self.assertTrue(url.startswith("https://api.elevenlabs.io/v1/sound-generation?"), url)
        self.assertEqual((body, key), ({"text": "sword hit", "model_id": "eleven_text_to_sound_v2"}, "test-key"))
        self.assertEqual((self.dest / "hit.mp3").read_bytes(), AUDIO)
        ledger = self.assert_imported(report, "sfx", 200)
        self.assertEqual((ledger["operation"], ledger["estimated"], ledger["issue"]), ("sound_effects", 200, "67"))

    def test_voice_sends_the_voice_id_model_and_settings(self):
        fake = FakeElevenLabs()
        voice = {"id": "Vx1/a", "settings": {"stability": 0.4, "similarity_boost": 0.8}}
        code, line, report = self.generate(fake, category="voice", model="eleven_multilingual_v2",
                                           prompt="Hold the line!", voice=voice, issue={"budget": BUDGET})
        self.assertEqual((code, line), (0, "PASS"), report["issues"])
        [(url, body, _)] = fake.paid()
        self.assertTrue(url.startswith("https://api.elevenlabs.io/v1/text-to-speech/Vx1%2Fa?"), url)
        self.assertEqual(body, {"text": "Hold the line!", "model_id": "eleven_multilingual_v2",
                                "voice_settings": voice["settings"]})
        self.assertEqual(json.loads((self.dest / "hit.mp3.provenance.json").read_text())["voice_id"], "Vx1/a")
        self.assert_imported(report, "voice", 14)

    @unittest.skipUnless(TOOLS, SKIP)
    def test_ambience_asks_a_longer_loop_and_cuts_the_seam(self):
        wav = self.root / "bed.wav"
        subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-f", "lavfi", "-i",
                        "anoisesrc=d=8:c=pink:seed=7,volume=-20dB", "-ar", "48000", "-ac", "2", str(wav)], check=True)
        fake = FakeElevenLabs(audio=wav.read_bytes())
        code, line, report = self.generate(fake, category="ambience", prompt="night forest", seconds=8, loop=True,
                                           issue={"budget": BUDGET})
        self.assertEqual((code, line), (0, "PASS"), report["issues"])
        [(_, body, _)] = fake.paid()
        self.assertEqual((body["duration_seconds"], body["loop"]), (8, True))
        self.assert_imported(report, "ambience", 320)  # 40 credits per second
        self.assertTrue(Path(report["loop"]["output"]).is_file())
        self.assertEqual(report["loop"]["loop"]["seam"], "crossfade")

    def test_provider_error_or_cut_reply_keeps_no_file_and_no_actual_spend(self):
        for fake in (FakeElevenLabs(error=422), FakeElevenLabs(error=503), FakeElevenLabs(size=len(AUDIO) + 9)):
            code, line, _ = self.generate(fake, prompt="sword hit", issue={"budget": BUDGET})
            self.assertEqual(code, 1)
            self.assertTrue(line.startswith("FAIL: elevenlabs: "), line)
            self.assertFalse(self.dest.exists() and any(self.dest.iterdir()))
            self.assertEqual([e["actual"] for e in usage.entries()][-1], None)
        self.assertTrue(all(e["actual"] is None for e in usage.entries()))

    def test_no_call_outside_an_approved_budget_or_a_commercial_route(self):
        fake = FakeElevenLabs()
        code, line, _ = self.generate(fake, prompt="sword hit")  # WAIT plan: no budget
        self.assertEqual(code, 1)
        self.assertTrue(line.startswith("FAIL: not ready, nothing generated: no approved"), line)
        self.assertEqual(self.run_plan(prompt="sword hit", issue={"budget": BUDGET})[:2], (0, "PASS"))
        self.project(OWNER, "licence_routes: elevenlabs/api/free")  # changed after the plan: refused commercially
        code, line, _ = self.generate(fake, replan=False, prompt="sword hit")
        self.assertEqual(code, 1)
        self.assertTrue(line.startswith("FAIL: licence: "), line)
        self.assertEqual((fake.calls, usage.entries()), ([], []))

    def test_bad_job_or_missing_key_calls_nothing(self):
        fake = FakeElevenLabs()
        for job, start in (({"category": "voice", "model": "eleven_v3", "prompt": "Hi"}, "voice needs"),
                           ({"category": "ambience", "prompt": "rain"}, "ambience needs seconds"),
                           ({"prompt": "hit", "loop": True}, "loop is for ambience only")):
            code, line, _ = self.generate(fake, issue={"budget": BUDGET}, **job)
            self.assertEqual((code, line[:6 + len(start)]), (1, "FAIL: " + start))
        with mock.patch.dict("os.environ", {"ELEVENLABS_API_KEY": ""}):
            code, line, _ = self.generate(fake, prompt="hit", issue={"budget": BUDGET})
        self.assertEqual((code, line), (1, "FAIL: ELEVENLABS_API_KEY not set: the owner's ElevenLabs key is needed "
                                           "to generate"))
        self.assertEqual((fake.calls, usage.entries()), ([], []))


if __name__ == "__main__":
    unittest.main()
