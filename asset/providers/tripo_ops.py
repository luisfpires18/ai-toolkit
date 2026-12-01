"""Tripo native operations: the MCP call and the REST request of one job, built from a generation profile (the job's
settings), and the record of a finished result. System Python, stdlib only, no bpy.

Operations (the names plan(job) takes): image-to-3d, multi-image-to-3d, segment, smart-low-poly, texture, remesh. The
profile decides what is planned: the model (HD v3.1, Smart Mesh P1 or P2.0, a rule may switch it), face_limit, quad
or triangle (topology), texture (texture_model "none": off), texture_quality from texture_size, pbr and delight; segment
only with `segmentation`. Argument names follow the Tripo Studio MCP tool schemas.

Two accounts, never mixed: the MCP tools bill the Tripo Studio subscription (personal Studio account; ids are Studio
model UUIDs, `source_model_id`); REST bills the separate Tripo OpenAPI account (TRIPO_API_KEY; ids are OpenAPI task ids,
`input_task_id`). Images reach MCP through an upload grant (tripo_create_image_upload_grant, HTTP PUT, then the
object_key) and REST through POST /upload (the image_token).
"""
import hashlib
import json
import mimetypes
import shutil
import urllib.request
import uuid
from pathlib import Path

from . import base
import provenance as prov  # noqa: E402  asset/ is on sys.path (base.py)

API = "https://api.tripo3d.ai/v2/openapi"
BILLING = {"mcp": "Tripo Studio subscription (the personal Studio account the Tripo MCP is connected to)",
           "rest": f"Tripo OpenAPI account (TRIPO_API_KEY, {API}), separate from Studio: credits, task and model ids "
                   "are not shared"}
# profile model -> (MCP family, model_version, max faces as triangles, max faces as quads; None: no quads)
MODELS = {"v3.1-hd": ("hd", "v3.1-20260211", 1000000, 50000),
          "smart-mesh-p1": ("smart_mesh", "Nexus-v1.0-20260214", 20000, None),
          "smart-mesh-p2.0": ("smart_mesh", "Nexus-v2.0-20260801", 50000, 25000)}
QUALITY = {2048: "standard", 4096: "detailed", 8192: "extreme"}
GRAINS = ("simple", "balanced", "detailed")
VIEWS = ("front", "left", "back", "right")
TOOLS = {"image-to-3d": "tripo_image_to_model", "multi-image-to-3d": "tripo_multiview_to_model",
         "segment": "tripo_segment_model", "smart-low-poly": "tripo_smart_low_poly_model",
         "texture": "tripo_texture_model", "remesh": "tripo_remesh_model"}
REST_TYPES = {"image-to-3d": "image_to_model", "multi-image-to-3d": "multiview_to_model",
              "segment": "mesh_segmentation", "smart-low-poly": "highpoly_to_lowpoly", "texture": "texture_model"}
NATIVE = ("segment", "smart-low-poly", "texture", "remesh")  # work on a finished Studio model
IMAGE_KEYS = ("image_key", *VIEWS)


def files(op, job, fail):
    """The local images a job uploads, in order (multi-image: front, left, back, right)."""
    if op == "multi-image-to-3d":
        paths = job.get("images") or []
        if not 2 <= len(paths) <= 4:
            raise fail("multi-image-to-3d takes 2 to 4 images: front first, then left, back, right")
    elif op in ("image-to-3d", "texture"):
        if not job.get("reference"):
            raise fail(f"{op} needs the job's reference (reference.json)")
        paths = [job["reference"]["path"]]
    else:
        return []
    found = [Path(p).resolve() for p in paths]
    for path in found:
        if not path.is_file():
            raise fail(f"reference image {path} not found")
    return [str(p) for p in found]


def _limit(profile, top, fail, what):
    limit = profile.get("face_limit")
    if not isinstance(limit, int) or not 500 <= limit <= top:
        raise fail(f"{what}: face_limit {limit} is not within 500-{top}")
    return limit


def _texture(profile):
    if profile.get("texture_model") == "none":
        return {"texture": False}  # the schema: omit pbr, texture_quality and delight without a texture
    out = {"texture": True, "texture_quality": QUALITY.get(profile.get("texture_size"), "standard"),
           "pbr": bool(profile.get("pbr"))}
    if "delight" in profile:
        out["delight"] = bool(profile["delight"])
    return out


def arguments(op, job, model, fail):
    """The MCP tool arguments of one job (images as `<object_key of upload N>`); ProviderError when the profile or
    job cannot make them."""
    profile = job.get("settings") or {}
    quad = profile.get("topology", "triangle") == "quad"
    keys = [f"<object_key of upload {n + 1}>" for n in range(len(files(op, job, fail)))]
    if op in NATIVE:
        if not job.get("source_model_id"):
            raise fail(f"{op} needs the Studio model id of the finished model (source_model_id, from task.model_ids)")
        args = {"source_model_id": job["source_model_id"]}
    if op == "segment":
        grain = profile.get("segmentation")
        if not grain:
            raise fail("the profile does not ask for segmentation: no segment planned")
        args["segmentation_granularity"] = grain if grain in GRAINS else "balanced"
    elif op == "smart-low-poly":
        if not job.get("part_names"):
            raise fail("smart-low-poly needs part_names from tripo_get_model_asset (free, parts_known=true)")
        args.update(face_limit=_limit(profile, 10000 if quad else 20000, fail, op), quad=quad, do_bake=True,
                    part_names=list(job["part_names"]))
    elif op == "remesh":
        args.update(face_limit=_limit(profile, 50000, fail, op), quad=quad)
    elif op == "texture":
        if profile.get("texture_model") == "none":
            raise fail("the profile asks for no texture: no texture planned")
        args.update(image_key=keys[0], texture_quality=QUALITY.get(profile.get("texture_size"), "standard"),
                    delight=bool(profile.get("delight")))
    else:
        if model not in MODELS:
            raise fail(f"model {model!r} is not one of {sorted(MODELS)}")
        family, version, tris, quads = MODELS[model]
        if quad and not quads:
            raise fail(f"{model} makes triangles only")
        args = {"image_key": keys[0]} if op == "image-to-3d" else dict(zip(VIEWS, keys))
        args.update(family=family, model_version=version,
                    face_limit=_limit(profile, quads if quad else tris, fail, model), quad=quad, **_texture(profile))
    seed = json.dumps([op, args, (job.get("reference") or {}).get("sha256"), job.get("images")], sort_keys=True,
                      default=str)
    digest = hashlib.sha256(seed.encode()).hexdigest()[:24]
    args["idempotency_key"] = job.get("idempotency_key") or f"ai-toolkits-{op}-{digest}"  # stable per intent
    return args


def uploads(paths):
    """The MCP upload steps for local images: grant, PUT, then pass the object_key."""
    return [{"tool": "tripo_create_image_upload_grant", "file": p,
             "arguments": {"content_type": mimetypes.guess_type(p)[0] or "image/png",
                           "size_bytes": Path(p).stat().st_size},
             "then": f"HTTP PUT the file to upload_url with required_headers; its object_key is "
                     f"<object_key of upload {n + 1}>"}
            for n, p in enumerate(paths)]


def rest(op, args, job, paths, tokens=None):
    """{method, url, body, uploads}: the same call on the OpenAPI account, or None where REST cannot say it (remesh,
    Smart Mesh, a native operation without the OpenAPI task id `input_task_id`)."""
    if op == "remesh" or args.get("family") == "smart_mesh" or (op in NATIVE and not job.get("input_task_id")):
        return None
    tokens = tokens or [f"<image_token of upload {n + 1}>" for n in range(len(paths))]
    file = [{"type": Path(p).suffix.lstrip(".").lower() or "png", "file_token": t} for p, t in zip(paths, tokens)]
    body = {"type": REST_TYPES[op]}
    if op in NATIVE:
        body["original_model_task_id"] = job["input_task_id"]
    if op == "image-to-3d":
        body["file"] = file[0]
    elif op == "multi-image-to-3d":
        body["files"] = file + [{}] * (4 - len(file))
    elif op == "smart-low-poly":
        body.update(face_limit=args["face_limit"], quad=args["quad"], bake=args["do_bake"])
    elif op == "texture":
        body.update(texture=True, texture_quality=args["texture_quality"], texture_prompt={"image": file[0]})
    if op in ("image-to-3d", "multi-image-to-3d"):
        body.update({k: args[k] for k in ("model_version", "face_limit", "quad", "texture", "pbr", "texture_quality")
                     if k in args})
    return {"method": "POST", "url": f"{API}/task", "body": body,
            "uploads": [{"method": "POST", "url": f"{API}/upload", "file": p} for p in paths]}


def upload(path, key):
    """POST one image to the OpenAPI account (multipart); returns its image_token."""
    boundary, file = uuid.uuid4().hex, Path(path)
    body = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{file.name}"\r\nContent-Type: '
            f'{mimetypes.guess_type(file.name)[0] or "image/png"}\r\n\r\n').encode() + file.read_bytes() \
        + f"\r\n--{boundary}--\r\n".encode()
    headers = {"Content-Type": f"multipart/form-data; boundary={boundary}", "Authorization": f"Bearer {key}",
               "User-Agent": "ai-toolkits-asset"}
    with urllib.request.urlopen(urllib.request.Request(f"{API}/upload", body, headers), timeout=120) as reply:
        return json.load(reply)["data"]["image_token"]


def url_of(result):
    """The model file URL of a Tripo result (MCP tripo_get_model_asset model_url, or a REST task's output), or None."""
    task = result.get("data") if isinstance(result.get("data"), dict) else result
    output = task.get("output") or {}
    return result.get("model_url") or output.get("pbr_model") or output.get("model") or output.get("base_model")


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
    """provenance.json of a result that names its asset folder (`out`): model, Studio model id (in settings), settings
    without upload keys, task id, reference block, estimated cost; returns the path."""
    settings = {k: v for k, v in (result.get("settings") or {}).items() if k not in IMAGE_KEYS}
    if result.get("model_id"):
        settings["model_id"] = result["model_id"]
    return prov.write(result["out"], adapter.name, result["model"], result["task_id"], result.get("prompt"),
                      adapter.licence, result.get("cost"), result.get("actual"), "credits", result.get("reference"),
                      settings, result["operation"])
