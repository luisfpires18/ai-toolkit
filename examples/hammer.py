"""Proof asset for toolkit/blender: a small smithing hammer built only from toolkit calls.

An infrastructure test (mesh construction, bevels, three materials, .blend, FBX, renders, validation), not a game
asset. Axes and pivot follow woo-runeforge weapons: grip centre at the origin, length along +Z, head along X.

  bash scripts/blender.sh toolkit/blender/examples/hammer.py [--out DIR] [--size PX] [--samples N]

Writes test_hammer.blend, .fbx, .json (provenance, stats, validation) and PNG views to toolkit/blender/out/hammer/
(gitignored) unless --out is given. Exits 1 when a technical check fails.
"""
import argparse
import json
import math
import sys
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from toolkit.blender import geometry as geo, materials as mat, render, export, validate, reset_scene  # noqa: E402

NAME = "test_hammer"
GRIP_CENTRE = 0.073  # height of the pivot above the handle's butt, before the pivot moves to the origin

# Handle: (radius, z) from the butt up; the top end sits inside the head.
HANDLE = [(0.0148, 0.0), (0.0160, 0.002), (0.0163, 0.010), (0.0150, 0.030), (0.0136, 0.090), (0.0128, 0.170),
          (0.0132, 0.240), (0.0122, 0.285), (0.0118, 0.310), (0.0118, 0.334)]
# Leather wrap: 10 turns of 11 mm, each a raised band, from z 0.017 to 0.129. The end rings sit 1.5 mm from the
# first and last band: closer, and the 0.6 mm bevel collapses faces (validate reports them).
GRIP = ([(0.0164, 0.0170)]
        + [p for i in range(10) for p in ((0.0172, 0.0185 + 0.011 * i), (0.0177, 0.0220 + 0.011 * i),
                                          (0.0177, 0.0275 + 0.011 * i))]
        + [(0.0164, 0.1290)])
# Head cross-sections along its length (world X): (station, half height, half width).
HEAD = [(-0.055, 0.0165, 0.0145), (-0.051, 0.0200, 0.0170), (0.013, 0.0200, 0.0170), (0.030, 0.0170, 0.0150),
        (0.075, 0.0030, 0.0160)]
HEAD_CENTRE_Z = 0.318

SPEC = {
    "bounds": ((-0.055, -0.0177, -GRIP_CENTRE), (0.075, 0.0177, 0.338 - GRIP_CENTRE)),
    "materials": ("Steel", "Hickory", "Leather"),
    "max_triangles": 4000,
}


def collection(name):
    col = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(col)
    return col


def build():
    """Empty the scene, build the editable parts in Source and the joined export mesh in Export; return it."""
    reset_scene()
    source = collection("Source")
    steel = mat.metal("Steel", mat.METALS["iron"], roughness=0.32)
    hickory = mat.wood("Hickory", mat.hex_color("#a8794a"))
    leather = mat.leather("Leather", mat.hex_color("#4a2f1d"))

    handle = geo.lathe("handle", HANDLE, 24, source)
    grip = geo.lathe("grip", GRIP, 24, source)
    # Lofted along +Z, then turned so its length runs along X; export_copy applies the rotation.
    head = geo.loft("head", [(z, geo.rect(hz, hy)) for z, hz, hy in HEAD], collection=source)
    head.rotation_euler.y = math.radians(90)
    head.location.z = HEAD_CENTRE_Z

    for part, material, angle, width, segments in ((handle, hickory, 40, 0.0010, 2), (grip, leather, 40, 0.0006, 2),
                                                   (head, steel, 30, 0.0015, 3)):
        part.data.materials.append(material)
        geo.smooth_by_angle(part, angle)
        geo.bevel(part, width, segments, angle)
    geo.weighted_normals(head)

    asset = geo.export_copy([handle, grip, head], NAME, collection("Export"))
    geo.pivot_to_origin(asset, (0.0, 0.0, GRIP_CENTRE))
    geo.uv_unwrap(asset)
    return asset


def main(argv):
    parser = argparse.ArgumentParser(prog="hammer.py")
    parser.add_argument("--out", type=Path, default=ROOT / "toolkit" / "blender" / "out" / "hammer")
    parser.add_argument("--size", type=int, default=1024, help="render width and height in pixels")
    parser.add_argument("--samples", type=int, default=64)
    parser.add_argument("--views", nargs="*", default=["front", "three_quarter", "isometric"])
    args = parser.parse_args(argv)
    out = args.out.resolve()

    asset = build()
    info = export.provenance(Path(__file__).resolve().relative_to(ROOT).as_posix(), asset_id=f"toolkit_{NAME}",
                             source_type="project-authored", direct_ai="assisted",
                             note="procedural; script written with Claude Code; no generative model data")
    export.stamp([asset], info)

    report = validate.asset_report(asset, SPEC["bounds"], 0.0005, SPEC["materials"], SPEC["max_triangles"])
    fbx_path = export.fbx(out / f"{NAME}.fbx", [asset])
    report["fbx"] = validate.fbx_issues(fbx_path, asset)
    facts = validate.stats(asset)

    bpy.data.collections["Source"].hide_render = True
    render.studio(samples=args.samples, resolution=(args.size, args.size))
    head_lo, head_hi = (-0.058, -0.02, 0.222), (0.078, 0.02, 0.268)  # the head, for the detail view
    renders = render.reference_views([asset], out, NAME, args.views, detail=(head_lo, head_hi))

    # The .blend opens on the editable parts: the export copy stays in the file, hidden in the viewport.
    bpy.context.view_layer.layer_collection.children["Export"].hide_viewport = True
    blend = out / f"{NAME}.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(blend), check_existing=False)

    result = {"provenance": info, "stats": facts, "checks": report,
              "passed": validate.passed(report),
              "files": [p.name for p in (blend, fbx_path, *renders)]}
    (out / f"{NAME}.json").write_text(json.dumps(result, indent=2))
    print(json.dumps({"passed": result["passed"], "checks": report, "stats": result["stats"]}, indent=2))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []))
