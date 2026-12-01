"""The stages of produce.py, one function per stage name: each takes the Run and returns its stage row (run.stage or
run.skip). Needs Blender (bpy). Only plan, record and correct read the provider; the rest see one mesh object.
"""
import hashlib
import json
import shutil
from pathlib import Path

import bmesh
import bpy

from . import (anim, autorig, bake, export as exporter, generation, geometry, lod as lods_, manifest, palette as tone,
               recipe, reference as refs, render, sprite, uv, validate)

RIG = "humanoid"  # shortcut: autorig and every rig_required class are humanoid today; add a class key for quadrupeds
VIEWS = ("front", "side", "back", "three_quarter")  # the turntable: four quarter turns of the same studio camera
IMAGES = (".png", ".jpg", ".jpeg")


def _profile(run):
    if not run.adapter.profiles:  # a library (Poly Haven) generates nothing, so it has no generation profile
        return {"operation": None, "model": None}
    return generation.load(run.provider, run.job["class"], run.job["overrides"].get("profile"))


def reference(run):
    """reference.json valid, its image on disk with the recorded sha256, the pose gate; loads the class contract."""
    job = run.job
    run.contract = validate.load_contract(job["class"], job["overrides"].get("contract"))
    data = refs.load(job["reference"])
    image = Path(data["path"])
    if not image.is_file():  # reference.json keeps the path it was recorded with; try it beside the json
        image = job["reference"].parent / image
    issues = []
    if not image.is_file():
        issues.append(f"reference image {data['path']} not found")
    elif hashlib.sha256(image.read_bytes()).hexdigest() != data["sha256"]:
        issues.append(f"reference image {image.name} changed since reference.json was written (sha256)")
    run.reference, run.reference_image = {**data, "path": str(image)}, image
    issues += refs.pose_issues(job["class"], run.reference, run.adapter)
    return run.stage("reference", issues, entry=data["entry"], image_id=data["image_id"], pose=data["pose"])


def plan(run):
    """No input yet: the adapter's plan (mcp/rest call, cost) to <out>/plan.json and WAIT for the agent's call."""
    job = run.job
    if job.get("input"):
        return run.skip("plan", "recorded result given: no provider call planned")
    profile = _profile(run)
    planned = run.adapter.plan({"provider": run.provider, "operation": profile["operation"],
                                "model": profile.get("model"), "settings": profile, "class": job["class"],
                                "reference": run.reference, "out": str(job["out"] / "source"),
                                "prompt": job.get("prompt") or job["name"], "name": job["name"],
                                "asset_id": job.get("asset_id")})
    path = job["out"] / "plan.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(planned, indent=2, default=str) + "\n", encoding="utf-8")
    run.evidence["plan"] = path
    tool = (planned.get("mcp") or {}).get("tool")
    return run.stage("plan", status="WAIT", notes=[f"make the {tool or planned['operation']} call, then record it"],
                     provider=run.provider, tool=tool, cost=planned.get("cost"), unit=planned.get("unit"))


def record(run):
    """Provider.record on the input (provenance.json in <out>/source), then load, weld and join its meshes."""
    job, profile = run.job, _profile(run)
    found = run.adapter.record({"operation": profile["operation"], "model": profile.get("model"),
                                "prompt": job.get("prompt") or job["name"], "reference": run.reference,
                                **job["input"], "out": str(job["out"] / "source")})
    if not found["file"]:
        return run.stage("record", ["the recorded result names no model file or URL"], provider=run.provider)
    run.evidence.update(source=found["file"], provenance=found["provenance"])
    meshes = sprite.load(found["file"])
    for mesh in meshes:  # importers split vertices at UV seams and hard edges; the checks need them welded
        bm = bmesh.new()
        bm.from_mesh(mesh.data)
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)
        bm.to_mesh(mesh.data)
        bm.free()
    if len(meshes) > 1:
        with bpy.context.temp_override(active_object=meshes[0], object=meshes[0], selected_objects=meshes,
                                       selected_editable_objects=meshes):
            bpy.ops.object.join()
    run.obj = meshes[0]
    run.obj.name = job["name"]
    run.arm = next((o for o in bpy.context.scene.objects if o.type == "ARMATURE"), None)
    return run.stage("record", provider=run.provider, task_id=found["task_id"], model=found["model"],
                     file=Path(found["file"]).name, native_rig=run.arm is not None)


def correct(run):
    """The provider's correction recipe (recipe.run); a reject fails the run."""
    done = recipe.run(run.obj, run.provider, run.job["class"], run.job["overrides"].get("recipe"))
    return run.stage("correct", done["reasons"], provider=run.provider, steps=[s["repair"] for s in done["steps"]])


def normalize(run):
    """Clean (weld, loose parts, outward normals), transforms applied and the ground centre at the origin."""
    geometry.clean(run.obj)
    if run.arm is not None:
        return run.stage("normalize", notes=["provider rig: transforms kept so the skin stays bound"])
    geometry.pivot_to_origin(run.obj)
    return run.stage("normalize")


def _image(obj):
    """The first image texture of obj's materials, or None."""
    for slot in obj.material_slots:
        tree = slot.material.node_tree if slot.material else None
        for node in tree.nodes if tree else ():
            if node.type == "TEX_IMAGE" and node.image and node.image.size[0]:
                return node.image
    return None


def uv_bake(run):
    """UVs (unwrapped when missing), then the albedo baked at the largest contract size not above the input's."""
    obj, notes = run.obj, []
    if not obj.data.uv_layers:
        uv.unwrap(obj)
        notes.append("no UVs: unwrapped")
    image = _image(obj)
    if image is None:
        return run.stage("uv_bake", notes=notes + ["input has no texture: bake skipped"])
    sizes = sorted(run.contract["texture_sizes"])
    size = max([s for s in sizes if s <= max(image.size)], default=sizes[0])
    run.albedo = bake.bake_maps(obj, ("base_color",), out_dir=run.job["out"] / "textures", name=run.job["name"],
                                size=size, samples=4)["base_color"]
    obj.data.materials.clear()
    obj.data.materials.append(bake.baked_material(f"{run.job['name']}_baked", {"base_color": run.albedo}))
    run.metrics["texture"] = {"map": "base_color", "size": [size, size]}
    return run.stage("uv_bake", notes=notes, size=size)


def palette(run):
    """Gain and hue correction of the baked albedo toward the reference image; FAIL on baked light."""
    if run.albedo is None:
        return run.skip("palette", "no albedo: the input has no texture")
    if run.reference_image.suffix.lower() not in IMAGES:
        return run.skip("palette", f"reference {run.reference_image.name} is not a .png or .jpg image")
    data = tone.correct(run.albedo, run.reference_image, out=run.albedo.with_name(f"{run.job['name']}_albedo.png"))
    run.albedo = Path(data["out"])
    node = next(n for n in run.obj.material_slots[0].material.node_tree.nodes if n.type == "TEX_IMAGE")
    node.image = bpy.data.images.load(str(run.albedo), check_existing=True)
    keep = {k: data[k] for k in ("gain", "hue_shift_degrees", "before", "after")}
    run.metrics["palette"] = keep
    return run.stage("palette", tone.baked_shading_issues(run.albedo), **keep)


def lod(run):
    """lod.adaptive_chain against the class contract; a LOD that misses its target is an issue."""
    run.lods, rows = lods_.adaptive_chain(run.obj, run.contract)
    run.metrics["lods"] = [{"name": r["name"], "ratio": r["ratio"], "triangles": r["triangles"],
                            "deviation": round(r["deviation"], 6), "normal_angle": round(r["normal_angle"], 3),
                            "met": r["met"]} for r in rows]
    return run.stage("lod", [f"{r['name']} misses its deviation, normal or triangle target" for r in rows
                             if not r["met"]], lods=[r["name"] for r in rows])


def rig(run):
    """Rigged classes: the provider's rig checked against the contract names, or the free auto-rig and skin weights
    (LOD1+ fall back to LOD0's weights through weigh's donor)."""
    if not run.contract["rig_required"]:
        return run.skip("rig", f"class {run.job['class']} needs no rig")
    if run.arm is not None:  # a provider rig keeps its provider bone names (contract_bone_map maps them)
        bones = validate.rig_contract(RIG)["bones"]
        key = run.provider if all(run.provider in b for b in bones) else "name"
        have = {b.name for b in run.arm.data.bones}
        missing = sorted({b[key] for b in bones if b[key] != "unmapped"} - have)
        run.metrics["rig"] = {"source": "provider", "bones": len(have)}
        return run.stage("rig", [f"provider rig has no {RIG} bone {n!r} ({key} names)" for n in missing],
                         source="provider")
    run.arm = autorig.place(run.lods[0], name=f"{run.job['name']}_Rig")
    weights = [autorig.weigh(m, run.arm, donor=None if i == 0 else run.lods[0]) for i, m in enumerate(run.lods)]
    issues = [f"{m.name}: {w['reason']}" for m, w in zip(run.lods, weights) if w["status"] != "PASS"]
    run.metrics["rig"] = {"source": "autorig", "bones": len(run.arm.data.bones),
                          "weights": [{"method": w["method"], "filled": w["filled"]} for w in weights]}
    return run.stage("rig", issues + validate.rig_contract_issues(run.arm, RIG), source="autorig")


def animation(run):
    """The animation contract on the rig's clips; skipped without a rig or without clips."""
    if run.arm is None:
        return run.skip("animation", "no rig")
    if not anim.clips(run.arm):
        return run.skip("animation", "no clips yet: animate with the provider or retarget one, then run "
                                     "cli.py animation-check")
    found = validate.animation_report(run.arm, RIG)
    return run.stage("animation", found["issues"], clips=sorted(found["clips"]))


def export(run):
    """The contract engine's file (FBX for unity/unreal, GLB for godot), read back for static meshes, and the
    per-asset manifest beside it."""
    job, lods, arm = run.job, run.lods or [run.obj], run.arm
    engine, folder = run.contract["engine"], job["out"] / "export"
    kind = exporter.PRESETS[engine]
    info = exporter.provenance("asset/produce.py", asset_id=job["name"], source_type=run.provider)
    exporter.stamp(lods, info)
    path = folder / f"{job['name']}.{kind}"
    if arm is None:
        path = exporter.for_engine(engine, path, lods)
        check = validate.fbx_issues if kind == "fbx" else validate.gltf_issues
        issues = [f"{m.name}: {i}" for m in lods for i in check(path, m)]
    else:
        path = exporter.fbx_rig(path, arm, lods) if kind == "fbx" else exporter.gltf(path, [arm, *lods])
        issues = []
    textures, maps = [], {}
    if run.albedo is not None:
        texture = Path(shutil.copy2(run.albedo, folder / run.albedo.name))
        textures, maps = [manifest.texture_entry(texture, "base_color")], {"base_color": texture.name}
    facts = validate.stats(lods[0])
    record = manifest.build(
        asset_id=job["name"], mesh={"file": path.name, "kind": job["class"],
                                    **{k: facts[k] for k in ("triangles", "vertices", "dimensions", "fingerprint")}},
        materials=[{"name": m, "slots": [i], "maps": maps} for i, m in enumerate(facts["materials"])],
        textures=textures, provenance=info, checks={"export": issues}, lods=manifest.lod_entry(lods),
        rig=manifest.rig_entry(arm) if arm else None, engines=manifest.engine_entry({engine: path.name}, list(maps)))
    run.manifest = manifest.write(folder / f"{job['name']}.json", record)
    run.evidence.update(export=path, manifest=run.manifest)
    return run.stage("export", issues, engine=engine, file=path.name)


def contract(run):
    """validate.contract_issues on the exported manifest (budget, texture sizes, LOD count, rig, engine)."""
    if run.manifest is None:
        return run.stage("contract", ["no manifest: the export stage failed"])
    return run.stage("contract", validate.contract_issues(run.manifest, run.job["class"],
                                                          run.job["overrides"].get("contract")))


def evidence(run):
    """Turntable renders of LOD0 and <out>/metrics.json: rounded, deterministic numbers only (no dates, paths or
    file hashes), so a re-run on the same input writes the same file."""
    out, shown = run.job["out"], run.lods or [run.obj]
    for other in shown[1:]:
        other.hide_render = True
    render.studio(samples=8, resolution=(256, 256))
    renders = render.reference_views(shown[:1], out / "renders", run.job["name"], views=VIEWS)
    facts = validate.stats(shown[0])
    metrics = {"name": run.job["name"], "class": run.job["class"],
               "mesh": {k: facts[k] for k in ("triangles", "vertices", "dimensions", "bounds", "fingerprint")},
               **{k: run.metrics.get(k) for k in ("lods", "rig", "palette", "texture")}}
    path = out / "metrics.json"
    path.write_text(json.dumps(metrics, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    run.evidence.update(metrics=path, renders=out / "renders")
    return run.stage("evidence", renders=[p.name for p in renders])
