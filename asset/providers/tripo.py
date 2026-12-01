"""Tripo text-to-model behind the provider interface (OpenAPI REST). System Python, stdlib only, no bpy."""
from pathlib import Path

from . import base

TRIPO = "https://api.tripo3d.ai/v2/openapi"


def tripo_balance(key):
    return base.http(f"{TRIPO}/user/balance", key=key)["data"]["balance"]


def tripo_make(prompt, out, key):
    """Text to model; returns (the GLB path, the task id)."""
    made = base.http(f"{TRIPO}/task", {"type": "text_to_model", "prompt": prompt}, key)["data"]["task_id"]
    def poll():
        got = base.http(f"{TRIPO}/task/{made}", key=key)["data"]
        state = {"success": "done", "failed": "failed", "cancelled": "failed", "banned": "failed",
                 "expired": "failed"}.get(got["status"], "")
        return state, got
    output = base.wait(poll)["output"]
    return base.fetch(output.get("pbr_model") or output["model"], out / f"{out.name}.glb"), made


class Tripo(base.Provider):
    name, label, licence, key_variable = "tripo", "Tripo AI", "Tripo terms", "TRIPO_API_KEY"
    capabilities = {"text-to-3d": "default (text_to_model)"}
    price_steps = {"text-to-3d": ["text_to_model"]}

    def balance(self):
        return tripo_balance(self.key)

    def submit(self, job):
        path, task_id = tripo_make(job["prompt"], Path(job["out"]), self.key)
        return {"file": path, "task_id": task_id, "model": self.capabilities[job["operation"]]}
