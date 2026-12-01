"""Provider adapters (the interface is base.Provider) and the owner's provider choice. System Python, stdlib only.

There is no default provider and no fallback: resolve() reads the owner's choice, get() builds that one adapter.
"""
import re
from pathlib import Path

from . import meshy, polyhaven, tripo

ADAPTERS = {"meshy": meshy.Meshy, "tripo": tripo.Tripo, "polyhaven": polyhaven.PolyHaven}
WHERE = "--provider, the ASSET_PROVIDER environment variable, or an `asset_provider: <name>` line in .ai/PROJECT.md"
LINE = re.compile(r"^\W*asset_provider\W*?:\W*(\w+)", re.M | re.I)


def project_provider(start="."):
    """(name, path) from the nearest .ai/PROJECT.md with an asset_provider line, searching from start up to the
    repository root (the folder with .git); (None, None) when there is none."""
    here = Path(start).resolve()
    for folder in (here, *here.parents):
        path = folder / ".ai" / "PROJECT.md"
        found = LINE.search(path.read_text(encoding="utf-8")) if path.is_file() else None
        if found:
            return found.group(1), str(path)
        if (folder / ".git").exists():
            break
    return None, None


def resolve(flag=None, env=None, start="."):
    """(provider name, where it was set). The task flag wins, then ASSET_PROVIDER, then .ai/PROJECT.md. ValueError
    when none is set or the name is not an adapter."""
    name, where = flag, "--provider"
    if not name:
        name, where = (env or {}).get("ASSET_PROVIDER"), "ASSET_PROVIDER"
    if not name:
        name, where = project_provider(start)
    if not name:
        raise ValueError(f"no asset provider set: the owner sets one with {WHERE}")
    if name.lower() not in ADAPTERS:
        raise ValueError(f"unknown asset provider {name!r} from {where}: one of {', '.join(ADAPTERS)}")
    return name.lower(), where


def get(name, env=None):
    """The adapter for one provider name, reading its key from env."""
    return ADAPTERS[name](env)
