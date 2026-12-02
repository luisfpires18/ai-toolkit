"""audio/cli.py produce (AIT-037): plan, generate, import, process, validate and provenance in one run. urlopen raises
unless a test hands it a mocked provider, so no network call and no paid call. The end-to-end runs render their fake
provider audio with ffmpeg and skip without it; the WAIT test needs no ffmpeg."""
import contextlib
import io
import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # the folder that holds audio/ and common/
sys.path.insert(0, str(Path(__file__).resolve().parent))
from audio import cli  # noqa: E402
from common import licences, usage  # noqa: E402
from test_audio import SKIP, TOOLS, tone  # noqa: E402
from test_generate import FakeElevenLabs  # noqa: E402
from test_lyria import Reply, interaction  # noqa: E402
from test_plan import BUDGET, OWNER, SFX, PlanCase  # noqa: E402

ALL = ["plan", "generate", "import", "process", "validate", "provenance"]


def noise(path, seconds=8):
    """Pink noise: a bed that loops cleanly."""
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-f", "lavfi", "-i",
                    f"anoisesrc=d={seconds}:c=pink:seed=7,volume=-20dB", "-ar", "48000", "-ac", "2", str(path)],
                   check=True)
    return Path(path)


class ProduceTest(PlanCase):
    def setUp(self):
        super().setUp()
        self.dest, self.registry = self.root / "game" / "audio", self.root / "game" / "assets.md"

    def produce(self, network=None, **job):
        """Write job.json and run produce with network as urlopen (default: PlanCase's raising one)."""
        path = self.root / f"{job['name']}.json"
        path.write_text(json.dumps({"category": "sfx", "model": SFX, **job}), encoding="utf-8")
        out, report = io.StringIO(), self.root / "produce.json"
        with contextlib.ExitStack() as stack:
            if network:
                stack.enter_context(mock.patch("urllib.request.urlopen", network))
            stack.enter_context(contextlib.redirect_stdout(out))
            code = cli.main(["produce", str(path), "--dest", str(self.dest), "--registry", str(self.registry),
                             "--report", str(report)])
        return code, out.getvalue().strip(), json.loads(report.read_text())

    def assert_produced(self, code, line, report, stages=ALL):
        self.assertEqual((code, line, report["status"]), (0, "PASS", "PASS"), report["issues"])
        self.assertEqual([(s["name"], s["status"]) for s in report["stages"]],
                         [(n, "PASS" if n in stages else "SKIP") for n in ALL])
        self.assertTrue(Path(report["evidence"]["output"]).is_file())
        saved = json.loads((self.root / report["name"] / "report.json").read_text())
        self.assertEqual(saved["stages"], report["stages"])
        for command, target, profile in (("validate", report["evidence"]["output"], report["stages"][4]["data"]
                                          ["profile"]), ("provenance", str(self.dest), None)):
            args = [command, target, "--report", str(self.root / "check.json")] + (["--profile", profile]
                                                                                    if profile else [])
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(cli.main(args), 0, f"{command} {target}")

    def test_without_an_approved_budget_it_waits_at_the_plan_and_calls_nothing(self):
        self.project(OWNER, "licence_routes: elevenlabs/api/creator")
        self.approve("elevenlabs/api/creator")
        fake = FakeElevenLabs()
        code, line, report = self.produce(fake, name="hit", prompt="sword hit")
        self.assertEqual(code, 0)
        self.assertTrue(line.startswith("WAIT: no approved task or milestone budget"), line)
        self.assertEqual([(s["name"], s["status"]) for s in report["stages"]], [("plan", "WAIT")])
        self.assertTrue((self.root / "hit" / "plan.json").is_file())
        self.assertEqual((fake.calls, usage.entries()), ([], []))
        self.assertFalse(self.dest.exists())

    @unittest.skipUnless(TOOLS, SKIP)
    def test_mocked_elevenlabs_sfx_voice_and_ambience_end_validated_with_provenance(self):
        self.project(OWNER, "licence_routes: elevenlabs/api/creator")
        self.approve("elevenlabs/api/creator")
        voice = {"id": "Vx1", "settings": {"stability": 0.4}}
        runs = ((tone(self.root / "s.wav", 1.0), {"name": "hit", "prompt": "sword hit"}, "sfx"),
                (tone(self.root / "v.wav", 2.0), {"name": "line", "category": "voice", "model": "eleven_multilingual_v2",
                                                  "prompt": "Hold the line!", "voice": voice}, "voice"),
                (noise(self.root / "a.wav"), {"name": "bed", "category": "ambience", "prompt": "night forest",
                                              "seconds": 8, "loop": True}, "ambience"))
        with mock.patch.dict("os.environ", {"ELEVENLABS_API_KEY": "test-key"}):
            for wav, job, profile in runs:
                fake = FakeElevenLabs(audio=wav.read_bytes())
                code, line, report = self.produce(fake, issue={"budget": BUDGET}, **job)
                self.assert_produced(code, line, report)
                self.assertEqual(len(fake.paid()), 1)
                self.assertEqual(report["stages"][4]["data"]["profile"], profile)
        self.assertEqual(report["stages"][3]["notes"], ["generate cut the loop"])
        self.assertEqual([(e["category"], e["actual"]) for e in usage.entries()],
                         [("sfx", 200), ("voice", 14), ("ambience", 320)])
        record = json.loads((self.dest / "line.mp3.provenance.json").read_text())
        self.assertEqual((record["source"], record["voice_id"]), ("elevenlabs", "Vx1"))

    @unittest.skipUnless(TOOLS, SKIP)
    def test_mocked_lyria_music_loop_ends_validated_with_provenance(self):
        self.project(OWNER, "commercial: false")
        table = json.loads(licences.PATH.read_text(encoding="utf-8"))
        table["routes"]["lyria/gemini-api"].update(commercial="allowed", owner_approved="2026-12-02")
        (self.root / "licences.json").write_text(json.dumps(table), encoding="utf-8")
        (self.root / "state" / "billing.json").write_text('{"lyria/gemini-api": "2026-12-02"}', encoding="utf-8")
        song = noise(self.root / "song.wav").read_bytes()
        reply = mock.Mock(return_value=Reply(json.dumps(interaction(song)).encode()))
        with mock.patch.object(licences, "PATH", self.root / "licences.json"), \
                mock.patch.dict("os.environ", {"GEMINI_API_KEY": "test-key"}):
            code, line, report = self.produce(reply, name="theme", category="music", model="lyria-3.5",
                                              route="lyria/gemini-api", prompt="calm harp loop", loop=True,
                                              issue={"budget": {"approved": "2026-12-01", "usd": 1}})
        self.assert_produced(code, line, report)
        self.assertEqual(reply.call_count, 1)
        self.assertEqual(report["stages"][3]["data"]["profile"], "music_loop")
        self.assertTrue(report["stages"][3]["data"]["output"].endswith("theme.ogg"))
        [entry] = usage.entries()
        self.assertEqual((entry["provider"], entry["actual"]), ("lyria", 0.08))

    @unittest.skipUnless(TOOLS, SKIP)
    def test_imported_file_needs_no_budget_and_ends_validated_with_provenance(self):
        self.project(OWNER, "commercial: false")
        tone(self.root / "take.wav", 2.0)
        code, line, report = self.produce(name="take", input={"file": "take.wav", "source": "recording",
                                                              "licence": "owner recording"})
        self.assert_produced(code, line, report, ALL[2:])
        record = json.loads((self.dest / "take.wav.provenance.json").read_text())
        self.assertEqual((record["source"], record["category"]), ("recording", "sfx"))
        self.assertEqual(usage.entries(), [])

    def test_bad_input_or_loop_fails_before_anything(self):
        self.project(OWNER, "commercial: false")
        for job, start in (({"input": {"file": "x.wav"}}, "FAIL: job input needs file, source and licence"),
                           ({"loop": True, "prompt": "hit"}, "FAIL: loop is for music or ambience, not sfx")):
            code, line, _ = self.produce(name="bad", **job)
            self.assertEqual(code, 1)
            self.assertTrue(line.startswith(start), line)
        self.assertFalse(self.dest.exists())


if __name__ == "__main__":
    unittest.main()
