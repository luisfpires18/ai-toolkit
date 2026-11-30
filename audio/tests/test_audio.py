"""audio/cli.py process and validate on generated test tones. Needs ffmpeg and ffprobe on PATH; never plays sound."""
import contextlib
import hashlib
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # the folder that holds audio/ and common/
from audio import cli, measure  # noqa: E402

TOOLS = shutil.which("ffmpeg") and shutil.which("ffprobe")
SKIP = "ffmpeg and ffprobe are not on PATH: install FFmpeg to run the audio tests"
DEVICES = {"alsa", "pulse", "sdl", "sdl2", "oss", "openal", "audiotoolbox", "coreaudio", "dshow", "wasapi", "ao",
           "jack", "sndio", "opengl"}


def tone(path, seconds=2.0, lead=0.0, rate=44100, channels=2, volume=-12):
    """A 440 Hz test tone, optionally after `lead` seconds of silence, written to path."""
    graph = f"sine=f=440:d={seconds},volume={volume}dB"
    if lead:
        graph += f",adelay={int(lead * 1000)}:all=1"
    subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i", graph,
                    "-ar", str(rate), "-ac", str(channels), "-c:a", "pcm_s16le", str(path)], check=True)
    return Path(path)


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def cli_run(*argv):
    """Run the CLI in process; return (exit code, the printed line, the JSON report)."""
    report = Path(tempfile.mkdtemp()) / "report.json"
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = cli.main([*map(str, argv), "--report", str(report)])
    return code, out.getvalue().strip(), json.loads(report.read_text())


@unittest.skipUnless(TOOLS, SKIP)
class ProcessTest(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        self.source = tone(self.folder / "tone.wav", lead=0.3)

    def test_sfx_tone_lands_within_one_lu_and_under_the_true_peak_limit(self):
        code, line, report = cli_run("process", self.source, "--profile", "sfx", "--out", self.folder / "out")
        self.assertEqual((code, line), (0, "PASS"))
        self.assertLessEqual(abs(report["measured"]["integrated_lufs"] - -16), 1)
        self.assertLessEqual(report["measured"]["true_peak_dbtp"], -1)
        facts = measure.probe(self.folder / "out" / "tone.wav")
        self.assertEqual((facts["sample_rate"], facts["channels"], facts["codec"]), (48000, 1, "pcm_s16le"))
        self.assertLess(facts["duration"], 2.05, "the 0.3 s of leading silence is trimmed")

    def test_manifest_records_source_hash_profile_ffmpeg_and_loudness(self):
        cli_run("process", self.source, "--profile", "sfx", "--out", self.folder / "out")
        entry = json.loads((self.folder / "out" / "manifest.json").read_text())["files"]["tone.wav"]
        self.assertEqual(entry["source_sha256"], digest(self.source))
        self.assertEqual(entry["sha256"], digest(self.folder / "out" / "tone.wav"))
        self.assertEqual(entry["profile"], "sfx")
        self.assertTrue(entry["ffmpeg"].startswith("ffmpeg version"))
        self.assertIn("loudnorm", entry["filter"])
        self.assertAlmostEqual(entry["measured"]["integrated_lufs"], -16, delta=1)

    def test_every_profile_reaches_its_targets(self):
        long = tone(self.folder / "long.wav", seconds=11)
        for name, profile in measure.profiles().items():
            with self.subTest(profile=name):
                source = long if profile["min_duration"] > 2 else self.source
                code, line, report = cli_run("process", source, "--profile", name, "--out", self.folder / name)
                self.assertEqual((code, line), (0, "PASS"), report["issues"])
                self.assertLessEqual(abs(report["measured"]["integrated_lufs"] - profile["loudness"]), 1)
                self.assertLessEqual(report["measured"]["true_peak_dbtp"], profile["true_peak"])

    def test_refuses_an_existing_output_and_changes_nothing(self):
        out = self.folder / "out"
        out.mkdir()
        (out / "tone.wav").write_bytes(b"keep me")
        before = digest(self.source)
        code, line, _ = cli_run("process", self.source, "--profile", "sfx", "--out", out)
        self.assertEqual(code, 1)
        self.assertTrue(line.startswith("FAIL: output exists, not overwritten"), line)
        self.assertEqual((out / "tone.wav").read_bytes(), b"keep me")
        self.assertEqual(digest(self.source), before)
        self.assertFalse((out / "manifest.json").exists())

    def test_refuses_to_write_over_its_input(self):
        before = digest(self.source)
        code, line, _ = cli_run("process", self.source, "--profile", "sfx", "--out", self.folder)
        self.assertEqual(code, 1)
        self.assertTrue(line.startswith("FAIL: output would overwrite the input"), line)
        self.assertEqual(digest(self.source), before)
        self.assertEqual(sorted(p.name for p in self.folder.iterdir()), ["tone.wav"])

    def test_no_command_opens_an_audio_device(self):
        commands, real = [], subprocess.run

        def spy(command, *args, **kwargs):
            commands.append([str(part) for part in command])
            return real(command, *args, **kwargs)

        with mock.patch.object(measure.subprocess, "run", spy):
            cli_run("process", self.source, "--profile", "sfx", "--out", self.folder / "out")
            cli_run("validate", self.folder / "out", "--profile", "sfx")
        self.assertTrue(commands)
        for command in commands:
            self.assertIn(Path(command[0]).stem, ("ffmpeg", "ffprobe"), command)
            formats = {command[i + 1] for i, part in enumerate(command[:-1]) if part == "-f"}
            self.assertFalse(formats & DEVICES, command)
            if command[0] == "ffmpeg" and command[1:] != ["-version"]:
                last = command[-1]
                self.assertTrue(last == "-" and formats == {"null"} or Path(last).suffix in (".wav", ".ogg"),
                                command)


@unittest.skipUnless(TOOLS, SKIP)
class ValidateTest(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)

    def test_two_seconds_of_leading_silence_fails_and_names_the_check(self):
        # right rate, channels, format and roughly the right loudness, so silence is what fails
        path = tone(self.folder / "late.wav", seconds=1, lead=2, rate=48000, channels=1, volume=6.7)
        code, line, report = cli_run("validate", path, "--profile", "sfx")
        self.assertEqual(code, 1)
        self.assertTrue(line.startswith(f"FAIL: {path}: leading_silence: 2."), line)
        self.assertEqual([i.split(": ")[1] for i in report["issues"]], ["leading_silence"])

    def test_each_issue_names_its_check(self):
        path = tone(self.folder / "raw.wav", seconds=0.5, lead=1)
        _, _, report = cli_run("validate", path, "--profile", "music")
        checks = {issue.split(": ")[1] for issue in report["issues"]}
        self.assertEqual(checks, {"format", "codec", "sample_rate", "duration", "loudness", "leading_silence"})

    def test_a_folder_of_processed_files_passes(self):
        source = tone(self.folder / "a.wav")
        cli_run("process", source, "--profile", "ui", "--out", self.folder / "ui")
        code, line, report = cli_run("validate", self.folder / "ui", "--profile", "ui")
        self.assertEqual((code, line), (0, "PASS"))
        self.assertEqual(list(report["files"]), [str(self.folder / "ui" / "a.wav")])

    def test_a_folder_with_no_audio_fails(self):
        code, line, _ = cli_run("validate", self.folder, "--profile", "sfx")
        self.assertEqual((code, line), (1, f"FAIL: no audio files: {self.folder}"))


class NoFFmpegTest(unittest.TestCase):
    def test_missing_ffmpeg_fails_with_a_clear_reason(self):
        with mock.patch.object(measure.shutil, "which", return_value=None):
            code, line, _ = cli_run("validate", "x.wav", "--profile", "sfx")
        self.assertEqual((code, line), (1, "FAIL: ffmpeg and ffprobe not on PATH: install FFmpeg"))


if __name__ == "__main__":
    unittest.main()
