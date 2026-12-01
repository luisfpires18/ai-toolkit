"""Command line contract for the audio toolkit. Every command prints ONE line, `PASS` or `FAIL: <reason>`, and writes
the full report to disk (default audio/out/<command>/report.json, or --report FILE). Exit codes: 0 PASS, 1 FAIL,
2 usage error. Needs ffmpeg and ffprobe on PATH; never opens an audio device.

  python audio/cli.py process <file> --profile sfx|ui|voice|music|ambience --out D [--report FILE]
  python audio/cli.py validate <file|folder> --profile sfx|ui|voice|music|ambience [--report FILE]
  python audio/cli.py import <file> --source S --licence L [--dest D] [--registry assets.md] [--tool|--model T]
                      [--prompt P|--voice-id V] [--characters N|--credits N] [--issue N] [--route R] [--report FILE]
  python audio/cli.py provenance [folder] [--report FILE]
  python audio/cli.py licence <provider> [--route R] [--project D] [--report FILE]

Agents call this contract and read API.md; they do not read the modules.
"""
import argparse
import functools
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = HERE / "out"

sys.path.insert(0, str(ROOT))  # the folder that holds audio/ and common/
from audio import measure, process, provenance  # noqa: E402
from common import licences, report  # noqa: E402

finish = functools.partial(report.finish, out=OUT)  # default report: audio/out/<command>/report.json


def _tools(name, args):
    """FAIL early when FFmpeg is missing, or None."""
    missing = measure.missing_tools()
    return finish(name, [f"{' and '.join(missing)} not on PATH: install FFmpeg"], {}, args.report) if missing else None


def process_command(args):
    """Process one file with a profile into --out, record it in the folder's manifest.json, check the result."""
    failed = _tools("process", args)
    if failed is not None:
        return failed
    try:
        issues, result = process.process(args.file, args.profile, measure.profiles()[args.profile], args.out)
    except RuntimeError as error:
        issues, result = [str(error)], {"input": args.file}
    return finish("process", issues, result, args.report)


def validate_command(args):
    """Check a file, or every audio file under a folder, against a profile."""
    failed = _tools("validate", args)
    if failed is not None:
        return failed
    profile = measure.profiles()[args.profile]
    files = measure.audio_files(args.target)
    if not files or not files[0].exists():
        return finish("validate", [f"no audio files: {args.target}"], {"target": args.target}, args.report)
    issues, facts = [], {}
    for path in files:
        found, facts[str(path)] = measure.check(path, profile)
        issues += found
    return finish("validate", issues, {"target": args.target, "profile": args.profile, "files": facts}, args.report)


def import_command(args):
    """Copy an owner-made or generated file into --dest with provenance; never calls a generation API."""
    details = {"tool": args.tool, "model": args.model, "prompt": args.prompt, "voice_id": args.voice_id,
               "characters": args.characters, "credits": args.credits, "issue": args.issue}
    issues, result = provenance.import_audio(args.file, args.source, args.licence, args.dest, args.registry, details,
                                             route=args.route)
    return finish("import", issues, result or {"input": args.file}, args.report)


def provenance_command(args):
    """FAIL on any audio file under the folder without a provenance record."""
    return finish("provenance", provenance.check(args.folder), {"folder": args.folder}, args.report)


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
    imp.add_argument("--issue")
    imp.add_argument("--route", help="the common/licences.json route, e.g. elevenlabs/api/creator (default: the "
                     "project's licence_routes entry for --source)")
    imp.set_defaults(run=import_command)
    pro = sub.add_parser("provenance", help="every audio file has a <name>.provenance.json record")
    pro.add_argument("folder", nargs="?", default="audio")
    pro.set_defaults(run=provenance_command)
    for command in (make, check, imp, pro):
        command.add_argument("--report", help="where to write the full report")
    licences.add_parser(sub, finish)
    args = parser.parse_args(argv)
    return args.run(args)


if __name__ == "__main__":
    sys.exit(main())
