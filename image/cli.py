"""Command line contract for the image toolkit. Every command prints ONE line, `PASS` or `FAIL: <reason>`, and writes
the full report to disk (default image/out/<command>/report.json, or --report FILE). Exit codes: 0 PASS, 1 FAIL,
2 usage error. System Python with Pillow (image/requirements.txt); no Blender.

  python image/cli.py check <file> [--size WxH] [--pot] [--alpha] [--mode RGBA] [--max-bytes N] [--frame WxH]
  python image/cli.py fit <file> --size WxH --out D [--filter lanczos|nearest] [--trim] [--pad [--pivot P]]
  python image/cli.py sheet-check <sheet.png> --frame WxH [--grid CxR]
  python image/cli.py licence <provider> [--route R] [--project D]   (may this route be used in this project)
  python image/cli.py handoff <job.json>                  (write the request for the owner's tool; prints WAIT:)
  python image/cli.py import <file> --request <request.json> [--dest D]   (copy the result with its provenance record)
  python image/cli.py provenance <dir>                    (FAIL on any image without a provenance record)
  python image/cli.py consistency <dir> --reference <set> [--profile P]   (objective checks; owner_review list)
  python image/cli.py export <file> --out D (--entry E [--appearance A] | --proposal P --change C) [--note N]
                         [--image-id I] [--source <imported original>]   (LorEvolve proposal files; never uploads)

Agents call this contract and read API.md; they do not read the modules.
"""
import argparse
import functools
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = HERE / "out"

sys.path.insert(0, str(ROOT))  # the folder that holds image/ and common/
from common import licences, report  # noqa: E402
from image import consistency, export, handoff, ops  # noqa: E402

finish = functools.partial(report.finish, out=OUT)  # default report: image/out/<command>/report.json


def _size(text):
    """WxH or one number for a square, as asset/cli.py reads --frame."""
    width, _, height = text.lower().partition("x")
    try:
        return int(width), int(height or width)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not WxH: {text!r}") from None


def _pivot(text):
    """center, bottom, bottom-left, or x,y in pixels of the output frame."""
    if text in ops.PIVOTS:
        return text
    try:
        x, y = map(float, text.split(","))
        return x, y
    except ValueError:
        raise argparse.ArgumentTypeError(f"not {', '.join(ops.PIVOTS)} or x,y: {text!r}") from None


def check_command(args):
    """Check one image against the limits given."""
    issues, facts = ops.check(args.file, args.size, args.pot, args.alpha, args.mode, args.max_bytes, args.frame)
    return finish("check", issues, facts, args.report)


def fit_command(args):
    """Trim, scale to fit and pad one image into a new file under --out."""
    issues, result = ops.fit(args.file, args.out, args.size, args.filter, args.trim, args.pad, args.pivot)
    return finish("fit", issues, result, args.report)


def sheet_check_command(args):
    """Check a sprite sheet's frame size, grid and transparency, like asset `sprite-check`."""
    return finish("sheet-check", ops.sheet_issues(args.sheet, args.frame, args.grid), {"sheet": args.sheet},
                  args.report)


def handoff_command(args):
    """Write the request for the owner's authorized tool and stop with WAIT:; FAIL writes no request."""
    issues, result, path = handoff.handoff(args.job)
    if issues:
        return finish("handoff", issues, result, args.report)
    report.write_report("handoff", {"command": "handoff", "passed": True, "issues": [], **result}, args.report, OUT)
    print(f"WAIT: make the image in {result['tool']} from {path}, then run "
          f"image/cli.py import <file> --request {path}")
    return 0


def import_command(args):
    """Copy the owner's result with its request and licence record; never calls an image API."""
    issues, result = handoff.import_image(args.file, args.request, args.dest)
    return finish("import", issues, result or {"input": args.file}, args.report)


def provenance_command(args):
    """FAIL naming every image under the folder without a provenance record."""
    return finish("provenance", handoff.check(args.folder), {"folder": args.folder}, args.report)


def consistency_command(args):
    """Objective PASS/FAIL of every sprite under the folder against the reference set; subjective items are listed
    for the owner with no verdict."""
    issues, result = consistency.consistency(args.folder, args.reference, args.profile)
    return finish("consistency", issues, result, args.report)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="image/cli.py", description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("check", help="size, power of two, alpha, empty or clipped frames, colour mode, bytes")
    check.add_argument("file")
    check.add_argument("--size", type=_size, help="exact size, WxH")
    check.add_argument("--pot", action="store_true", help="each side a power of two")
    check.add_argument("--alpha", action="store_true", help="has an alpha channel")
    check.add_argument("--mode", help="Pillow colour mode, e.g. RGBA, RGB, P, L")
    check.add_argument("--max-bytes", type=int, help="largest file size in bytes")
    check.add_argument("--frame", type=_size, help="frame size, WxH: each frame non-empty and off its edge")
    check.set_defaults(run=check_command)
    fit = sub.add_parser("fit", help="trim, scale to fit and pad into a new file; never overwrites")
    fit.add_argument("file")
    fit.add_argument("--size", type=_size, required=True, help="target, WxH: the image fits inside it")
    fit.add_argument("--out", required=True, help="folder for the new <stem>.png; not the input's own file")
    fit.add_argument("--filter", choices=sorted(ops.FILTERS), default="lanczos",
                     help="nearest keeps pixel-art edges and colours; lanczos (default) for painted art")
    fit.add_argument("--trim", action="store_true", help="crop to visible pixels first")
    fit.add_argument("--pad", action="store_true", help="pad to a transparent canvas of exactly --size")
    fit.add_argument("--pivot", type=_pivot, help="with --pad: center (default), bottom, bottom-left, or x,y frame "
                                                  "pixel the image's bottom centre stands on")
    fit.set_defaults(run=fit_command)
    sheet = sub.add_parser("sheet-check", help="check a sprite sheet, same issues as asset sprite-check")
    sheet.add_argument("sheet")
    sheet.add_argument("--frame", type=_size, required=True, help="frame size, WxH or one number")
    sheet.add_argument("--grid", type=_size, help="expected columns x rows")
    sheet.set_defaults(run=sheet_check_command)
    hand = sub.add_parser("handoff", help="write the image request for the owner's tool and stop with WAIT:")
    hand.add_argument("job", help="job.json: name, prompt, size, target, references, style_notes, provider layers")
    hand.set_defaults(run=handoff_command)
    imp = sub.add_parser("import", help="copy an image made from a handoff request, with its provenance record")
    imp.add_argument("file")
    imp.add_argument("--request", help="the request.json handoff wrote; required, an import without one FAILs")
    imp.add_argument("--dest", help="folder to copy into (default: the request's target file)")
    imp.set_defaults(run=import_command)
    pro = sub.add_parser("provenance", help="every image under the folder has a <name>.provenance.json record")
    pro.add_argument("folder", help="folder (or one image) to check")
    pro.set_defaults(run=provenance_command)
    con = sub.add_parser("consistency", help="size, pivot, alpha, palette, outline and frame grid against a "
                                             "reference set; style is listed for the owner, never scored")
    con.add_argument("folder", help="folder (or one image) of sprites to check")
    con.add_argument("--reference", required=True, help="folder (or one image) of approved sprites, one size")
    con.add_argument("--profile", help="JSON thresholds overriding the defaults (API.md)")
    con.set_defaults(run=consistency_command)
    for command in (check, fit, sheet, hand, imp, pro, con):
        command.add_argument("--report", help="where to write the full report")
    licences.add_parser(sub, finish)
    export.add_parser(sub, finish)
    args = parser.parse_args(argv)
    return args.run(args)


if __name__ == "__main__":
    sys.exit(main())
