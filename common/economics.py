"""Credit reconciliation and euro economics over the usage ledger. Stdlib only, no network.

Balance snapshots: ${state}/balances.jsonl, {time, provider, balance}, appended by snapshot(). The owner's plan prices:
${AI_TOOLKITS_STATE:-~/.ai-toolkits}/plans.json, {"meshy": {"plan": "Pro", "eur_per_month": 20, "credits_per_period":
1000, "expires": "2026-12-31"}}; only the owner edits that file, code never writes it. The period is the calendar month
(shortcut: a plan billed on another day of the month is not followed; revisit when the owner's plans need it).
"""
import json
import time

from . import usage

NO_PLAN = "no plan price set"


def plans(env=None):
    """{provider: plan dict} from the owner's file; {} when missing. ValueError when it is not that shape."""
    path = usage.state_dir(env) / "plans.json"
    if not path.exists():
        return {}
    try:
        found = json.loads(path.read_text(encoding="utf-8"))
        for name, plan in found.items():
            if not all(isinstance(plan.get(k), (int, float)) and plan[k] > 0 for k in ("eur_per_month", "credits_per_period")):
                raise ValueError(f"{name}: eur_per_month and credits_per_period must be positive numbers")
    except (ValueError, AttributeError) as error:
        raise ValueError(f"{path}: {error}") from None
    return found


def eur_per_credit(provider, env=None):
    plan = plans(env).get(provider)
    return plan["eur_per_month"] / plan["credits_per_period"] if plan else None


def snapshot(provider, balance, env=None):
    """Append the provider's account balance now; a non-number (no key, unreachable) is skipped."""
    if isinstance(balance, bool) or not isinstance(balance, (int, float)):
        return
    path = usage.state_dir(env) / "balances.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    row = {"time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "provider": provider, "balance": balance}
    with path.open("a", encoding="utf-8") as snaps:
        snaps.write(json.dumps(row) + "\n")


def credits(entry):
    return entry["actual"] if entry["actual"] is not None else entry["estimated"] or 0


def reconcile(env=None):
    """One window per pair of consecutive snapshots of a provider: drop, explained (ledger lines with start <= time <
    end, actual else estimated) and unexplained = drop - explained when positive. Balance gains are not windows of
    spend and are skipped."""
    path = usage.state_dir(env) / "balances.jsonl"
    snaps = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()] if path.exists() else []
    ledger, windows = usage.entries(env), []
    for name in sorted({s["provider"] for s in snaps}):
        mine = [s for s in snaps if s["provider"] == name]
        for a, b in zip(mine, mine[1:]):
            drop = a["balance"] - b["balance"]
            if drop <= 0:
                continue
            explained = sum(credits(e) for e in ledger if e["provider"] == name and a["time"] <= e["time"] < b["time"])
            windows.append({"provider": name, "start": a["time"], "end": b["time"], "drop": drop,
                            "explained": explained, "unexplained": max(drop - explained, 0)})
    return windows


def reconcile_report(env=None):
    """(issues, windows): one issue per window with unexplained credits."""
    windows = reconcile(env)
    return [f"{w['provider']}: {w['unexplained']} credits unexplained between {w['start']} and {w['end']} "
            f"(balance fell {w['drop']}, ledger explains {w['explained']})" for w in windows if w["unexplained"]], windows


def economics(env=None, month=None):
    """Printable lines per provider with ledger lines: credits per operation, EUR per credit, EUR spent this period and
    EUR per accepted asset (all spend of the provider over its accepted lines). Without a plan: "no plan price set"."""
    month = month or time.strftime("%Y-%m", time.gmtime())
    ledger, out = usage.entries(env), []
    for name in usage.PROVIDERS:
        mine = [e for e in ledger if e["provider"] == name]
        if not mine:
            continue
        ops = {}
        for e in mine:
            ops[e.get("operation") or "unknown"] = ops.get(e.get("operation") or "unknown", 0) + credits(e)
        accepted = [e for e in mine if e.get("accepted")]
        spent = sum(credits(e) for e in mine)
        text = f"{name}: spend per operation " + ", ".join(f"{op} {n}" for op, n in sorted(ops.items()))
        rate = eur_per_credit(name, env)
        if rate is None:
            text += f" | {NO_PLAN} | accepted assets {len(accepted)}"
        else:
            period = sum(credits(e) for e in mine if e["time"].startswith(month))
            per = f"{spent * rate / len(accepted):.2f} EUR" if accepted else "no accepted asset yet"
            text += (f" | {rate:.4f} EUR per credit | {period * rate:.2f} EUR spent this period | "
                     f"{per} per accepted asset ({len(accepted)} accepted)")
        out.append(text)
    return out
