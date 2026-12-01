"""Provider correction recipes: asset/recipes/<provider>.json lists the shared repairs (asset/repair.py) to run, in
order, and the reject rules that stop an output early. Recipes are data: a provider's quirks are parameters, `only`
lists and reject rules, never code. A game overrides keys (`steps`, `reject`) with its own JSON file, never edits these.

  {"provider", "why", "steps": [{"run": repair name, "params": {...}, "only": [classes]}],
   "reject": [{"rule": name, "check": "fused_surface_issues"|"mesh_issues", "max": n,
               "when": {"class": [..]} and/or {"class_rig_required": bool}}]}

Needs bpy for run(); load() and the CLI parser import it lazily.
"""
import importlib.util
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
KEYS = {"steps", "reject", "why"}
CHECKS = ("fused_surface_issues", "mesh_issues")
_spec = importlib.util.spec_from_file_location("asset_contracts", HERE / "validate" / "contracts.py")
contracts = importlib.util.module_from_spec(_spec)  # stdlib only; the validate package imports bpy
_spec.loader.exec_module(contracts)


def load(provider, override=None):
    """The recipe of provider, with the keys of the game's override file replacing its own. ValueError."""
    file = HERE / "recipes" / f"{provider}.json"
    if not file.is_file():
        raise ValueError(f"no recipe for {provider!r}; known: {sorted(p.stem for p in file.parent.glob('*.json'))}")
    recipe = json.loads(file.read_text(encoding="utf-8"))
    if override:
        try:
            extra = json.loads(Path(override).read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            raise ValueError(f"cannot read override {override}: {error}")
        if not isinstance(extra, dict) or set(extra) - KEYS:
            raise ValueError(f"override {override} must be an object using only {sorted(KEYS)}")
        recipe.update(extra)
    return recipe


def _applies(when, klass, contract):
    facts = {"class": klass, "class_rig_required": bool(contract.get("rig_required"))}
    return all(facts.get(k) in v if isinstance(v, list) else facts.get(k) == v for k, v in (when or {}).items())


def run(obj, provider, klass, override=None):
    """Run the provider's recipe on obj for the asset class (edits obj.data in place). Returns {provider, class,
    steps: [step reports from asset.repair], rejected, reasons}. A repair that refuses (status FAIL, nothing changed)
    or a reject rule that fires rejects the output; the later steps are skipped. ValueError for an unknown
    provider, class, step or check."""
    from asset import repair, validate
    recipe = load(provider, override)
    contract = contracts.load_contract(klass)
    report = {"provider": provider, "class": klass, "steps": [], "rejected": False, "reasons": []}
    for step in recipe["steps"]:
        if "only" in step and klass not in step["only"]:
            continue
        if step["run"] not in ("split_overshared_edges", "fill_open_edges", "fix_shell_winding",
                               "remove_ground_plate", "flatten_depth"):
            raise ValueError(f"unknown step {step['run']!r} in the {provider} recipe")
        done = getattr(repair, step["run"])(obj, **step.get("params", {}))
        report["steps"].append(done)
        if done["status"] != "PASS":
            report["reasons"].append(f"step {step['run']} refused: {done.get('reason')}")
            break
    if not report["reasons"]:
        for rule in recipe["reject"]:
            if rule["check"] not in CHECKS:
                raise ValueError(f"unknown check {rule['check']!r} in rule {rule['rule']!r}")
            if not _applies(rule.get("when"), klass, contract):
                continue
            issues = getattr(validate, rule["check"])(obj, *([contract] if rule["check"] == "fused_surface_issues" else []))
            if len(issues) > rule.get("max", 0):
                report["reasons"] += [f"rule {rule['rule']}: {issue}" for issue in issues]
    report["rejected"] = bool(report["reasons"])
    return report


def command(args, finish):
    """cli.py `correct`: run the recipe on every mesh of the model, write the corrected .glb to --out, FAIL on reject."""
    import bmesh
    from asset import export, sprite
    try:
        meshes = sprite.load(args.model)
        for mesh in meshes:  # importers split vertices at UV seams and hard edges; the checks need them welded
            bm = bmesh.new()
            bm.from_mesh(mesh.data)
            bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)
            bm.to_mesh(mesh.data)
            bm.free()
        reports = [run(m, args.provider, args.klass, args.override) for m in meshes]
        if args.out and not any(r["rejected"] for r in reports):
            export.gltf(Path(args.out) / f"{Path(args.model).stem}.glb", meshes)
    except (OSError, ValueError, RuntimeError) as error:
        return finish("correct", [f"{type(error).__name__}: {error}"], {"model": str(args.model)}, args.report)
    return finish("correct", [r for rep in reports for r in rep["reasons"]],
                  {"model": str(args.model), "provider": args.provider, "class": args.klass, "meshes": reports},
                  args.report)


def add_parser(sub, finish):
    """The `correct` argparse command for cli.py."""
    fix = sub.add_parser("correct", help="run a provider's correction recipe on a model; FAIL when it rejects it")
    fix.add_argument("model", help=".glb, .gltf, .fbx or .blend")
    fix.add_argument("--provider", required=True, help="meshy or tripo")
    fix.add_argument("--class", dest="klass", required=True, help="prop, weapon, character, building or environment")
    fix.add_argument("--override", help="a game's JSON file replacing recipe keys (steps, reject)")
    fix.add_argument("--out", help="folder for the corrected .glb (not written when rejected)")
    fix.add_argument("--report", help="where to write the full report")
    fix.set_defaults(run=lambda args: command(args, finish))
