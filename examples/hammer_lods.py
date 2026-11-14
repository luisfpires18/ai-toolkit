"""Proof asset for v0.5: the v0.1 hammer with two LODs, checked, budgeted, exported in one FBX and rendered.

hammer.py and its fingerprint stay as they are: this script builds the same hammer, makes LOD1 and LOD2 at half
and a quarter of its triangles, checks them with validate.lod_issues, states the cost with validate.budget_report,
exports all three to one FBX with Unity's _LOD<n> names, records them in a manifest and renders each LOD from one
camera, so a person can see what each level gives up.

  bash scripts/blender.sh toolkit/blender/examples/hammer_lods.py [--out DIR] [--size PX] [--samples N]

Writes test_hammer_lods.fbx, test_hammer_lods.json, manifest.json and one PNG per LOD to
toolkit/blender/out/hammer_lods/ (gitignored) unless --out is given. Exits 1 when a technical check fails.
"""
import argparse
import importlib.util
import sys
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from toolkit.blender import export, geometry as geo, lod, manifest, render, validate  # noqa: E402

_spec = importlib.util.spec_from_file_location("hammer", Path(__file__).with_name("hammer.py"))
hammer = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(hammer)

NAME = "test_hammer_lods"
RATIOS = (0.5, 0.25)
MAX_DEVIATION = 0.002  # metres from LOD0; measured 0.36 and 0.69 mm (PLAN-v0.5.md, section 1)
BUDGET = {"max_triangles": hammer.SPEC["max_triangles"], "max_draw_calls": 3}  # per LOD, LOD0 being the hammer


def build():
    """Empty the scene, build the hammer and its LODs: [LOD0, LOD1, LOD2]."""
    return lod.lod_chain(hammer.build(), RATIOS)


def main(argv):
    parser = argparse.ArgumentParser(prog="hammer_lods.py")
    parser.add_argument("--out", type=Path, default=ROOT / "toolkit" / "blender" / "out" / "hammer_lods")
    parser.add_argument("--size", type=int, default=768, help="render size in pixels")
    parser.add_argument("--samples", type=int, default=32)
    args = parser.parse_args(argv)
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)

    lods = build()
    info = export.provenance(Path(__file__).resolve().relative_to(ROOT).as_posix(), asset_id=f"toolkit_{NAME}",
                             source_type="project-authored", direct_ai="assisted",
                             note="procedural; script written with Claude Code; no generative model data")
    export.stamp(lods, info)

    report = {"lods": validate.lod_issues(lods, MAX_DEVIATION)}
    for obj in lods:
        report[f"{obj.name}: materials"] = validate.material_issues(obj, hammer.SPEC["materials"])
        report[f"{obj.name}: triangles"] = validate.triangle_quality_issues(obj)
        for check, issues in validate.budget_report([obj], **BUDGET).items():
            report[f"{obj.name}: {check}"] = issues
    fbx = export.fbx(out / f"{NAME}.fbx", lods)
    for obj in lods:
        report[f"{obj.name}: fbx"] = validate.fbx_issues(fbx, obj)

    bpy.data.collections["Source"].hide_render = True
    render.studio(samples=args.samples, resolution=(args.size, args.size))
    lo, hi = geo.bounds([lods[0]])
    renders = {}
    for obj in lods:
        for other in lods:
            other.hide_render = other is not obj
        render.frame(bpy.context.scene.camera, lo, hi, "three_quarter")
        renders[obj.name] = render.render(out / f"{obj.name}.png").name

    facts = validate.stats(lods[0])
    record = manifest.build(
        asset_id=f"toolkit_{NAME}",
        mesh={"file": fbx.name, "triangles": facts["triangles"], "vertices": facts["vertices"],
              "dimensions": facts["dimensions"], "fingerprint": facts["fingerprint"], "kind": "prop"},
        materials=[{"name": name, "slots": [i], "maps": {}} for i, name in enumerate(facts["materials"])],
        renders=renders, provenance=info, checks=report, lods=manifest.lod_entry(lods),
        budget=validate.budget([lods[0]]))
    record_path = manifest.write(out / f"{NAME}.json", record)
    manifest.index(out, manifest.index_entry(record))
    report["manifest"] = validate.manifest_issues(record_path)
    record["checks"], record["passed"] = report, validate.passed(report)
    manifest.write(record_path, record)

    print(f"HAMMER_LODS passed={record['passed']} "
          + " ".join(f"{e['name']}={e['triangles']}tri/{e['deviation'] * 1000:.2f}mm" for e in record["lods"]))
    for check, issues in report.items():
        if issues:
            print(f"  {check}: {issues}")
    return 0 if record["passed"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []))
