"""Proof asset for Phase 3: a carved bracket, original and procedural.

A mounting plate with bored holes, a slot, a recessed border groove and a repeating rib. It is an infrastructure
test for carving, engraving, modular geometry and the geometry checks, not game art: nothing here is a faction
design, a weapon or a piece of lore.

  bash scripts/blender.sh toolkit/blender/examples/bracket.py [--out DIR] [--size PX] [--samples N]

Writes test_bracket.blend, .fbx, the baked maps, test_bracket.json, manifest.json and PNG views to
toolkit/blender/out/bracket/ (gitignored) unless --out is given. Exits 1 when a technical check fails.
"""
import argparse
import sys
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from toolkit.blender import (bake, carve, export, geometry as geo, manifest,  # noqa: E402
                             materials as mat, render, reset_scene, uv, validate)

NAME = "test_bracket"
DENSITY = 1024.0
PADDING = 8

PLATE = (0.24, 0.16, 0.014)
BORE = 0.011
BORE_AT = (-0.085, 0.085)
SLOT = (0.09, 0.022, 0.05)
RIB = (0.012, 0.10, 0.006)
RIBS, RIB_STEP = 4, 0.028
GROOVE_INSET, GROOVE_WIDTH, GROOVE_DEPTH = 0.016, 0.005, 0.0012
# Sloped walls, 2 mm each at 31 degrees: two texels a side at 1024 per metre. A square groove bakes to nothing.
GROOVE_FLOOR = 0.001
# 0.8 mm and wider self-intersects where the bores' rims meet their walls, and finish_edges refuses it.
BEVEL = 0.0006

# How the bake casts its rays: straight in along each face's normal, from just off the surface. The high poly is
# this mesh with a groove cut in, so it never stands outside it: a ray needs no room outside the surface, only the
# reach to the groove's floor. Measured against a copy with no groove, which must bake flat: a 3 mm start put ray
# origins inside the ribs where they bridge the slot's bevel, and Blender's automatic cage tilted rays a median
# 17 degrees across the plate's long triangles. Both baked as speckle.
RAYS = {"cage": False, "cage_extrusion": 0.00001, "max_ray_distance": 2 * GROOVE_DEPTH}

SPEC = {
    "bounds": ((-0.12, -0.08, 0.0), (0.12, 0.08, 0.02)),
    "materials": ("Steel",),
    "max_triangles": 2000,
}


def collection(name):
    col = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(col)
    return col


def plate(name, where):
    part = geo.box(name, PLATE, location=(0, 0, PLATE[2] / 2), collection=where)
    part.data.materials.append(bpy.data.materials["Steel"])
    return part


def cutters(where):
    """The bores and the slot, as solids to take away."""
    out = []
    for index, x in enumerate(BORE_AT):
        bore = geo.lathe(f"bore{index}", [(0.0, -0.01), (BORE, -0.01), (BORE, 0.03), (0.0, 0.03)], 24, where)
        bore.location = (x, 0.0, 0.0)
        out.append(bore)
    out.append(geo.box("slot", SLOT, location=(0, 0, PLATE[2] / 2), collection=where))
    return out


def build():
    """Return (low, high): the shipped mesh, and a copy of it with the groove engraved.

    The high poly is built *from* the low poly rather than alongside it. Two meshes carved by the same steps are
    not the same mesh: the boolean and the bevel need not produce identical surfaces, and a bake then records
    every one of those differences as detail, which is how an earlier version of this script produced a normal
    map of coloured noise. Copying guarantees the two differ only by the engraving, which is the point.
    """
    reset_scene()
    mat.metal("Steel", mat.METALS["iron"], roughness=0.38)
    # Each collection is made once: calling collection() again with the same name makes a second one called
    # High.001, which then escapes being hidden and renders on top of the asset.
    source, high_parts, exported = collection("Source"), collection("High"), collection("Export")

    low_plate = carve.difference(plate("low_plate", source), cutters(source), expect_shells=1)
    carve.finish_edges(low_plate, BEVEL, segments=2)
    ribs = geo.box("rib", RIB, location=(-(RIBS - 1) * RIB_STEP / 2, 0, PLATE[2] + RIB[2] / 2), collection=source)
    ribs.data.materials.append(bpy.data.materials["Steel"])
    geo.repeat(ribs, RIBS, (RIB_STEP, 0, 0))
    low = carve.union(geo.export_copy([low_plate], NAME, exported),
                      [geo.export_copy([ribs], f"{NAME}_ribs", exported)], expect_shells=1)
    geo.pivot_to_origin(low, (0.0, 0.0, 0.0))

    high = low.copy()
    high.data = low.data.copy()
    high.name = high.data.name = f"{NAME}_high"
    high_parts.objects.link(high)
    # On the plate's own top face, not the highest face in the mesh: that is a rib, and a 16 mm border does not
    # fit a 12 mm rib. Nor can carve.engrave do it on the plate: it insets from every edge of the faces it is
    # given, and the plate's face has the bores, the slot and the ribs' feet in it. A 16 mm border from each of
    # those folded the face over itself, and the bake recorded the folds as noise. A groove along a rectangle of
    # its own clears all of them by 2.4 mm or more.
    x, y = (half - GROOVE_INSET - GROOVE_WIDTH / 2 for half in (PLATE[0] / 2, PLATE[1] / 2))
    carve.engrave_profile(high, [(-x, -y), (x, -y), (x, y), (-x, y), (-x, -y)], GROOVE_WIDTH, GROOVE_DEPTH,
                          surface=PLATE[2], floor=GROOVE_FLOOR)
    return low, high


def main(argv):
    parser = argparse.ArgumentParser(prog="bracket.py")
    parser.add_argument("--out", type=Path, default=ROOT / "toolkit" / "blender" / "out" / "bracket")
    parser.add_argument("--size", type=int, default=1024)
    parser.add_argument("--samples", type=int, default=16)
    parser.add_argument("--density", type=float, default=DENSITY)
    parser.add_argument("--views", nargs="*", default=["front", "three_quarter"])
    parser.add_argument("--min-texels", type=float, default=4, help="advisory width of the groove in texels")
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
                          name=NAME, size=args.size, samples=args.samples, **RAYS)
    maps["metallic_smoothness"] = bake.pack_metallic_smoothness(maps["metallic"], maps["roughness"],
                                                                out / f"{NAME}_metallic_smoothness.png")

    # The bracket is one carved solid, so self-intersection applies to it; an asset of overlapping parts would
    # leave it off, as the hammer does.
    report = validate.asset_report(low, SPEC["bounds"], 0.0005, SPEC["materials"], SPEC["max_triangles"],
                                   shells=1, self_intersection=True)
    report["uv_layout"] = validate.uv_island_issues(low, args.size, PADDING)
    report["density"] = validate.density_issues(low, args.density, args.size, result=density)
    # 5 mm is 5.1 texels at the default 1024 per metre; a smaller run states a lower minimum or reports the texture
    # that would carry it.
    report["feature_size"] = validate.feature_size_issues(low, args.size, density["achieved"], args.min_texels,
                                                          features={"groove": GROOVE_WIDTH})
    report["textures"] = [issue for kind, path in maps.items()
                          for issue in validate.texture_issues(path, size=args.size,
                                                               color_space="sRGB" if kind == "base_color"
                                                               else "Non-Color")]
    report["normals"] = validate.normal_map_issues(maps["normal"], size=args.size, obj=low)
    # The bake reads the high poly, so it is checked as well: a folded high once passed every check on the low.
    report["high"] = (validate.mesh_issues(high) + validate.interior_face_issues(high)
                      + validate.self_intersection_issues(high))
    fbx = export.fbx(out / f"{NAME}.fbx", [low])
    report["fbx"] = validate.fbx_issues(fbx, low)

    for hidden in ("Source", "High"):
        bpy.data.collections[hidden].hide_render = True
    render.studio(samples=args.samples, resolution=(args.size, args.size))
    baked = bake.baked_material("Baked", maps)
    comparison = render.comparison_views(low, out, NAME, baked, args.views)
    # The groove's front left corner and the plate edge beside it, at about the size it is seen at, rendered from
    # one camera with the low poly's own material and with the baked one. The groove is only in the second: it
    # was cut into the high poly alone, so the low poly's own material has nothing there to show.
    lo = geo.bounds([low])[0]
    groove = {"groove": ((lo.x, lo.y, lo.z), (lo.x + 0.05, lo.y + 0.035, PLATE[2]))}
    details = {"procedural": render.detail_views([low], out, NAME, groove),
               "baked": render.detail_views([low], out, f"{NAME}_baked", groove, material=baked)}

    facts = validate.stats(low)
    record = manifest.build(
        asset_id=f"toolkit_{NAME}",
        mesh={"file": fbx.name, "triangles": facts["triangles"], "vertices": facts["vertices"],
              "dimensions": facts["dimensions"], "fingerprint": facts["fingerprint"], "kind": "prop",
              "shells": validate.shell_count(low), "solver": low.get("woo_solver")},
        materials=[{"name": name, "slots": [i], "maps": {kind: path.name for kind, path in maps.items()}}
                   for i, name in enumerate(facts["materials"])],
        textures=[manifest.texture_entry(path, kind) for kind, path in sorted(maps.items())],
        renders={"procedural": [p.name for p in comparison["procedural"]],
                 "baked": [p.name for p in comparison["baked"]],
                 "detail": {kind: {region: [p.name for p in paths] for region, paths in views.items()}
                            for kind, views in details.items()},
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

    for hidden in ("Export", "High"):
        bpy.context.view_layer.layer_collection.children[hidden].hide_viewport = True
    bpy.ops.wm.save_as_mainfile(filepath=str(out / f"{NAME}.blend"), check_existing=False)

    print(f"BRACKET passed={record['passed']} triangles={facts['triangles']} shells={record['mesh']['shells']} "
          f"solver={record['mesh']['solver']} density={density['achieved']:.0f}/{args.density:.0f} "
          f"render_difference={comparison['difference']}")
    for check, issues in report.items():
        if issues:
            print(f"  {check}: {issues}")
    return 0 if record["passed"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []))
