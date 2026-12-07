"""Provider usage ledger shared by the toolkits. Stdlib only, no network.

The ledger is ${AI_TOOLKITS_STATE:-~/.ai-toolkits}/usage.jsonl, one JSON line per paid call:
  id, time (UTC ISO), provider, task_id, units, unit, estimated, actual (null until known), repo, issue
Optional, absent on older lines: operation, category (audio: music, sfx, voice, ambience), balance_before,
balance_after, accepted (true once the owner took the asset).
Local figures know only this machine ("this machine"); a provider's own balance is "account". Allowances come from
${AI_TOOLKITS_ALLOWANCES:-<state>/allowances.json}, {"meshy": 500, ...}; only the owner edits that file, code never does.
"""
import json
import os
import time
import uuid
from pathlib import Path

PROVIDERS = ("meshy", "tripo", "google", "elevenlabs")
NO_API = "no API: check the provider's page"
# Unit and note per provider; per-operation credits live in prices.json (prices.py). Old flat cost of one call in `unit`, where it was read and when. checked None = never verified.
PRICES = {
    "meshy": {"cost": 30, "unit": "credits", "note": "text to 3D: preview 20 + refine 10",
              "source": "https://docs.meshy.ai/en/api/pricing", "checked": "2026-10-12"},
    "tripo": {"cost": 1, "unit": "credits", "note": "placeholder, not a verified price", "placeholder": True,
              "source": "https://platform.tripo3d.ai/docs/billing", "checked": None},
    "elevenlabs": {"cost": 1, "unit": "credits", "note": "1 credit per character of text on the website",
                   "source": "https://elevenlabs.io/pricing", "checked": "2026-12-02"},
    "lyria": {"cost": None, "unit": "usd", "note": "API billed per song or clip; per-model prices in prices.json",
              "source": "https://cloud.google.com/vertex-ai/generative-ai/pricing", "checked": "2026-12-02"},
    "google": {"cost": None, "unit": "requests", "note": "AI Pro through agy has no usage API",
               "source": "https://one.google.com/about/google-ai-plans/", "checked": None},
}


def state_dir(env=None):
    env = os.environ if env is None else env
    return Path(env.get("AI_TOOLKITS_STATE") or Path.home() / ".ai-toolkits")


def ledger_path(env=None):
    return state_dir(env) / "usage.jsonl"


def allowances_path(env=None):
    env = os.environ if env is None else env
    return Path(env.get("AI_TOOLKITS_ALLOWANCES") or state_dir(env) / "allowances.json")


def price(provider):
    """The PRICES entry for a provider."""
    return PRICES[provider]


def allowances(env=None):
    """{provider: number} from the owner's file; {} when the file is missing. ValueError when it is not that shape."""
    path = allowances_path(env)
    if not path.exists():
        return {}
    try:
        found = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(found, dict) or not all(isinstance(v, (int, float)) and not isinstance(v, bool)
                                                  for v in found.values()):
            raise ValueError("expected an object of provider: number")
    except ValueError as error:
        raise ValueError(f"{path}: {error}") from None
    return found


def entries(env=None):
    """Every ledger line as a dict, oldest first; [] when there is no ledger."""
    path = ledger_path(env)
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    return [json.loads(line) for line in lines if line.strip()]


def log_call(provider, units, estimated, task_id=None, repo=None, issue=None, env=None, operation=None,
             balance_before=None, category=None):
    """Append one line before a paid call is made; returns its id for settle()."""
    env = os.environ if env is None else env
    entry = {"id": uuid.uuid4().hex, "time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
             "provider": provider, "task_id": task_id, "units": units, "unit": PRICES[provider]["unit"],
             "estimated": estimated, "actual": None, "repo": repo or Path.cwd().name,
             "issue": issue or env.get("AI_TOOLKITS_ISSUE"), "operation": operation,
             "balance_before": balance_before}
    if category:
        entry["category"] = category
    path = ledger_path(env)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as ledger:
        ledger.write(json.dumps(entry) + "\n")
    event(f"{provider} is running {operation or 'a paid call'}: about {estimated} {entry['unit']}")
    return entry["id"]


def event(text):
    """One progress line for the ai-workflow runner. It creates runner-events.log in the git folder of the repository
    it works while an agent runs and prints what lands there; with no such file this does nothing."""
    here = Path.cwd()
    for folder in (here, *here.parents):
        git = folder / ".git"
        if git.is_file():  # a worktree: .git is a file naming the real folder
            git = folder / git.read_text(encoding="utf-8").partition("gitdir: ")[2].strip()
        log = git / "runner-events.log"
        if log.is_file():
            with log.open("a", encoding="utf-8") as lines:
                lines.write(text + "\n")
            return


def settle(entry_id, actual=None, task_id=None, env=None, balance_after=None):
    """Fill actual, task_id and balance_after of one line once known; estimated is never touched.
    shortcut: rewrites the whole file, so two writers racing on one settle can lose a line; use a lock if that happens."""
    path = ledger_path(env)
    found = entries(env)
    for entry in found:
        if entry["id"] == entry_id:
            entry["actual"] = actual if actual is not None else entry["actual"]
            entry["task_id"] = task_id or entry["task_id"]
            entry["balance_after"] = balance_after if balance_after is not None else entry.get("balance_after")
    path.write_text("".join(json.dumps(e) + "\n" for e in found), encoding="utf-8")
    for entry in found:
        if entry["id"] == entry_id:
            cost = entry["actual"] if entry["actual"] is not None else f"about {entry['estimated']}"
            left = "" if entry["balance_after"] is None else f", {entry['balance_after']} left"
            event(f"{entry['provider']} done: cost {cost} {entry['unit']}{left}")


def accept(provider, task_id, env=None):
    """Mark the ledger line of this provider and task id accepted; False when there is none."""
    found = entries(env)
    hit = [e for e in found if e["provider"] == provider and e["task_id"] == task_id and task_id]
    for entry in hit:
        entry["accepted"] = True
    ledger_path(env).write_text("".join(json.dumps(e) + "\n" for e in found), encoding="utf-8")
    return bool(hit)


def totals(env=None):
    """{provider: {"estimated": n, "actual": n}} summed over the ledger (all time, this machine only)."""
    found = {}
    for entry in entries(env):
        row = found.setdefault(entry["provider"], {"estimated": 0, "actual": 0})
        row["estimated"] += entry["estimated"] or 0
        row["actual"] += entry["actual"] or 0
    return found


def breakdown(names, env=None):
    """One printable line per provider, category and operation of the named providers, estimated and actual kept
    apart (this machine). actual sums only settled lines; `n unsettled` counts lines with no actual yet."""
    rows = {}
    for entry in entries(env):
        if entry["provider"] in names:
            key = (entry["provider"], entry.get("category") or "-", entry.get("operation") or "-")
            row = rows.setdefault(key, {"unit": entry["unit"], "estimated": 0, "actual": 0, "unsettled": 0})
            row["estimated"] += entry["estimated"] or 0
            row["actual"] += entry["actual"] or 0
            row["unsettled"] += entry["actual"] is None
    return [f"{p} {c} {o}: estimated {r['estimated']} {r['unit']} | actual {r['actual']} {r['unit']}"
            + (f" ({r['unsettled']} unsettled)" if r["unsettled"] else "") + " (this machine)"
            for (p, c, o), r in sorted(rows.items())] or [f"no {', '.join(names)} spend in the ledger (this machine)"]


def refusal(provider, cost, env=None):
    """A reason string when one more call of `cost` would pass the provider's allowance, else None."""
    limit = allowances(env).get(provider)
    spent = totals(env).get(provider, {}).get("estimated", 0)
    if limit is not None and spent + cost > limit:
        return f"{provider} allowance {limit} {PRICES[provider]['unit']}: this machine's estimated {spent} + {cost} would pass it"
    return None


def report(balances=None, env=None):
    """(issues, rows). balances: {provider: text or number}, the provider's own account figure. One row per provider
    with allowance, estimated and actual (this machine), balance (account). FAIL issue when estimated passes allowance."""
    limits, spent, issues, rows = allowances(env), totals(env), [], []
    for name in PROVIDERS:
        unit, got = PRICES[name]["unit"], spent.get(name, {"estimated": 0, "actual": 0})
        limit = limits.get(name)
        if limit is not None and got["estimated"] > limit:
            issues.append(f"{name}: this machine's estimated {got['estimated']} {unit} passes the allowance {limit}")
        balance = (balances or {}).get(name, NO_API if name == "google" else "not checked")
        rows.append({"provider": name, "unit": unit, "allowance": limit, "estimated": got["estimated"],
                     "actual": got["actual"], "balance": balance, "placeholder": bool(PRICES[name].get("placeholder"))})
    return issues, rows


def lines(rows):
    """One printable line per provider, every figure labelled for what it is."""
    out = []
    for r in rows:
        allowance = f"{r['allowance']} {r['unit']}" if r["allowance"] is not None else "no allowance set"
        guess = " (placeholder price)" if r["placeholder"] else ""
        bal = f"{r['balance']} {r['unit']} (account)" if isinstance(r["balance"], (int, float)) else r["balance"]
        out.append(f"{r['provider']}: allowance {allowance} | estimated {r['estimated']}{guess} (this machine) | "
                   f"actual {r['actual']} (this machine) | balance {bal}")
    return out
