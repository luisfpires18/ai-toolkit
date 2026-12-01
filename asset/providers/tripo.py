"""Tripo behind the provider interface: text-to-model (OpenAPI REST), and from a profile image-to-3D, multi-image-to-3D,
segment, smart low-poly, texture and remesh (tripo_ops builds the MCP call and the REST request). The MCP route bills
the Tripo Studio subscription, REST the separate OpenAPI account (TRIPO_API_KEY). System Python, stdlib only, no bpy."""
import copy
from pathlib import Path

from . import base, tripo_ops as ops
from common import usage  # noqa: E402  base.py puts the folder with common/ on sys.path

TRIPO = ops.API
IMAGE = ("image-to-3d", "multi-image-to-3d")


def tripo_balance(key):
    return base.http(f"{TRIPO}/user/balance", key=key)["data"]["balance"]


def tripo_wait(made, key):
    def poll():
        got = base.http(f"{TRIPO}/task/{made}", key=key)["data"]
        state = {"success": "done", "failed": "failed", "cancelled": "failed", "banned": "failed",
                 "expired": "failed"}.get(got["status"], "")
        return state, got
    return base.wait(poll)


def tripo_make(prompt, out, key):
    """Text to model; returns (the GLB path, the task id)."""
    made = base.http(f"{TRIPO}/task", {"type": "text_to_model", "prompt": prompt}, key)["data"]["task_id"]
    output = tripo_wait(made, key)["output"]
    return base.fetch(output.get("pbr_model") or output["model"], out / f"{out.name}.glb"), made


class Tripo(base.Provider):
    name, label, licence, key_variable = "tripo", "Tripo AI", "Tripo terms", "TRIPO_API_KEY"
    # no native pose mode: a character needs a T-pose reference (native_pose stays False)
    capabilities = {"text-to-3d": "default (text_to_model)", "image-to-3d": "v3.1-hd", "multi-image-to-3d": "v3.1-hd",
                    "segment": "tripo-segment", "smart-low-poly": "tripo-smart-low-poly", "texture": "tripo-texture",
                    "remesh": "tripo-remesh"}
    price_steps = {"text-to-3d": ["text_to_model"]}

    def balance(self):
        """The OpenAPI account's credits; None without a key (the Studio balance is not read here)."""
        return tripo_balance(self.key) if self.key else None

    def request(self, job):
        """(operation, model, mcp, args, paths) of a job; ProviderError when the profile does not ask for it."""
        op = job.get("operation", "text-to-3d")
        if op not in ops.TOOLS:
            raise self.fail(f"cannot do {op} (offers: {', '.join(self.capabilities)})")
        model = (job.get("model") or (job.get("settings") or {}).get("model") or self.capabilities[op]) if op in IMAGE \
            else self.capabilities[op]
        args = ops.arguments(op, job, model, self.fail)
        paths = ops.files(op, job, self.fail)
        return op, model, {"tool": ops.TOOLS[op], "arguments": args, "uploads": ops.uploads(paths)}, args, paths

    def plan(self, job):
        """Base plan plus `billing` {mcp, rest} (which account each route bills), `mcp` {tool, arguments, uploads} and
        `rest` {method, url, body, uploads} (None without TRIPO_API_KEY or where REST cannot say it) for every
        operation but text-to-3d. The MCP route needs no key. Refused when the estimate passes the allowance."""
        if job.get("operation", "text-to-3d") == "text-to-3d":
            return {**super().plan(job), "billing": {"rest": ops.BILLING["rest"]}}
        op, model, mcp, args, paths = self.request(job)
        planner = self
        if not self.key:  # the Studio route bills the subscription, not the OpenAPI key
            planner = copy.copy(self)
            planner.key_variable = None
        plan = base.Provider.plan(planner, {**job, "model": model if op in IMAGE else None})
        over = usage.refusal(self.name, plan["cost"], self.env if self.env.get("AI_TOOLKITS_STATE") else None)
        if over:
            raise self.fail(f"refused: {over}")
        rest = ops.rest(op, args, job, paths) if self.key else None
        return {**plan, "billing": ops.BILLING, "mcp": mcp, "rest": rest}

    def submit(self, job):
        """text-to-3d, or the REST request of a native operation on the OpenAPI account (key needed)."""
        op = job.get("operation", "text-to-3d")
        out = Path(job["out"])
        if op == "text-to-3d":
            path, task_id = tripo_make(job["prompt"], out, self.key)
            return {"file": path, "task_id": task_id, "model": self.capabilities[op]}
        if not self.key:
            raise self.fail(f"{self.key_variable} not set: REST bills the OpenAPI account; use the MCP tool instead")
        op, model, mcp, args, paths = self.request(job)
        if ops.rest(op, args, job, paths) is None:
            raise self.fail(f"{op} has no single REST request: use the MCP tool {mcp['tool']}")
        rest = ops.rest(op, args, job, paths, [ops.upload(p, self.key) for p in paths])
        made = base.http(rest["url"], rest["body"], self.key)["data"]["task_id"]
        got = tripo_wait(made, self.key)
        return {"file": ops.ingest(got, out), "task_id": made, "model": model, "operation": op, "settings": args,
                "reference": job.get("reference"), "prompt": job.get("prompt"), "out": out, "cost": job.get("cost")}

    def record(self, result):
        """A finished MCP or REST result {operation, task_id, model, model_id (Studio), settings, model_url | output |
        file, out, cost, actual, reference, prompt, entry}: ingests the file (downloads only with base.fetch), writes
        provenance.json when `out` is given and settles the ledger line `entry` (with `actual`). Returns {source,
        licence, model, task_id, operation, settings, file, provenance}."""
        found = {**super().record(result), "task_id": result.get("task_id"),
                 "operation": result.get("operation", "text-to-3d"), "settings": result.get("settings"),
                 "file": None, "provenance": None}
        if result.get("out"):
            path = ops.ingest(result, result["out"])
            found["file"] = str(path) if path else None
            found["provenance"] = str(ops.write_provenance(self, result))
        if result.get("entry"):
            usage.settle(result["entry"], result.get("actual"), found["task_id"],
                         self.env if self.env.get("AI_TOOLKITS_STATE") else None)
        return found
