"""Proof asset for v0.2: a riveted panel whose high-poly detail and procedural materials are baked to textures.

Original and procedural, and an infrastructure test rather than game art: it exercises UVs with a stated texel
density, baking from a high poly through a cage, channel packing, the manifest, comparison renders and the whole
validation chain. The v0.1.0 hammer stays as it is and proves nothing here regressed.

  bash scripts/blender.sh toolkit/blender/examples/panel.py [--out DIR] [--size PX] [--samples N]

Writes test_panel.blend, .fbx, the maps, test_panel.json, manifest.json and PNG views to
toolkit/blender/out/panel/ (gitignored) unless --out is given. Exits 1 when a technical check fails.
"""
import argparse
import sys
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from toolkit.blender import (bake, export, geometry as geo, manifest, materials as mat,  # noqa: E402
                             render, reset_scene, uv, validate)

NAME = "test_panel"
DENSITY = 1024.0  # texels per metre, this asset's own advisory target; --density states another
PADDING = 8

PLATE = (0.30, 0.20, 0.012)
STRAP = (0.30, 0.045, 0.004)
RIVETS = 6
RIVET = [(0.0, 0.0), (0.009, 0.0), (0.0085, 0.0025), (0.006, 0.0042), (0.0, 0.005)]

SPEC = {
    "bounds": ((-0.15, -0.10, 0.0), (0.15, 0.10, 0.016)),
    "materials": ("Steel", "Leather"),
    "max_triangles": 600,
}


def collection(name):
    col = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(col)
    return col


def build():
    """Empty the scene and build the editable parts, the export mesh and the high poly; return (low, high)."""
    reset_scene()
    source, high_parts = collection("Source"), collection("High")
    steel = mat.metal("Steel", mat.METALS["iron"], roughness=0.35)
    leather = mat.leather("Leather", mat.hex_color("#4a2f1d"))

    def plate(name, where):
        part = geo.box(name, PLATE, location=(0, 0, PLATE[2] / 2), collection=where)
        geo.bevel(part, 0.0015, 2)
        part.data.materials.append(steel)
        return part

    def strap(name, where, bevel):
        part = geo.box(name, STRAP, location=(0, 0, PLATE[2] + STRAP[2] / 2), collection=where)
        geo.bevel(part, bevel, 2)
        part.data.materials.append(leather)
        return part

    # The low poly is a plain plate and strap. The rivets exist only on the high poly, which is the point: they
    # reach the low poly as a normal map, not as triangles.
    low = geo.export_copy([plate("low_plate", source), strap("low_strap", source, 0.001)], NAME, collection("Export"))
    geo.pivot_to_origin(low, (0.0, 0.0, 0.0))

    parts = [plate("high_plate", high_parts), strap("high_strap", high_parts, 0.0018)]
    for i in range(RIVETS):
        dome = geo.lathe(f"rivet{i}", RIVET, 20, high_parts)
        dome.location = (-0.12 + 0.048 * i, 0.072 if i % 2 == 0 else -0.072, PLATE[2])
        geo.smooth_by_angle(dome, 40)
        dome.data.materials.append(steel)
        parts.append(dome)
    high = geo.export_copy(parts, f"{NAME}_high", high_parts)
    geo.pivot_to_origin(high, (0.0, 0.0, 0.0))
    return low, high


def main(argv):
    parser = argparse.ArgumentParser(prog="panel.py")
    parser.add_argument("--out", type=Path, default=ROOT / "toolkit" / "blender" / "out" / "panel")
    parser.add_argument("--size", type=int, default=1024, help="texture and render size in pixels")
    parser.add_argument("--samples", type=int, default=16)
    parser.add_argument("--density", type=float, default=DENSITY,
                        help="texels per metre to aim for; the default needs at least 768 px of texture")
    parser.add_argument("--views", nargs="*", default=["front", "three_quarter"])
    args = parser.parse_args(argv)
    out = args.out.resolve()

    low, high = build()
    uv.unwrap(low, padding=PADDING, size=args.size)
    density = uv.set_texel_density(low, args.density, size=args.size, padding=PADDING)

    info = export.provenance(Path(__file__).resolve().relative_to(ROOT).as_posix(), asset_id=f"toolkit_{NAME}",
                             source_type="project-authored", direct_ai="assisted",
                             note="procedural; script written with Claude Code; no generative model data")
    export.stamp([low], info)

    maps = bake.bake_maps(low, ("base_color", "normal", "roughness", "metallic"), high=high, out_dir=out,
                          name=NAME, size=args.size, samples=args.samples,
                          cage_extrusion=0.012, max_ray_distance=0.05)
    maps["metallic_smoothness"] = bake.pack_metallic_smoothness(maps["metallic"], maps["roughness"],
                                                                out / f"{NAME}_metallic_smoothness.png")

    report = validate.asset_report(low, SPEC["bounds"], 0.0005, SPEC["materials"], SPEC["max_triangles"])
    report["uv_layout"] = validate.uv_island_issues(low, args.size, PADDING)
    report["density"] = validate.density_issues(low, args.density, args.size, result=density)
    report["textures"] = [issue for kind, path in maps.items()
                          for issue in validate.texture_issues(path, size=args.size,
                                                               color_space="Non-Color" if kind != "base_color"
                                                               else "sRGB")]
    # No reference here: the fixture compares two bakes of one shape, and this asset is a different shape. That
    # the toolkit bakes OpenGL maps is held by the fixture test, not re-derived from every asset.
    report["normals"] = validate.normal_map_issues(maps["normal"], size=args.size)
    fbx = export.fbx(out / f"{NAME}.fbx", [low])
    report["fbx"] = validate.fbx_issues(fbx, low)

    bpy.data.collections["Source"].hide_render = True
    bpy.data.collections["High"].hide_render = True
    render.studio(samples=args.samples, resolution=(args.size, args.size))
    comparison = render.comparison_views(low, out, NAME, bake.baked_material("Baked", maps), args.views)

    facts = validate.stats(low)
    textures = [manifest.texture_entry(path, kind) for kind, path in sorted(maps.items())]
    record = manifest.build(
        asset_id=f"toolkit_{NAME}",
        mesh={"file": fbx.name, "triangles": facts["triangles"], "vertices": facts["vertices"],
              "dimensions": facts["dimensions"], "fingerprint": facts["fingerprint"], "kind": "prop"},
        materials=[{"name": name, "slots": [i], "maps": {kind: path.name for kind, path in maps.items()}}
                   for i, name in enumerate(facts["materials"])],
        textures=textures,
        renders={"procedural": [p.name for p in comparison["procedural"]],
                 "baked": [p.name for p in comparison["baked"]],
                 "difference": comparison["difference"]},
        provenance={**info, "texel_density": density},
        checks=report)
    record["notes"] = {"unconsumed_by_urp": validate.urp_unconsumed(record)}
    record_path = manifest.write(out / f"{NAME}.json", record)
    manifest.index(out, manifest.index_entry(record))
    report["manifest"] = validate.manifest_issues(record_path)
    report["urp"] = validate.urp_issues(record)
    record["checks"], record["passed"] = report, validate.passed(report)
    manifest.write(record_path, record)

    # The .blend opens on the editable parts; the export mesh and high poly stay in the file, hidden.
    for hidden in ("Export", "High"):
        bpy.context.view_layer.layer_collection.children[hidden].hide_viewport = True
    bpy.ops.wm.save_as_mainfile(filepath=str(out / f"{NAME}.blend"), check_existing=False)

    print(f"PANEL passed={record['passed']} triangles={facts['triangles']} "
          f"density={density['achieved']:.0f}/{args.density:.0f} fits={density['fits']} "
          f"render_difference={comparison['difference']}")
    for check, issues in report.items():
        if issues:
            print(f"  {check}: {issues}")
    return 0 if record["passed"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []))
