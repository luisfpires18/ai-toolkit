"""Price, allowance and budget checks for audio/plan.py. Never calls a provider, never buys credits, never relies on
overage: a plan that does not fit is refused, not stretched.

Order: price the operation from common/prices.json (unpriced: refuse); an API-billed price needs the owner's
authorization in billing.json (`api billing not authorized`); a subscription price needs the owner's allowance in
allowances.json and must fit it (common/usage.py); with an approved task or milestone budget, the spend recorded
since its approved date plus this call must fit the budget. Inside it no per-asset approval is asked.
"""
import math
import os

from common import economics, prices, usage


def estimate(provider, operation, job):
    """(price with "count" and "total", None), or (None, why it is unpriced)."""
    try:
        found = prices.price(provider, operation, job.get("model"), job.get("route"))
    except ValueError as error:
        return None, f"unpriced: {error}"
    route, seconds = job.get("route"), job.get("seconds")
    if found.get("route") and route and found["route"] != route:
        return None, f"unpriced: {provider} {job.get('model')} is priced for {found['route']}, not {route}"
    if found.get("per") == "character":
        if not job.get("prompt"):
            return None, f"unpriced: {operation} is priced per character; put the text to speak in prompt"
        count = len(job["prompt"])
    elif seconds is not None and found.get("per_second"):
        count, found = seconds, {**found, "cost": found["per_second"], "per": "second"}
    elif found.get("per") == "minute":
        if seconds is None:
            return None, f"unpriced: {operation} is priced per minute; set seconds in the job"
        count = seconds / 60
    else:
        count = 1
    total = found["cost"] * count
    return {**found, "count": count, "total": math.ceil(total) if found["unit"] == "credits" else round(total, 4)}, None


def spent(provider, budget, env=None):
    """This machine's ledger spend of the provider since the budget's approved date (actual, else estimated); only
    lines whose issue is the budget's ref when it names one."""
    return sum(economics.credits(entry) for entry in usage.entries(env)
               if entry["provider"] == provider and entry["time"][:10] >= budget["approved"]
               and (not budget.get("ref") or str(entry.get("issue")) == str(budget["ref"])))


def over_budget(provider, priced, budget, env=None):
    """The reason this call would pass the approved budget, or None."""
    used, total, unit, name = spent(provider, budget, env), priced["total"], priced["unit"], budget["from"]
    if unit == "usd":
        if not budget.get("usd"):
            return f"over budget: the {name} budget has no usd amount for an API-billed call of {total} usd"
        checks = [("usd", budget["usd"], used + total)]
    else:
        checks = [("credits", budget["credits"], used + total)] if budget.get("credits") else []
        if budget.get("eur"):
            rate = economics.eur_per_credit(provider, env)
            if rate is None:
                return f"over budget: the {name} budget is in eur and {provider} has {economics.NO_PLAN} (plans.json)"
            checks.append(("eur", budget["eur"], round((used + total) * rate, 2)))
        if not checks:
            return f"over budget: the {name} budget has no credits or eur amount for {total} credits"
    for key, limit, need in checks:
        if need > limit:
            return f"over budget: {name} budget {limit} {key}; spent {need} {key} with this call"
    return None


def refusal(provider, priced, budget=None, env=None):
    """The reason the plan must not go ahead, or None."""
    env = os.environ if env is None else env
    if priced.get("billing") == "api":
        if not prices.api_authorized(priced.get("route"), env):
            return (f"api billing not authorized: {priced.get('route')} bills per call; only the owner authorizes it in "
                    f"{prices.billing_path(env)}")
    else:
        if usage.allowances(env).get(provider) is None:
            return f"no {provider} allowance set: the owner writes the plan's credits to {usage.allowances_path(env)}"
        over = usage.refusal(provider, priced["total"], env)
        if over:
            return over
    return over_budget(provider, priced, budget, env) if budget else None
