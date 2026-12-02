"""The owner's provider choice per category, resolved Issue > Milestone > .ai/PROJECT.md. Stdlib only, no network.

A value is one provider name for every category (`elevenlabs`) or a map per category
(`{music: lyria, sfx: elevenlabs}`), given as a dict or as that text. The Issue and Milestone values come from the
job (the agent copies them from the task and its milestone); the PROJECT value is a `<key>: <value>` line in the
nearest .ai/PROJECT.md from the start folder upward, stopping at the repository root (the folder with .git).
Each category resolves on its own: an Issue map without `music` leaves music to the Milestone, then PROJECT.
There is no toolkit default and no fallback: an unset category is an error, never another provider.
"""
import re
from pathlib import Path

LAYERS = ("issue", "milestone", "project")
PAIR = re.compile(r"(\w+)\s*:\s*([\w-]+)")


def project_value(key, start="."):
    """(raw value text, PROJECT.md path) of the first `<key>:` line in the nearest .ai/PROJECT.md that has one;
    (None, None) when there is none."""
    line = re.compile(rf"^\W*{re.escape(key)}\W*?:(.*)$", re.M | re.I)
    here = Path(start).resolve()
    for folder in (here, *here.parents):
        path = folder / ".ai" / "PROJECT.md"
        found = line.search(path.read_text(encoding="utf-8")) if path.is_file() else None
        if found and found.group(1).strip(" `*"):
            return found.group(1).strip(" `*"), str(path)
        if (folder / ".git").exists():
            break
    return None, None


def parse(value, categories):
    """{category: provider} from one value; {} for None or empty. ValueError on an unknown category or bad text."""
    if value is None or value == "":
        return {}
    if isinstance(value, str) and "{" not in value and ":" not in value:
        name = value.strip().lower()
        if not re.fullmatch(r"[\w-]+", name):
            raise ValueError(f"provider {value!r} is not one name or a {{category: provider}} map")
        return dict.fromkeys(categories, name)
    pairs = value.items() if isinstance(value, dict) else PAIR.findall(value)
    found = {str(k).strip().lower(): str(v).strip().lower() for k, v in pairs if str(v).strip()}
    unknown = sorted(set(found) - set(categories))
    if unknown or (isinstance(value, str) and not found):
        raise ValueError(f"provider map {value!r}: categories are {', '.join(categories)}")
    return found


def resolve(key, category, categories, issue=None, milestone=None, start="."):
    """(provider, where it was set: "issue", "milestone" or the PROJECT.md path) for one category. ValueError
    `no <key> for <category>` when no layer sets it."""
    if category not in categories:
        raise ValueError(f"unknown category {category!r}: one of {', '.join(categories)}")
    text, path = project_value(key, start)
    for layer, value in zip(LAYERS, (issue, milestone, text)):
        name = parse(value, categories).get(category)
        if name:
            return name, (path if layer == "project" else layer)
    raise ValueError(f"no {key} for {category}")
