"""Generation profiles: asset/profiles/<provider>/<class>.json, the model and settings the agent asks the owner's
provider for, per asset class. System Python, stdlib only, no bpy.

Profiles are defaults: a game overrides keys with its own JSON file (--override), never edits these. The agent picks the
profile; the owner picks the provider. Every field cites its source (a benchmark issue or provider doc) in `why`.
"""
import importlib.util
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROFILES = HERE / "profiles"
sys.path.insert(0, str(HERE))  # providers/ is stdlib only
# validate/contracts.py is stdlib only, but the validate package imports bpy: load the file alone
_spec = importlib.util.spec_from_file_location("asset_contracts", HERE / "validate" / "contracts.py")
contracts = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(contracts)

KEYS = {"provider", "class", "operation", "model", "face_limit", "target_polycount", "topology", "texture_size",
        "texture_model", "pbr", "delight", "segmentation", "pose_mode", "rules", "why"}
TOPOLOGIES = ("triangle", "quad")


def load(provider, klass, override=None):
    """The profile, with the keys of the game's override file replacing its own (`why` entries merged). ValueError."""
    file = PROFILES / str(provider) / f"{klass}.json"
    if not file.is_file():
        known = sorted(f"{p.parent.name}/{p.stem}" for p in PROFILES.glob("*/*.json"))
        raise ValueError(f"no profile for {provider} {klass}; known: {known}")
    profile = json.loads(file.read_text(encoding="utf-8"))
    if override:
        try:
            extra = json.loads(Path(override).read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            raise ValueError(f"cannot read override {override}: {error}")
        allowed = KEYS - {"provider", "class"}
        if not isinstance(extra, dict) or set(extra) - allowed:
            raise ValueError(f"override {override} must be an object using only {sorted(allowed)}")
        profile.update({**extra, "why": {**profile.get("why", {}), **extra.get("why", {})}})
    return profile


def matches(when, facts):
    """`min_<fact>`: facts[fact] >= value; any other key: facts[key] == value."""
    return all(facts.get(k[4:], 0) >= v if k.startswith("min_") else facts.get(k) == v for k, v in when.items())


def select(profile, facts=None):
    """The profile with the model of its first rule whose `when` matches facts (e.g. {"parts": 12}); no match: as is."""
    for rule in profile.get("rules", []):
        if matches(rule["when"], facts or {}):
            return {**profile, "model": rule["model"], "why": {**profile["why"], "model": rule["why"]}}
    return profile


def models(provider, operation):
    """Every model a shipped profile of provider names for operation, its rules' models included."""
    found = set()
    for file in (PROFILES / provider).glob("*.json"):
        profile = json.loads(file.read_text(encoding="utf-8"))
        if profile.get("operation") == operation:
            found |= {profile["model"], *(rule["model"] for rule in profile.get("rules", []))}
    return found


def profile_issues(profile, name, override=None):
    """One issue per way the profile breaks the class contract (or the override of it): face limit over the triangle
    budget, a texture size the class does not allow, a model without a price, a field without a source."""
    import providers

    try:
        contract = contracts.load_contract(name, override)
    except ValueError as error:
        return [str(error)]
    missing = [k for k in ("provider", "class", "operation", "model", "why") if not profile.get(k)]
    if missing:
        return [f"profile has no {', '.join(missing)}"]
    label, issues = contract["class"], []
    if set(profile) - KEYS:
        issues.append(f"unknown profile keys {sorted(set(profile) - KEYS)}; known: {sorted(KEYS)}")
    if profile["class"] != name:
        issues.append(f"profile is for class {profile['class']}, not {name}")
    limit = profile.get("face_limit", profile.get("target_polycount"))
    if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
        issues.append("profile has no face_limit or target_polycount")
    else:
        triangles = limit * 2 if profile.get("topology") == "quad" else limit  # a quad is two triangles
        if triangles > contract["max_triangles"]:
            issues.append(f"face limit {limit} ({triangles} triangles) is over the {label} budget of "
                          f"{contract['max_triangles']}")
    if profile.get("topology") not in TOPOLOGIES:
        issues.append(f"topology {profile.get('topology')!r} is not one of {list(TOPOLOGIES)}")
    if profile.get("texture_size") not in contract["texture_sizes"]:
        issues.append(f"texture size {profile.get('texture_size')} is not one of {contract['texture_sizes']} "
                      f"allowed for {label}")
    rules = profile.get("rules", [])
    for rule in rules:
        if (set(rule) != {"when", "model", "why"} or not isinstance(rule["when"], dict)
                or "http" not in str(rule["why"])):
            issues.append(f"rule {rule} needs exactly when (an object), model and why (citing a source)")
    if profile["provider"] not in providers.ADAPTERS:
        return issues + [f"unknown provider {profile['provider']!r}"]
    adapter = providers.get(profile["provider"])
    for model in {profile["model"], *(rule.get("model") for rule in rules)}:
        try:
            adapter.price(profile["operation"], model)
        except RuntimeError as error:  # ProviderError: no such price in common/prices.json
            issues.append(str(error))
    why = profile["why"] if isinstance(profile["why"], dict) else {}
    for key in sorted(set(profile) - {"provider", "class", "rules", "why"}):
        if "http" not in str(why.get(key, "")):
            issues.append(f"{key} has no source in why (a benchmark issue or provider doc URL)")
    return issues


def command(args, finish):
    """cli.py `profile`: PASS with the selected profile, FAIL with the reasons."""
    try:
        profile = load(args.provider, args.klass, args.override)
    except (OSError, ValueError) as error:
        return finish("profile", [str(error)], {"provider": args.provider, "class": args.klass}, args.report)
    issues = profile_issues(profile, args.klass, args.contract_override)
    facts = {} if args.parts is None else {"parts": args.parts}
    return finish("profile", issues, {"profile": select(profile, facts)}, args.report)


def add_parser(sub, finish):
    """The `profile` argparse command for cli.py."""
    pick = sub.add_parser("profile", help="the generation profile for a provider and asset class, checked")
    pick.add_argument("provider", help="meshy or tripo (the owner's provider)")
    pick.add_argument("klass", metavar="class", help="prop, weapon, character, building or environment")
    pick.add_argument("--parts", type=int, help="part count of the reference, for the profile's rules")
    pick.add_argument("--override", help="a game's JSON file replacing profile keys")
    pick.add_argument("--contract-override", help="a game's JSON file replacing class contract keys")
    pick.add_argument("--report", help="where to write the full report")
    pick.set_defaults(run=lambda args: command(args, finish))
