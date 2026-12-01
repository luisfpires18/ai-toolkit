"""Command line contract for the asset toolkit. Every command prints ONE line, `PASS` or `FAIL: <reason>`, and writes
the full report to disk (default asset/out/<command>/report.json, or --report FILE). Exit codes: 0 PASS, 1 FAIL,
2 usage error.

  bash scripts/blender.sh asset/cli.py validate <manifest.json> [--contract CLASS [--override FILE]] [--legacy FILE] [--report FILE]   (needs Blender: imports bpy)
  python asset/cli.py engine smoke [--engines unity unreal godot] [--report FILE]  (system Python, no bpy)
  python asset/cli.py source <name> [--provider meshy|tripo|polyhaven] [--prompt P] [--yes] [--blender]   (system Python, network)
  python asset/cli.py reference record <image> --entry E --image-id I --pose tpose|stance|none [--out D]
  python asset/cli.py provenance [folders...] [--legacy FILE]                                      (system Python)
  python asset/cli.py usage [--report FILE]      (system Python; prints one line per provider, then the verdict)
  bash scripts/blender.sh asset/cli.py sprite <model> [--angles N] [--anims A B] [--frames F] [--size PX]
  bash scripts/blender.sh asset/cli.py sprite-check <sheet.png> --frame WxH [--grid CxR]
  bash scripts/blender.sh asset/cli.py atlas <sheets...> --engine godot|rpgmaker|unity --out D [--angles N] [--frame WxH]
  bash scripts/blender.sh asset/cli.py animation-check <model> --type humanoid|quadruped [--out D]

Agents call this contract and read API.md; they do not read the modules.
"""
import argparse
import functools
import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = HERE / "out"

sys.path.insert(0, str(ROOT))  # the folder that holds common/
from common import report  # noqa: E402

finish = functools.partial(report.finish, out=OUT)  # default report: asset/out/<command>/report.json


def validate(args):
    """Check a manifest.json: schema known, every listed file present, texture hashes unchanged, entries valid."""
    try:
        sys.path.insert(0, str(ROOT))
        from asset import validate as checks  # imports bpy, so this only works under scripts/blender.sh
    except ImportError as error:
        return finish("validate", [f"cannot import the toolkit, run through scripts/blender.sh: {error}"], {},
                      args.report)
    manifest = Path(args.manifest)
    if args.contract:
        issues = checks.contract_issues(manifest, args.contract, args.override)
    elif args.override:
        issues = ["--override needs --contract"]
    else:
        issues = checks.manifest_issues(manifest)
    return finish("validate", issues, {"manifest": str(manifest)}, args.report)


def _source_module():
    sys.path.insert(0, str(HERE))  # source.py is stdlib only; the asset package imports bpy
    import source
    return source


def source(args):
    """One model through the owner's provider (--provider, ASSET_PROVIDER or .ai/PROJECT.md), or record one fetched by
    hand; write its assets.md row."""
    src = _source_module()
    processing = "Blender" if args.blender else "-"
    if args.record:
        if not args.licence:
            return finish("source", ["--record needs --licence"], {}, args.report)
        if not args.provider and (args.task_id or args.model):
            return finish("source", ["--task-id and --model need --provider"], {}, args.report)
        if args.accepted and not (args.provider and args.task_id):
            return finish("source", ["--accepted needs --provider and --task-id"], {}, args.report)
        src.record(args.registry, args.name, args.record, args.licence, processing)
        report = {"source": args.record}
        if args.accepted:
            if not src.usage.accept(args.provider, args.task_id):
                return finish("source", [f"no usage ledger line for {args.provider} task {args.task_id}"], report,
                              args.report)
            report["accepted"] = args.task_id
        if args.provider in src.PAID_SOURCES:  # a model made through the Meshy or Tripo MCP
            try:
                report["provenance"] = str(src.record_provenance(args.out, args.name, args.provider, args.task_id,
                                                                 args.prompt, args.model, args.licence, None, args.reference))
            except (OSError, ValueError) as error:  # bad --reference file
                return finish("source", [f"--reference: {error}"], report, args.report)
        return finish("source", [], report, args.report)
    try:
        issues, report = src.source(args.name, args.out, args.registry, args.prompt, os.environ, args.yes, args.free,
                                    processing, args.provider)
    except (OSError, ValueError, KeyError, RuntimeError) as error:
        issues, report = [f"{type(error).__name__}: {error}"], {}
    return finish("source", issues, report, args.report)


def provenance(args):
    """Every file under the asset folders needs an assets.md row with a source and a licence."""
    return finish("provenance", _source_module().provenance_issues(args.registry, args.folders),
                  {"folders": args.folders}, args.report)


def usage_report(args):
    """Per provider: allowance, this machine's estimated and actual spend, the provider's account balance, then the
    euro economics; `usage reconcile` takes a balance snapshot and flags windows with credits no ledger line explains."""
    src = _source_module()
    if args.action == "reconcile":
        for name, balance in src.balances(os.environ).items():
            src.economics.snapshot(name, balance)
        issues, windows = src.economics.reconcile_report()
        print("\n".join(f"{w['provider']}: {w['start']} to {w['end']}: dropped {w['drop']}, explained {w['explained']}, "
                        f"unexplained {w['unexplained']}" for w in windows) or "no balance drops recorded")
        return finish("usage reconcile", issues, {"windows": windows}, args.report)
    try:
        issues, rows = src.usage.report(src.balances(os.environ))
    except ValueError as error:  # an allowances file that is not {"provider": number}
        return finish("usage", [str(error)], {}, args.report)
    try:
        extra = src.economics.economics()
    except ValueError as error:  # a plans.json that is not the documented shape
        return finish("usage", [str(error)], {}, args.report)
    print("\n".join(src.usage.lines(rows) + extra))
    return finish("usage", issues, {"rows": rows, "economics": extra}, args.report)


def _size(text):
    width, _, height = text.lower().partition("x")
    return int(width), int(height or width)


def sprite(args):
    """Render one sprite sheet per animation from a 3D model, then check each sheet."""
    sys.path.insert(0, str(ROOT))
    from asset import sprite as sheets  # imports bpy: run through scripts/blender.sh
    made = sheets.sheets(args.model, args.out, args.angles, args.anims, args.frames, args.size, args.elevation)
    issues = [f"{p.name}: {i}" for p in made.values() for i in sheets.sheet_issues(p, (args.size, args.size))]
    return finish("sprite", issues, {"sheets": {k: str(v) for k, v in made.items()}, "frame": args.size,
                                     "grid": [args.frames, args.angles]}, args.report)


def sprite_check(args):
    """Check a sprite sheet's frame size, grid and transparency."""
    sys.path.insert(0, str(ROOT))
    from asset import sprite as sheets
    return finish("sprite-check", sheets.sheet_issues(args.sheet, _size(args.frame), args.grid and _size(args.grid)),
                  {"sheet": args.sheet}, args.report)


def atlas(args):
    """Pack sprite sheets into an atlas and the engine's files."""
    sys.path.insert(0, str(ROOT))
    from asset import atlas as packing
    issues, report = packing.atlas(args.sheets, args.engine, args.out, args.angles, args.frame and _size(args.frame),
                                   args.res)
    return finish("atlas", issues, report, args.report)


def engine_smoke(args):
    """Run engines/smoke.py (imports the fixtures into the engines found) and fold its report into one verdict."""
    OUT.joinpath("engine").mkdir(parents=True, exist_ok=True)
    command = [sys.executable, str(HERE / "engines" / "smoke.py"), "--engines", *args.engines]
    log = OUT / "engine" / "smoke.log"
    try:
        run = subprocess.run(command, capture_output=True, text=True, cwd=ROOT)
    except OSError as error:
        return finish("engine-smoke", [f"could not start smoke.py: {error}"], {}, args.report)
    log.write_text(run.stdout + run.stderr)
    smoke = HERE / "out" / "engines" / "report.json"
    try:
        summary = json.loads(smoke.read_text()) if run.returncode in (0, 1) else None
    except (OSError, ValueError):
        summary = None
    if summary is None:
        lines = (run.stderr or run.stdout).strip().splitlines()
        return finish("engine-smoke", [lines[-1] if lines else f"smoke.py exited {run.returncode}"],
                      {"log": str(log)}, args.report)
    issues = [f"{r['engine']} {r['fixture']} {r['check']}: {r['detail']}" for r in summary["rows"]
              if r["status"] != "pass"]
    if run.returncode and not issues:
        issues = [f"smoke.py exited {run.returncode}"]
    return finish("engine-smoke", issues, {"log": str(log), "smoke_report": str(smoke), "rows": summary["rows"],
                                           "versions": summary["versions"]}, args.report)


def animation_check(args):
    """Check a rigged .glb, .fbx or .blend's clips against the animation contract of --type, and render one preview
    strip per clip to OUT/<model>_<clip>.png."""
    sys.path.insert(0, str(ROOT))
    import bpy
    from asset import anim, render, reset_scene, validate  # imports bpy: run through scripts/blender.sh
    model = Path(args.model)
    try:
        if model.suffix.lower() == ".blend":
            bpy.ops.wm.open_mainfile(filepath=str(model))
        else:
            reset_scene()
            load = {".glb": bpy.ops.import_scene.gltf, ".gltf": bpy.ops.import_scene.gltf,
                    ".fbx": bpy.ops.import_scene.fbx}.get(model.suffix.lower())
            if load is None:
                raise ValueError(f"cannot load {model.name}: use .glb, .gltf, .fbx or .blend")
            load(filepath=str(model))
        arms = [o for o in bpy.context.scene.objects if o.type == "ARMATURE"]
        if not arms:
            raise ValueError(f"no armature in {model.name}")
        report = validate.animation_report(arms[0], args.type)
        previews = {}
        if arms[0].animation_data:
            render.studio(samples=8, resolution=(256, 256))
            for action in anim.clips(arms[0]):
                previews[action.name] = str(render.clip_strip(arms[0], action, Path(args.out) / f"{model.stem}_{action.name}.png"))
    except (OSError, ValueError, RuntimeError) as error:
        return finish("animation-check", [f"{type(error).__name__}: {error}"], {"model": str(model)}, args.report)
    return finish("animation-check", report.pop("issues"), {"model": str(model), **report, "previews": previews}, args.report)


def parser():
    top = argparse.ArgumentParser(prog="cli.py", description=__doc__.split("\n\n")[0])
    sub = top.add_subparsers(dest="command", required=True)
    check = sub.add_parser("validate", help="check a manifest.json")
    check.add_argument("manifest")
    check.add_argument("--report", help="where to write the full report")
    check.add_argument("--contract", help="also check against asset/contracts/classes/<class>.json "
                       "(prop, weapon, character, building, environment)")
    check.add_argument("--override", help="a game's JSON file replacing contract keys (needs --contract)")
    check.set_defaults(run=validate)
    engine = sub.add_parser("engine", help="engine checks").add_subparsers(dest="action", required=True)
    smoke = engine.add_parser("smoke", help="import fixtures into Unity, Unreal and Godot and compare")
    smoke.add_argument("--engines", nargs="*", default=["unity", "unreal", "godot"])
    smoke.add_argument("--report", help="where to write the full report")
    smoke.set_defaults(run=engine_smoke)
    get = sub.add_parser("source", help="find or generate one model and record it in assets.md")
    get.add_argument("name")
    get.add_argument("--prompt", help="text for Meshy or Tripo (default: the name)")
    get.add_argument("--yes", action="store_true", help="the owner approved spending credits")
    get.add_argument("--free", action="store_true", help="deprecated: same as --provider polyhaven")
    get.add_argument("--blender", action="store_true", help="the asset was adjusted in Blender")
    get.add_argument("--record", metavar="SOURCE", help="only write the row, for a model fetched by hand")
    get.add_argument("--licence", help="licence for --record")
    get.add_argument("--accepted", action="store_true", help="with --record --provider --task-id: the owner accepted "
                     "the asset; marks its usage ledger line (for EUR per accepted asset)")
    get.add_argument("--provider", choices=["meshy", "tripo", "polyhaven"], help="the owner's provider (wins over "
                     "ASSET_PROVIDER and .ai/PROJECT.md asset_provider:); with --record, the one that made the model "
                     "(meshy or tripo write provenance.json)")
    get.add_argument("--reference", help="with --record --provider: a reference.json to put in provenance.json")
    get.add_argument("--task-id", help="provider task id for --record --provider")
    get.add_argument("--model", help="model version for --record --provider")
    get.add_argument("--out", default="assets", help="the model goes to OUT/<name>/")
    get.add_argument("--registry", default="assets.md")
    get.add_argument("--report", help="where to write the full report")
    get.set_defaults(run=source)
    prov = sub.add_parser("provenance", help="every asset file has an assets.md row with source and licence")
    prov.add_argument("folders", nargs="*", default=["assets"])
    prov.add_argument("--registry", default="assets.md")
    prov.add_argument("--report", help="where to write the full report")
    prov.set_defaults(run=provenance)
    for hook in (_source_module().ref_module, *map(__import__, ("generation", "recipe", "palette", "produce", "legacy", "licence"))): hook.add_parser(sub, finish)
    spent = sub.add_parser("usage", help="allowance, local estimated and actual spend, account balance per provider")
    spent.add_argument("action", nargs="?", choices=["reconcile"], help="reconcile: match balance drops to ledger lines")
    spent.add_argument("--report", help="where to write the full report")
    spent.set_defaults(run=usage_report)
    draw = sub.add_parser("sprite", help="render 2D sprite sheets from a 3D model")
    draw.add_argument("model")
    draw.add_argument("--angles", type=int, default=8)
    draw.add_argument("--anims", nargs="*", help="animation names (default: all)")
    draw.add_argument("--frames", type=int, default=8, help="frames per animation")
    draw.add_argument("--size", type=int, default=128, help="frame size in pixels")
    draw.add_argument("--elevation", type=float, default=30.0, help="camera angle above the ground, degrees")
    draw.add_argument("--out", default=str(OUT / "sprite"))
    draw.add_argument("--report", help="where to write the full report")
    draw.set_defaults(run=sprite)
    check2d = sub.add_parser("sprite-check", help="check a sprite sheet")
    check2d.add_argument("sheet")
    check2d.add_argument("--frame", required=True, help="frame size, WxH or one number")
    check2d.add_argument("--grid", help="expected columns x rows")
    check2d.add_argument("--report", help="where to write the full report")
    check2d.set_defaults(run=sprite_check)
    pack = sub.add_parser("atlas", help="pack sprite sheets into an atlas and engine files")
    pack.add_argument("sheets", nargs="+", help="sheets from `sprite`: rows are angles, columns frames")
    pack.add_argument("--engine", required=True, choices=["godot", "rpgmaker", "unity"])
    pack.add_argument("--out", required=True, help="folder for the atlas and engine files")
    pack.add_argument("--angles", type=int, default=8, help="rows per sheet")
    pack.add_argument("--frame", help="frame size WxH (default: square, sheet height / angles)")
    pack.add_argument("--res", default="res://", help="godot: path prefix of the atlas PNG in the project")
    pack.add_argument("--report", help="where to write the full report")
    pack.set_defaults(run=atlas)
    clips = sub.add_parser("animation-check", help="check a rigged model's clips against the animation contract")
    clips.add_argument("model")
    clips.add_argument("--type", required=True, help="character type: humanoid or quadruped")
    clips.add_argument("--out", default=str(OUT / "animation-check"), help="folder for the preview PNGs")
    clips.add_argument("--report", help="where to write the full report")
    clips.set_defaults(run=animation_check)
    return top


def main(argv):
    # Under scripts/blender.sh the arguments follow "--"; Blender keeps its own flags before it.
    argv = argv[argv.index("--") + 1:] if "--" in argv else argv
    args = parser().parse_args(argv)  # an unknown flag exits 2 with argparse's error
    return args.run(args)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
