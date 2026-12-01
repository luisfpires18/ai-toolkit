"""Meshy native operations: the MCP call and the REST request of one job, built from a generation profile (the job's
settings), and the record of a finished result. System Python, stdlib only, no bpy.

Operations (the names plan(job) takes): image-to-3d, multi-image-to-3d, auto-split, remesh, rig, animate. The profile
decides what is planned: auto-split only with `segmentation`, remesh only with `target_polycount`, rig and animate only
for a class whose contract needs a rig. Argument names follow the Meshy MCP tools and the Meshy API docs.
"""
import base64
import mimetypes
import shutil
from pathlib import Path

from . import base
import provenance as prov  # noqa: E402  asset/ is on sys.path (base.py)

API = "https://api.meshy.ai/openapi/v1"
SMART = ("meshy-t2", "meshy-t2.5")  # smart topology: single image only, made at target_polycount
SIZES = {2048: "2k", 4096: "4k", 8192: "8k"}
TOOLS = {"image-to-3d": "meshy_image_to_3d", "multi-image-to-3d": "meshy_multi_image_to_3d",
         "auto-split": "meshy_auto_split", "remesh": "meshy_remesh", "rig": "meshy_rig", "animate": "meshy_animate"}
PATHS = {"image-to-3d": "image-to-3d", "multi-image-to-3d": "multi-image-to-3d", "auto-split": "print/split",
         "remesh": "remesh", "rig": "rigging", "animate": "animations"}
NEEDS = {"auto-split": "input_task_id", "remesh": "input_task_id", "rig": "input_task_id", "animate": "rig_task_id"}


def _image(path, fail):
    file = Path(path).resolve()
    if not file.is_file():
        raise fail(f"reference image {path} not found")
    return str(file)


def _texture(profile, fail):
    """The texture arguments of a profile; refuses what the texture model cannot do (before any charge)."""
    if profile.get("texture_model") == "none":
        return {"should_texture": False}
    out = {"should_texture": True, "texture_resolution": SIZES.get(profile.get("texture_size"), "2k"),
           "enable_pbr": bool(profile.get("pbr"))}
    if profile.get("texture_model"):
        out["texture_model"] = profile["texture_model"]
    if out.get("texture_model") == "meshy-n1" and (out["enable_pbr"] or out["texture_resolution"] != "2k"):
        raise fail("texture model meshy-n1 is 2K base color only: no PBR, no 4K or 8K")
    if "delight" in profile:
        out["remove_lighting"] = bool(profile["delight"])
    return out


def arguments(op, job, model, fail):
    """The MCP tool arguments of one job; ProviderError when the profile or job cannot make them."""
    profile = job.get("settings") or {}
    if op in NEEDS and not job.get(NEEDS[op]):
        raise fail(f"{op} needs the finished task id of the step before it ({NEEDS[op]})")
    if op == "auto-split":
        if not profile.get("segmentation"):
            raise fail("the profile does not ask for segmentation: no auto-split planned")
        parts = profile["segmentation"]
        return {"input_task_id": job["input_task_id"], **({"mode": "by_parts", "prompt": parts}
                if isinstance(parts, str) else {"mode": "auto"}), "target_formats": ["glb"]}
    if op == "remesh":
        if not profile.get("target_polycount"):
            raise fail("the profile has no target_polycount: no remesh planned")
        return {"input_task_id": job["input_task_id"], "target_polycount": profile["target_polycount"],
                "topology": profile.get("topology", "triangle"), "target_formats": ["glb"]}
    if op in ("rig", "animate"):
        from reference import rig_required
        if not rig_required(job.get("class")):
            raise fail(f"class {job.get('class')!r} needs no rig: no {op} planned")
        if op == "rig":
            return {"input_task_id": job["input_task_id"], "height_meters": job.get("height_meters", 1.7)}
        if not job.get("action_ids"):
            raise fail("animate needs action_ids from meshy_list_animations (free)")
        ids = list(job["action_ids"])
        return {"rig_task_id": job["rig_task_id"], **({"action_id": ids[0]} if len(ids) == 1 else {"action_ids": ids})}
    smart = model in SMART
    if op == "multi-image-to-3d":
        images = job.get("images") or []
        if smart or not 1 <= len(images) <= 4:
            raise fail("multi-image-to-3d takes 1 to 4 images and no smart-topology model (meshy-t2, meshy-t2.5)")
        args = {"file_paths": [_image(p, fail) for p in images]}
    else:
        if not job.get("reference"):
            raise fail("image-to-3d needs the job's reference (reference.json)")
        args = {"file_path": _image(job["reference"]["path"], fail)}
    args["ai_model"] = model
    if smart:
        args["model_type"] = "smart-topology"
    if profile.get("target_polycount"):
        args["target_polycount"] = profile["target_polycount"]
        if not smart:
            args["should_remesh"] = True
    args["topology"] = profile.get("topology", "triangle")
    if profile.get("pose_mode"):
        args["pose_mode"] = profile["pose_mode"]
    args.update(_texture(profile, fail))
    args["target_formats"] = ["glb"]
    return args


def rest(op, args):
    """{method, url, body}: the same call as REST. Local images go as data URIs; None when REST cannot express it."""
    body = dict(args)
    for key, name in (("file_path", "image_url"), ("file_paths", "image_urls")):
        if key in body:
            files = [body.pop(key)] if key == "file_path" else body.pop(key)
            uris = [f"data:{mimetypes.guess_type(f)[0] or 'image/png'};base64,"
                    f"{base64.b64encode(Path(f).read_bytes()).decode()}" for f in files]
            body[name] = uris[0] if key == "file_path" else uris
    if "action_ids" in body:
        return None  # the animations endpoint takes one action_id per request
    return {"method": "POST", "url": f"{API}/{PATHS[op]}", "body": body}


def url_of(result):
    """The model file URL in a Meshy task result (REST body or MCP json), or None."""
    task = result.get("result") if isinstance(result.get("result"), dict) else result
    urls = task.get("model_urls") or {}
    return (urls.get("glb") or task.get("rigged_character_glb_url") or task.get("animation_glb_url")
            or result.get("model_url"))


def ingest(result, folder):
    """The model file of a result inside folder: a local file is copied in, a URL is fetched with base.fetch."""
    folder = Path(folder)
    if result.get("file"):
        path = Path(result["file"])
        if path.parent.resolve() != folder.resolve():
            folder.mkdir(parents=True, exist_ok=True)
            path = Path(shutil.copy2(path, folder / path.name))
        return path
    url = url_of(result)
    return base.fetch(url, folder / f"{folder.name}.glb") if url else None


def write_provenance(adapter, result):
    """provenance.json of a result that names its asset folder (`out`): model id, settings (without local paths),
    task id, reference block, estimated cost; returns the path."""
    settings = {k: v for k, v in (result.get("settings") or {}).items() if k not in ("file_path", "file_paths")}
    return prov.write(result["out"], adapter.name, result["model"], result["task_id"], result.get("prompt"),
                      adapter.licence, result.get("cost"), result.get("actual"), "credits", result.get("reference"),
                      settings, result["operation"])
