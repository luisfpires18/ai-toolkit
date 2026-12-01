"""Meshy behind the provider interface: text-to-3D (preview, then refine), and from a profile image-to-3D,
multi-image-to-3D, auto-split, remesh, rig and animate (meshy_ops builds the MCP call and the REST request).
System Python, stdlib only, no bpy."""
import copy
from pathlib import Path

from . import base, meshy_ops as ops
from common import usage  # noqa: E402  base.py puts the folder with common/ on sys.path

MESHY = "https://api.meshy.ai/openapi"
BILLING = {"mcp": "the Meshy account the Meshy MCP server is signed into",
           "rest": f"the Meshy account behind MESHY_API_KEY ({MESHY})"}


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
    capabilities = {"text-to-3d": "latest (text-to-3d preview, then refine)", "image-to-3d": "meshy-t2.5",
                    "multi-image-to-3d": "meshy-7.1", "auto-split": "meshy-auto-split", "remesh": "meshy-remesh",
                    "rig": "meshy-rig", "animate": "meshy-animate"}
    price_models = {"text-to-3d": "latest"}
    price_steps = {"text-to-3d": ["text_to_3d_preview", "text_to_3d_refine"], "multi-image-to-3d": ["image_to_3d"],
                   "auto-split": ["auto_split"]}

    def balance(self):
        """The REST account's credits; None without a key (the MCP account's balance is not read here)."""
        return meshy_balance(self.key) if self.key else None

    def price(self, op, model=None, textured=True):
        """prices.json keeps meshy-7.1 and latest mesh-only and "-textured" with the texture; smart topology has one."""
        if op in ("image-to-3d", "multi-image-to-3d") and model and model not in ops.SMART:
            model = model.removesuffix("-textured") + ("-textured" if textured else "")
        return super().price(op, model)

    def request(self, job):
        """(operation, model, mcp, rest) of a job; ProviderError when the profile does not ask for it. job["settings"]
        is the generation profile; image operations take the model from job["model"], else the profile."""
        op = job.get("operation", "text-to-3d")
        image = op in ("image-to-3d", "multi-image-to-3d")
        model = (job.get("model") or (job.get("settings") or {}).get("model") or self.capabilities[op]) if image             else self.capabilities.get(op)
        args = ops.arguments(op, job, model, self.fail)
        return op, model, {"tool": ops.TOOLS[op], "arguments": args}, ops.rest(op, args)

    def plan(self, job):
        """Base plan plus `billing` {mcp, rest} (which account each route bills), `mcp` {tool, arguments} and `rest`
        {method, url, body} (None without MESHY_API_KEY or where REST cannot say it) for every operation but
        text-to-3d. The MCP route needs no key. Refused when the estimate passes the allowance (usage.refusal)."""
        if job.get("operation", "text-to-3d") == "text-to-3d":
            return {**super().plan(job), "billing": {"rest": BILLING["rest"]}}
        op, model, mcp, rest = self.request(job)
        job = {**job, "model": model if op in ("image-to-3d", "multi-image-to-3d") else None}
        planner = self
        if not self.key:  # the MCP route bills the account the MCP server is signed into, not the REST key
            planner = copy.copy(self)
            planner.key_variable = None
        plan = base.Provider.plan(planner, job)
        if mcp["arguments"].get("should_texture") is False:
            plan.update(self.price(op, model, textured=False))
        over = usage.refusal(self.name, plan["cost"], self.env if self.env.get("AI_TOOLKITS_STATE") else None)
        if over:
            raise self.fail(f"refused: {over}")
        return {**plan, "billing": BILLING, "mcp": mcp, "rest": rest if self.key else None}

    def submit(self, job):
        """text-to-3d, or the REST request of a native operation; REST needs MESHY_API_KEY."""
        if not self.key:
            raise self.fail(f"{self.key_variable} not set: REST bills the account behind it; use the MCP tool instead")
        op = job.get("operation", "text-to-3d")
        out = Path(job["out"])
        if op == "text-to-3d":
            path, task_id = meshy_make(job["prompt"], out, self.key)
            return {"file": path, "task_id": task_id, "model": self.capabilities[op]}
        op, model, mcp, rest = self.request(job)
        if rest is None:
            raise self.fail(f"{op} has no single REST request: use the MCP tool {mcp['tool']}")
        made = base.http(rest["url"], rest["body"], self.key)["result"]
        def poll():
            got = base.http(f"{rest['url']}/{made}", key=self.key)
            return {"SUCCEEDED": "done", "FAILED": "failed", "CANCELED": "failed"}.get(got["status"], ""), got
        got = base.wait(poll)
        return {"file": ops.ingest(got, out), "task_id": made, "model": model, "operation": op,
                "settings": mcp["arguments"], "reference": job.get("reference"), "prompt": job.get("prompt"),
                "out": out, "cost": job.get("cost")}

    def record(self, result):
        """A finished MCP or REST result {operation, task_id, model, settings, model_urls or file, out, cost, reference,
        entry}: ingests the file (downloads only with base.fetch), writes provenance.json when `out` is given and
        settles the ledger line `entry` (with `actual`). Returns {source, licence, model, task_id, operation,
        settings, file, provenance}."""
        found = {**super().record(result), "task_id": result.get("task_id") or result.get("id"),
                 "operation": result.get("operation", "text-to-3d"), "settings": result.get("settings"),
                 "file": None, "provenance": None}
        if result.get("out"):
            path = ops.ingest(result, result["out"])
            found["file"] = str(path) if path else None
            found["provenance"] = str(ops.write_provenance(self, {**result, "task_id": found["task_id"]}))
        if result.get("entry"):
            usage.settle(result["entry"], result.get("actual"), found["task_id"],
                         self.env if self.env.get("AI_TOOLKITS_STATE") else None)
        return found
