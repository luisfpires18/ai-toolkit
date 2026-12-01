"""Poly Haven CC0 models behind the provider interface: a free library match by name, no generation. System Python,
stdlib only, no bpy. A model that is not CC0 is never downloaded: the owner gets a link."""
import re
import urllib.parse
from pathlib import Path

from . import base

POLYHAVEN = "https://api.polyhaven.com"


def words(text):
    """Lower-case words of a name: Tree_Oak, tree-oak and TreeOak all give {'tree', 'oak'}."""
    return set(re.sub(r"([a-z])([A-Z])", r"\1 \2", text).lower().replace("_", " ").replace("-", " ").split())


def polyhaven_find(name):
    """Poly Haven model id whose id, name, tags or categories hold every word of name, or None."""
    wanted = words(name)
    for asset_id, info in sorted(base.http(f"{POLYHAVEN}/assets?t=models").items()):
        have = words(asset_id) | words(info.get("name", ""))
        for tag in info.get("tags", []) + info.get("categories", []):
            have |= words(tag)
        if wanted <= have:
            return asset_id
    return None


def polyhaven_get(asset_id, out):
    """Download the 1k glTF and the files it includes into out; returns the .gltf path."""
    gltf = base.http(f"{POLYHAVEN}/files/{asset_id}")["gltf"]["1k"]["gltf"]
    for relative, include in gltf.get("include", {}).items():
        target = (out / relative).resolve()
        if not target.is_relative_to(out.resolve()):  # the listing comes from the network
            raise ValueError(f"include outside the asset folder: {relative}")
        base.fetch(include["url"], target)
    return base.fetch(gltf["url"], out / f"{out.name}.gltf")


def ask_links(name):
    query = urllib.parse.quote(" ".join(sorted(words(name))))
    return [f"https://sketchfab.com/search?q={query}&type=models&features=downloadable",
            f"https://poly.pizza/search/{query}"]


class PolyHaven(base.Provider):
    name, label, licence = "polyhaven", "Poly Haven", "CC0"
    capabilities = {"text-to-3d": "CC0 library match by name (no generation)"}
    profiles = False

    def plan(self, job):
        """The library fetch produce waits on: search words (from the name, else the prompt), the asset id when the job
        names one, CC0, cost 0. Read-only and offline: the search runs when the agent fetches."""
        asset_id = job.get("asset_id")
        return {"provider": self.name, "operation": "library-fetch", "model": None, "cost": 0, "unit": None,
                "balance": None, "licence": self.licence, "asset_id": asset_id,
                "search": sorted(words(job.get("name") or job.get("prompt") or "")),
                "fetch": f"{POLYHAVEN}/files/{asset_id}" if asset_id else f"{POLYHAVEN}/assets?t=models"}

    def price(self, op, model=None):
        return {"cost": 0, "unit": None}

    def submit(self, job):
        """No match gives file None and the links to ask the owner with."""
        found = polyhaven_find(job["name"])
        if not found:
            return {"file": None, "task_id": None, "model": None, "links": ask_links(job["name"])}
        return {"file": polyhaven_get(found, Path(job["out"])), "task_id": None, "model": None, "asset_id": found}

    def record(self, result):
        return {"source": f"Free asset (Poly Haven: {result['asset_id']})", "licence": self.licence, "model": None}
