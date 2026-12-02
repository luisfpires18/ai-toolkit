"""Per-operation prices from common/prices.json: {provider: {operation: {model: {credits | usd, source, checked, verified}}}}.
Stdlib only. verified false means the figure came from a benchmark, not the provider's price page. Operation names use
underscores ("text-to-3d" is read as "text_to_3d"); model None reads "default". Optional entry fields: per (character,
generation, minute, song; default one call), per_second (credits per second when a duration is set), billing
(subscription: plan credits; api: billed per call, needs the owner's authorization) and route (the licences.json route
the price belongs to). A model offered on two routes keeps its second route's price under "<model>@<route>", read
when that route is asked for. The "tiers" key holds subscription tiers and their allowances, not operations.

API billing is authorized only by the owner, in ${AI_TOOLKITS_STATE:-~/.ai-toolkits}/billing.json:
{"lyria/gemini-api": "YYYY-MM-DD"} (route: date the owner authorized it). Code never writes that file.
"""
import json
import re
from pathlib import Path

from common import usage

PATH = Path(__file__).with_name("prices.json")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


def price(provider, operation, model=None, route=None):
    """{"cost", "unit", "source", "checked", "verified", "per", "billing", "route", ...} of one operation; ValueError
    names what is unknown. unit is "credits" or "usd"."""
    table = json.loads(PATH.read_text(encoding="utf-8"))
    op, key = operation.replace("-", "_"), model or "default"
    try:
        ops = table[provider][op] if provider != "tiers" else {}
        found = ops.get(f"{key}@{route}") or ops[key]
        unit = "usd" if "usd" in found else "credits"
    except (KeyError, TypeError):
        raise ValueError(f"no price for {provider} {op} {key} in {PATH.name}") from None
    return {**found, "cost": found[unit], "unit": unit}


def tiers():
    """{provider: {tier: entry}} of subscription tiers (credits or price per month, commercial, overage)."""
    return json.loads(PATH.read_text(encoding="utf-8"))["tiers"]


def billing_path(env=None):
    return usage.state_dir(env) / "billing.json"


def api_authorized(route, env=None):
    """The date the owner authorized API billing on this route, or None. ValueError when billing.json is malformed."""
    path = billing_path(env)
    if not path.exists():
        return None
    try:
        found = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(found, dict):
            raise ValueError("expected an object of route: YYYY-MM-DD")
    except ValueError as error:
        raise ValueError(f"{path}: {error}") from None
    value = found.get(route)
    return value if isinstance(value, str) and DATE.fullmatch(value) else None
