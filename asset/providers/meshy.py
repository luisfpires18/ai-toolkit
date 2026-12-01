"""Meshy text-to-3D (preview, then refine) behind the provider interface. System Python, stdlib only, no bpy."""
from pathlib import Path

from . import base

MESHY = "https://api.meshy.ai/openapi"


def meshy_balance(key):
    return base.http(f"{MESHY}/v1/balance", key=key)["balance"]


def meshy_make(prompt, out, key):
    """Text to 3D preview, then refine (texture); returns (the GLB path, the refine task id)."""
    def task(mode, extra):
        made = base.http(f"{MESHY}/v2/text-to-3d", {"mode": mode, **extra}, key)["result"]
        def poll():
            got = base.http(f"{MESHY}/v2/text-to-3d/{made}", key=key)
            state = {"SUCCEEDED": "done", "FAILED": "failed", "CANCELED": "failed"}.get(got["status"], "")
            return state, got
        return made, base.wait(poll)
    preview, _ = task("preview", {"prompt": prompt, "ai_model": "latest"})
    refine_id, refined = task("refine", {"preview_task_id": preview})
    return base.fetch(refined["model_urls"]["glb"], out / f"{out.name}.glb"), refine_id


class Meshy(base.Provider):
    name, label, licence, key_variable = "meshy", "MeshyAI", "Meshy terms", "MESHY_API_KEY"
    native_pose = True  # Meshy offers a T-pose mode
    capabilities = {"text-to-3d": "latest (text-to-3d preview, then refine)"}
    price_models = {"text-to-3d": "latest"}
    price_steps = {"text-to-3d": ["text_to_3d_preview", "text_to_3d_refine"]}

    def balance(self):
        return meshy_balance(self.key)

    def submit(self, job):
        path, task_id = meshy_make(job["prompt"], Path(job["out"]), self.key)
        return {"file": path, "task_id": task_id, "model": self.capabilities[job["operation"]]}
