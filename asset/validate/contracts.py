"""Processing contracts per asset class: asset/contracts/classes/<class>.json checked against a manifest."""
import json
from pathlib import Path

CLASSES_DIR = Path(__file__).resolve().parent.parent / "contracts" / "classes"
KEYS = {"class", "max_triangles", "texture_sizes", "min_lods", "rig_required", "engine", "lod_max_deviation",
        "lod_max_normal_angle", "lod_thin"}  # lod_*: lod.adaptive_chain targets, lengths as fractions of the diagonal


def load_contract(name, override=None):
    """The class defaults, with the keys of the game's override file replacing theirs. Raises ValueError."""
    file = CLASSES_DIR / f"{name}.json"
    if not file.exists():
        known = sorted(p.stem for p in CLASSES_DIR.glob("*.json"))
        raise ValueError(f"no contract for class {name!r}; known: {known}")
    contract = json.loads(file.read_text())
    if override:
        try:
            extra = json.loads(Path(override).read_text())
        except (OSError, ValueError) as error:
            raise ValueError(f"cannot read override {override}: {error}")
        if not isinstance(extra, dict) or set(extra) - KEYS:
            raise ValueError(f"override {override} must be an object using only {sorted(KEYS)}")
        contract.update(extra)
    return contract


def contract_issues(path, name, override=None, engine=True):
    """manifest_issues plus one issue per way the manifest breaks the class contract (or the override of it).
    engine=False skips the engines entry check (a legacy manifest from before the engines block)."""
    from .manifests import manifest_issues
    from .. import manifest

    issues = manifest_issues(path)
    try:
        contract = load_contract(name, override)
    except ValueError as error:
        return issues + [str(error)]
    if issues:  # a manifest that does not match disk cannot be judged against a class
        return issues
    data = manifest.read(Path(path))
    if "assets" in data:
        return [f"{Path(path).name} is a folder index; check each asset's own manifest against {name}"]
    label = contract["class"]
    triangles = data.get("mesh", {}).get("triangles")
    if not isinstance(triangles, int) or isinstance(triangles, bool):
        issues.append(f"mesh has no triangle count to check against the {label} budget")
    elif triangles > contract["max_triangles"]:
        issues.append(f"mesh has {triangles} triangles, over the {label} budget of {contract['max_triangles']}")
    allowed = contract["texture_sizes"]
    for texture in data.get("textures", []):
        size = texture.get("size")
        if not (isinstance(size, list) and len(size) == 2 and all(edge in allowed for edge in size)):
            issues.append(f"{texture.get('file')} is {size}, a {label} texture edge must be one of {allowed}")
    lods = len(data.get("lods", [])) or 1  # a manifest with no lods block is a single mesh: LOD0 only
    if lods < contract["min_lods"]:
        issues.append(f"{lods} LOD(s), the {label} contract requires {contract['min_lods']}")
    if contract["rig_required"] and "rig" not in data:
        issues.append(f"no rig, the {label} contract requires one")
    if engine and contract["engine"] and contract["engine"] not in data.get("engines", {}):
        issues.append(f"no {contract['engine']} entry in engines, the {label} contract names that engine preset")
    return issues
