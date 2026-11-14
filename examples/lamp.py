"""Proof asset for v0.4: an articulated desk lamp, rigged, weighted, animated, exported and checked after import.

Original and procedural, and an infrastructure test rather than game art: a round base, two arm segments and a
conical shade joined into one mesh, four bones in one chain, scripted rigid weights with a short blend at each
hinge, and two clips (`idle`, a loop, and `reach`). Its joints are plain hinges, so every pose can be judged by eye
against what the clip is meant to do. The hammer, panel and bracket stay as they are.

  bash scripts/blender.sh toolkit/blender/examples/lamp.py [--out DIR] [--size PX] [--samples N]

Writes test_lamp.blend, .fbx, test_lamp.json, manifest.json and three PNG poses to toolkit/blender/out/lamp/
(gitignored) unless --out is given. Exits 1 when a technical check fails.
"""
import argparse
import sys
from pathlib import Path

import bpy
from mathutils import Matrix, Vector

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from toolkit.blender import (anim, export, geometry as geo, manifest, materials as mat,  # noqa: E402
                             render, reset_scene, rig, validate)

NAME = "test_lamp"
# The hinges, from the floor up; the lamp faces -Y. The shade bone runs down the shade's axis to its mouth.
JOINTS = [(0.0, 0.0, 0.0), (0.0, 0.0, 0.06), (0.0, -0.10, 0.30), (0.0, -0.27, 0.38), (0.0, -0.31, 0.29)]
BONES = ["base", "arm_lower", "arm_upper", "shade"]
BLEND = 0.012  # metres either side of a hinge where two bones share a vertex
MAX_BONES = 4

BASE = [(0.0, 0.0), (0.09, 0.0), (0.09, 0.016), (0.075, 0.024), (0.02, 0.028), (0.016, 0.06), (0.0, 0.06)]
ARM = (0.012, 0.008)  # half width (X) and half depth of an arm's section
SHADE = [(0.0, 0.0), (0.022, 0.0), (0.026, 0.03), (0.07, 0.10), (0.0, 0.10)]

# Rotations in radians about each bone's own X axis, which here is world X: positive tips a bone forward (-Y).
CLIPS = {
    "idle": dict(loop=True, keys={
        "shade": [(1, {"rotation": (0.0, 0, 0)}), (24, {"rotation": (0.18, 0, 0)}), (48, {"rotation": (0.0, 0, 0)})],
        "arm_upper": [(1, {"rotation": (0.0, 0, 0)}), (24, {"rotation": (-0.06, 0, 0)}),
                      (48, {"rotation": (0.0, 0, 0)})]}),
    "reach": dict(loop=False, keys={
        "arm_lower": [(1, {"rotation": (0.0, 0, 0)}), (36, {"rotation": (0.30, 0, 0)})],
        "arm_upper": [(1, {"rotation": (0.0, 0, 0)}), (36, {"rotation": (0.15, 0, 0)})],
        "shade": [(1, {"rotation": (0.0, 0, 0)}), (36, {"rotation": (-0.25, 0, 0)})]}),
}
POSES = {"rest": (None, 1), "idle": ("idle", 24), "reach": ("reach", 36)}


def collection(name):
    col = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(col)
    return col


def place(obj, start, end):
    """Turn a part built along +Z from the origin so it runs from start towards end, and apply the transform."""
    direction = Vector(end) - Vector(start)
    obj.matrix_world = Matrix.Translation(start) @ Vector((0, 0, 1)).rotation_difference(direction).to_matrix().to_4x4()
    geo.apply_transforms(obj)
    return obj


def _segment_distance(point, a, b):
    ab = b - a
    t = max(0.0, min(1.0, (point - a).dot(ab) / ab.length_squared))
    return (point - (a + ab * t)).length


def weights(co):
    """Each vertex follows the nearest bone; within BLEND of a hinge it is shared with the bone across it."""
    joints = [Vector(j) for j in JOINTS]
    nearest = min(range(len(BONES)), key=lambda i: _segment_distance(co, joints[i], joints[i + 1]))
    for i in range(1, len(BONES)):
        if (co - joints[i]).length < BLEND and nearest in (i - 1, i):
            return {BONES[i - 1]: 0.5, BONES[i]: 0.5}
    return {BONES[nearest]: 1.0}


def build():
    """Empty the scene and build the lamp: (mesh, armature), bound and animated."""
    reset_scene()
    source = collection("Source")
    enamel = mat.pbr("Enamel", mat.hex_color("#2f5d50"), roughness=0.4)
    steel = mat.metal("Steel", mat.METALS["iron"], roughness=0.3)
    parts = [geo.lathe("base", BASE, 32, source)]
    length = lambda a, b: (Vector(JOINTS[b]) - Vector(JOINTS[a])).length  # noqa: E731
    for name, a, b in (("arm_lower", 1, 2), ("arm_upper", 2, 3)):
        arm_part = geo.loft(name, [(0.0, geo.rect(*ARM)), (length(a, b), geo.rect(*ARM))], collection=source)
        parts.append(place(arm_part, JOINTS[a], JOINTS[b]))
    parts.append(place(geo.lathe("shade", SHADE, 32, source), JOINTS[3], JOINTS[4]))
    for part in parts:
        part.data.materials.append(steel if part.name.startswith("arm") else enamel)
    mesh = geo.export_copy(parts, NAME, collection("Export"))
    geo.pivot_to_origin(mesh, (0.0, 0.0, 0.0))

    arm = rig.armature(f"{NAME}_rig", rig.chain(BONES, JOINTS), collection=bpy.data.collections["Export"])
    rig.organize(arm, {"Deform": BONES})
    rig.bind(mesh, arm, weights=weights, max_influences=2)
    for clip_name, clip in CLIPS.items():
        anim.clip(arm, clip_name, clip["keys"], loop=clip["loop"])
    return mesh, arm


def pose_bounds(mesh, arm):
    """The world box that holds the mesh in every sampled pose, so every render shares one framing."""
    points = [p for c in anim.clips(arm) for frame in anim.deformed(mesh, arm, c, anim.frames(c, 4)) for p in frame]
    return (Vector([min(p[i] for p in points) for i in range(3)]), Vector([max(p[i] for p in points) for i in range(3)]))


def main(argv):
    parser = argparse.ArgumentParser(prog="lamp.py")
    parser.add_argument("--out", type=Path, default=ROOT / "toolkit" / "blender" / "out" / "lamp")
    parser.add_argument("--size", type=int, default=768, help="render size in pixels")
    parser.add_argument("--samples", type=int, default=16)
    args = parser.parse_args(argv)
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)

    mesh, arm = build()
    info = export.provenance(Path(__file__).resolve().relative_to(ROOT).as_posix(), asset_id=f"toolkit_{NAME}",
                             source_type="project-authored", direct_ai="assisted",
                             note="procedural; script written with Claude Code; no generative model data")
    export.stamp([mesh, arm], info)

    report = validate.rig_report(arm, [mesh], max_bones=MAX_BONES, max_influences=2)
    report[f"{mesh.name}: materials"] = validate.material_issues(mesh, ("Enamel", "Steel"))
    fbx = export.fbx_rig(out / f"{NAME}.fbx", arm, [mesh])
    report["fbx_rig"] = validate.fbx_rig_issues(fbx, arm, [mesh])

    render.studio(samples=args.samples, resolution=(args.size, args.size))
    bpy.data.collections["Source"].hide_render = True
    lo, hi = pose_bounds(mesh, arm)
    renders = {}
    for pose, (clip_name, frame) in POSES.items():
        with anim.solo(arm, bpy.data.actions[clip_name] if clip_name else None) as scene:
            scene.frame_set(frame)
            render.frame(scene.camera, lo, hi, "side")
            renders[pose] = render.render(out / f"{NAME}_{pose}.png").name

    facts = validate.stats(mesh)
    record = manifest.build(
        asset_id=f"toolkit_{NAME}",
        mesh={"file": fbx.name, "triangles": facts["triangles"], "vertices": facts["vertices"],
              "dimensions": facts["dimensions"], "fingerprint": facts["fingerprint"], "kind": "rigged prop"},
        materials=[{"name": name, "slots": [i], "maps": {}} for i, name in enumerate(facts["materials"])],
        renders=renders, provenance=info, checks=report, rig=manifest.rig_entry(arm))
    record_path = manifest.write(out / f"{NAME}.json", record)
    manifest.index(out, manifest.index_entry(record))
    report["manifest"] = validate.manifest_issues(record_path)
    record["checks"], record["passed"] = report, validate.passed(report)
    manifest.write(record_path, record)

    bpy.context.view_layer.layer_collection.children["Source"].hide_viewport = True
    bpy.ops.wm.save_as_mainfile(filepath=str(out / f"{NAME}.blend"), check_existing=False)

    print(f"LAMP passed={record['passed']} triangles={facts['triangles']} bones={len(arm.data.bones)} "
          f"clips={[c['name'] for c in record['rig']['clips']]}")
    for check, issues in report.items():
        if issues:
            print(f"  {check}: {issues}")
    return 0 if record["passed"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []))
