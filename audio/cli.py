"""Command line contract for the audio toolkit. Every command prints ONE line, `PASS` or `FAIL: <reason>`, and writes
the full report to disk (default audio/out/<command>/report.json, or --report FILE). Exit codes: 0 PASS, 1 FAIL,
2 usage error. Needs ffmpeg and ffprobe on PATH; never opens an audio device.

  python audio/cli.py process <file> --profile sfx|ui|voice|music|music_loop|ambience --out D [LOOP] [--report FILE]
  python audio/cli.py validate <file|folder> --profile sfx|ui|voice|music|music_loop|ambience [LOOP] [--report FILE]
  LOOP (music_loop only): --length S | --bpm B --bars N [--beats-per-bar 4]
  python audio/cli.py import <file> --source S --licence L [--dest D] [--registry assets.md] [--tool|--model T]
                      [--prompt P|--voice-id V] [--characters N|--credits N] [--category C] [--issue N] [--route R]
                      [--report FILE]
  python audio/cli.py provenance [folder] [--report FILE]
  python audio/cli.py licence <provider> [--route R] [--project D] [--report FILE]
  python audio/cli.py plan <job.json> [--report FILE]   (PASS, FAIL, or `WAIT: <reason>` with exit 0)
  python audio/cli.py generate <plan.json> [--dest D] [--registry assets.md] [--report FILE]   (paid: READY plans only)
  python audio/cli.py produce <job.json> [--dest D] [--registry assets.md] [--report FILE]   (WAIT: exit 0, no call)
  python audio/cli.py usage [--report FILE]   (audio spend per provider, category and operation; then PASS)

Agents call this contract and read API.md; they do not read the modules.
"""
import argparse
import functools
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = HERE / "out"
AUDIO = ("elevenlabs", "lyria")  # the providers whose ledger lines `usage` shows
EXTENSIONS = (".wav", ".ogg", ".mp3", ".flac")  # what `find` counts as a sound

sys.path.insert(0, str(ROOT))  # the folder that holds audio/ and common/
from audio import generate, loop, measure, plan, process, produce, provenance  # noqa: E402
from common import licences, report, usage  # noqa: E402

finish = functools.partial(report.finish, out=OUT)  # default report: audio/out/<command>/report.json


def _tools(name, args):
    """FAIL early when FFmpeg is missing, or None."""
    missing = measure.missing_tools()
    return finish(name, [f"{' and '.join(missing)} not on PATH: install FFmpeg"], {}, args.report) if missing else None


def _length(args, profile):
    """(loop length in seconds or None, usage issue or None) from --length or --bpm/--bars."""
    given = [args.length is not None, args.bpm is not None, args.bars is not None]
    if any(given) and "loop" not in profile:
        return None, f"--length, --bpm and --bars need a loop profile, not {args.profile}"
    if given[0] and any(given[1:]) or given[1] != given[2]:
        return None, "give --length, or --bpm with --bars"
    seconds = loop.length(args.length, args.bpm, args.bars, args.beats_per_bar)
    if any(given) and (seconds is None or seconds <= 0):
        return None, "the loop length must be above 0"
    return seconds, None


def process_command(args):
    """Process one file with a profile into --out, record it in the folder's manifest.json, check the result."""
    failed = _tools("process", args)
    if failed is not None:
        return failed
    profile = measure.profiles()[args.profile]
    seconds, wrong = _length(args, profile)
    if wrong:
        return finish("process", [wrong], {"input": args.file}, args.report)
    try:
        issues, result = process.process(args.file, args.profile, profile, args.out, seconds)
    except RuntimeError as error:
        issues, result = [str(error)], {"input": args.file}
    return finish("process", issues, result, args.report)


def validate_command(args):
    """Check a file, or every audio file under a folder, against a profile."""
    failed = _tools("validate", args)
    if failed is not None:
        return failed
    profile = measure.profiles()[args.profile]
    seconds, wrong = _length(args, profile)
    if wrong:
        return finish("validate", [wrong], {"target": args.target}, args.report)
    files = measure.audio_files(args.target)
    if not files or not files[0].exists():
        return finish("validate", [f"no audio files: {args.target}"], {"target": args.target}, args.report)
    issues, facts = [], {}
    for path in files:
        found, facts[str(path)] = measure.check(path, profile, seconds)
        issues += found
    return finish("validate", issues, {"target": args.target, "profile": args.profile, "files": facts}, args.report)


def import_command(args):
    """Copy an owner-made or generated file into --dest with provenance; never calls a generation API."""
    details = {"tool": args.tool, "model": args.model, "prompt": args.prompt, "voice_id": args.voice_id,
               "characters": args.characters, "credits": args.credits, "issue": args.issue, "category": args.category}
    issues, result = provenance.import_audio(args.file, args.source, args.licence, args.dest, args.registry, details,
                                             route=args.route)
    return finish("import", issues, result or {"input": args.file}, args.report)


def provenance_command(args):
    """FAIL on any audio file under the folder without a provenance record."""
    return finish("provenance", provenance.check(args.folder), {"folder": args.folder}, args.report)


def usage_command(args):
    """Print the audio ledger lines per provider, category and operation, estimated and actual apart."""
    try:
        found = usage.breakdown(AUDIO)
    except ValueError as error:
        return finish("usage", [str(error)], {}, args.report)
    print("\n".join(found))
    return finish("usage", [], {"lines": found}, args.report)


def find_command(args):
    """List the audio files on the default branch of the owner's GitHub repos whose path holds every word, to reuse a sound before making one."""
    def gh(*call, empty_ok=False):
        done = subprocess.run(["gh", *call], capture_output=True, text=True)
        if done.returncode and empty_ok and "empty" in done.stderr:  # a repo with no commits has no tree
            return []
        if done.returncode:
            raise RuntimeError(f"gh: {done.stderr.strip()}")
        return done.stdout.split()
    words = [w.lower() for w in args.words]
    try:
        found = [f"{repo}/{path}" for repo in gh("repo", "list", args.owner, "--limit", "200", "--json", "name", "-q", ".[].name")
                 for path in gh("api", f"repos/{args.owner}/{repo}/git/trees/HEAD?recursive=1", "-q",
                                ".tree[] | select(.type == \"blob\") | .path", empty_ok=True)
                 if path.lower().endswith(EXTENSIONS) and all(w in path.lower() for w in words)]
    except RuntimeError as error:
        return finish("find", [str(error)], {"words": words}, args.report)
    print("\n".join(found) or "no match")
    return finish("find", [], {"words": words, "files": found}, args.report)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="audio/cli.py", description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    names = sorted(measure.profiles())
    make = sub.add_parser("process", help="trim, fade and loudness-normalise one file into a new file")
    make.add_argument("file")
    make.add_argument("--profile", required=True, choices=names)
    make.add_argument("--out", required=True, help="folder for the new file and its manifest.json")
    make.set_defaults(run=process_command)
    check = sub.add_parser("validate", help="check loudness, peak, duration, rate, channels, format, silence")
    check.add_argument("target", help="an audio file or a folder of them")
    check.add_argument("--profile", required=True, choices=names)
    check.set_defaults(run=validate_command)
    imp = sub.add_parser("import", help="copy a file made elsewhere into the game's audio folder with provenance")
    imp.add_argument("file")
    imp.add_argument("--source", required=True, help="elevenlabs, lyria, flow-music, recording, ...")
    imp.add_argument("--licence", required=True, help="the licence or terms it was made under; not empty or unknown")
    imp.add_argument("--dest", default="audio", help="the game's audio folder (default audio)")
    imp.add_argument("--registry", default="assets.md", help="the game's assets.md (default ./assets.md)")
    imp.add_argument("--tool")
    imp.add_argument("--model")
    imp.add_argument("--prompt")
    imp.add_argument("--voice-id")
    imp.add_argument("--characters", type=int, help="ElevenLabs characters spent; adds one usage ledger line")
    imp.add_argument("--credits", type=int)
    imp.add_argument("--category", choices=plan.CATEGORIES, help="music, sfx, voice or ambience, kept on the ledger line")
    imp.add_argument("--issue")
    imp.add_argument("--route", help="the common/licences.json route, e.g. elevenlabs/api/creator (default: the "
                     "project's licence_routes entry for --source)")
    imp.set_defaults(run=import_command)
    pro = sub.add_parser("provenance", help="every audio file has a <name>.provenance.json record")
    pro.add_argument("folder", nargs="?", default="audio")
    pro.set_defaults(run=provenance_command)
    for command in (make, check):
        command.add_argument("--length", type=float, help="loop length in seconds (music_loop)")
        command.add_argument("--bpm", type=float, help="tempo; with --bars sets the loop length (music_loop)")
        command.add_argument("--bars", type=int, help="loop length in bars at --bpm (music_loop)")
        command.add_argument("--beats-per-bar", type=int, default=4, help="beats per bar for --bars (default 4)")
    spent = sub.add_parser("usage", help="audio spend per provider, category and operation (this machine's ledger)")
    spent.set_defaults(run=usage_command)
    look = sub.add_parser("find", help="search every game's assets.md on GitHub for a sound to reuse")
    look.add_argument("words", nargs="+")
    look.add_argument("--owner", required=True, help="GitHub user or org that owns the game repos")
    look.set_defaults(run=find_command)
    for command in (make, check, imp, pro, spent, look):
        command.add_argument("--report", help="where to write the full report")
    licences.add_parser(sub, finish)
    plan.add_parser(sub, finish, functools.partial(report.write_report, out=OUT))
    generate.add_parser(sub, finish)
    produce.add_parser(sub, finish)
    args = parser.parse_args(argv)
    return args.run(args)


if __name__ == "__main__":
    sys.exit(main())
