"""music_loop: loop cutting and seam checks on generated tones. Needs ffmpeg and ffprobe on PATH; never plays sound."""
import copy
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # the folder that holds audio/ and common/
from audio import measure, process  # noqa: E402
from test_audio import SKIP, TOOLS, cli_run  # noqa: E402

# 440.0625 Hz runs 1760.25 cycles in 4 s, so the file ends at a peak and restarts at zero: a hard seam
HARD = "sine=f=440.0625:d=4,volume=-12dB"


def render(path, graph):
    """One lavfi graph to a 48 kHz stereo WAV."""
    subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i", graph,
                    "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(path)], check=True)
    return Path(path)


def checks(report):
    return {issue.split(": ")[1] for issue in report["issues"]}


@unittest.skipUnless(TOOLS, SKIP)
class LoopTest(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        self.hard = render(self.folder / "hard.wav", HARD)
        self.settings = measure.profiles()["music_loop"]["loop"]

    def test_hard_seam_fails_validate_and_the_processed_loop_passes(self):
        _, _, raw = cli_run("validate", self.hard, "--profile", "music_loop")
        self.assertIn("seam_step", checks(raw))
        code, line, report = cli_run("process", self.hard, "--profile", "music_loop", "--out", self.folder / "out",
                                     "--length", 3)
        self.assertEqual((code, line), (0, "PASS"), report["issues"])
        self.assertLessEqual(report["measured"]["seam_step_ratio"], self.settings["max_seam_step_ratio"])
        code, line, _ = cli_run("validate", self.folder / "out" / "hard.ogg", "--profile", "music_loop", "--length", 3)
        self.assertEqual((code, line), (0, "PASS"))

    def test_bpm_and_bars_set_the_length_and_the_loop_tags(self):
        code, _, report = cli_run("process", self.hard, "--profile", "music_loop", "--out", self.folder / "out",
                                  "--bpm", 120, "--bars", 1)
        self.assertEqual(code, 0, report["issues"])
        output = self.folder / "out" / "hard.ogg"
        self.assertLessEqual(abs(measure.probe(output)["duration"] - 2.0), self.settings["length_tolerance"])
        tags = measure.run(["ffprobe", "-v", "error", "-show_entries", "stream_tags", "-of", "json", str(output)])
        self.assertEqual({k: v for k, v in json.loads(tags)["streams"][0]["tags"].items() if k.startswith("LOOP")},
                         {"LOOPSTART": "0", "LOOPLENGTH": "96000"})
        entry = json.loads((self.folder / "out" / "manifest.json").read_text())["files"]["hard.ogg"]
        self.assertEqual((entry["loop"]["samples"], entry["loop"]["seam"]), (96000, "crossfade"))

    def test_zero_crossing_seam_passes_within_the_length_tolerance(self):
        profile = copy.deepcopy(measure.profiles()["music_loop"])
        profile["loop"]["seam"] = "zero_crossing"
        issues, report = process.process(self.hard, "music_loop", profile, self.folder / "zc", 3.0)
        self.assertEqual(issues, [])
        self.assertLessEqual(abs(report["measured"]["duration"] - 3.0), self.settings["length_tolerance"])
        self.assertNotIn("acrossfade", report["loop"]["filter"])

    def test_a_level_jump_fails_seam_rms(self):
        path = render(self.folder / "drop.wav", "sine=f=440:d=4,volume='if(lt(t,3.5),1,0.1)':eval=frame")
        _, _, report = cli_run("validate", path, "--profile", "music_loop")
        self.assertIn("seam_rms", checks(report))

    def test_a_timbre_change_fails_seam_spectral(self):
        path = render(self.folder / "bright.wav", "sine=f=440:d=2[a];sine=f=3000:d=2[b];[a][b]concat=n=2:v=0:a=1")
        _, _, report = cli_run("validate", path, "--profile", "music_loop")
        self.assertIn("seam_spectral", checks(report))

    def test_a_loop_off_its_length_fails_loop_length(self):
        cli_run("process", self.hard, "--profile", "music_loop", "--out", self.folder / "out", "--length", 3)
        _, _, report = cli_run("validate", self.folder / "out" / "hard.ogg", "--profile", "music_loop",
                               "--length", 2.5)
        self.assertEqual(checks(report), {"loop_length"})

    def test_a_source_too_short_for_length_and_crossfade_writes_nothing(self):
        code, line, _ = cli_run("process", self.hard, "--profile", "music_loop", "--out", self.folder / "out",
                                "--length", 3.99)
        self.assertEqual(code, 1)
        self.assertTrue(line.startswith("FAIL: loop: source is 4.000 s"), line)
        self.assertFalse((self.folder / "out" / "hard.ogg").exists())

    def test_loop_options_need_a_loop_profile_and_a_whole_length(self):
        for argv, reason in (([self.hard, "--profile", "music", "--length", 3], "need a loop profile"),
                             ([self.hard, "--profile", "music_loop", "--bpm", 120], "give --length, or --bpm"),
                             ([self.hard, "--profile", "music_loop", "--length", 0], "must be above 0")):
            with self.subTest(argv=argv):
                code, line, _ = cli_run("process", *argv, "--out", self.folder / "out")
                self.assertEqual(code, 1)
                self.assertIn(reason, line)

    def test_non_loop_profiles_get_no_seam_checks(self):
        self.assertEqual([n for n, p in measure.profiles().items() if "loop" in p], ["music_loop"])
        _, _, report = cli_run("validate", self.hard, "--profile", "music")
        facts = report["files"][str(self.hard)]
        self.assertFalse([k for k in facts if k.startswith("seam")] or [c for c in checks(report) if "seam" in c])


if __name__ == "__main__":
    unittest.main()
