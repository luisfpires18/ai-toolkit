"""cli.py `plan <job.json>`: one generation call plan for the provider the owner chose for the job's category.

Never calls a provider. Order: read the job, resolve `audio_provider` for its category (Issue > Milestone >
.ai/PROJECT.md, common/providers.py; no default, no fallback), check the provider has that category's operation,
check the commercial licence (common/licences.py), price the call and check billing, allowance and budget
(audio/spend.py), then write <out>/plan.json. Inside an approved task (Issue) or milestone budget the plan is ready
(PASS); without one it prints `WAIT: ...` and exits 0. A missing provider, an unknown operation, a licence refusal, an
unpriced operation, unauthorized API billing (`api billing not authorized`), or a call over the allowance or budget
FAILs with no plan.json. An app-only route (lyria/gemini-app, audio/lyria.json) is not priced: its plan.json has status
HANDOFF and `WAIT: handoff: ...` names the manual steps and the `import` that follows.

Job JSON (paths relative to the job file):
  {"name", "category": music|sfx|voice|ambience, "prompt"?: text (spoken text for voice), "model"?, "seconds"?: N,
   "route"?: a common/licences.json route, "voice"?: {"id", "settings"?} (voice), "loop"?: true (ambience, music),
   "issue"?: {"audio_provider"?: name | {category: name}, "budget"?: BUDGET},
   "milestone"?: {"audio_provider"?: ..., "budget"?: BUDGET}, "out"?: folder (default <job dir>/<name>),
   "input"?: a file made elsewhere, used by `produce` only}
  BUDGET: {"approved": "YYYY-MM-DD", "credits"?: N, "eur"?: N, "usd"?: N, "ref"?: issue}, approved by the owner on
  the task or milestone; spend counts ledger lines since the approved date (only issue == ref when ref is set).
"""
import json
import re
from pathlib import Path

from audio import lyria, spend
from common import licences, providers

KEY = "audio_provider"
CATEGORIES = ("music", "sfx", "voice", "ambience")
OPERATIONS = {"elevenlabs": {"sfx": "sound_effects", "ambience": "sound_effects", "voice": "text_to_speech",
                             "music": "music"},
              "lyria": {"music": "music"}}
KEYS = {"name", "category", "prompt", "model", "seconds", "route", "voice", "loop", "issue", "milestone", "out",
        "input"}  # input: a file made elsewhere, for `produce` (audio/produce.py); plan ignores it
LAYER_KEYS = {KEY, "budget"}
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


def load_job(path):
    """The job as a dict with dir and out made absolute; ValueError on a bad job."""
    path = Path(path).resolve()
    try:
        job = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ValueError(f"cannot read job {path}: {error}") from None
    if not isinstance(job, dict) or set(job) - KEYS:
        raise ValueError(f"job {path.name} must be an object using only {sorted(KEYS)}")
    if not job.get("name") or job.get("category") not in CATEGORIES:
        raise ValueError(f"job {path.name} needs a name and a category: one of {', '.join(CATEGORIES)}")
    seconds = job.get("seconds")
    if seconds is not None and (isinstance(seconds, bool) or not isinstance(seconds, (int, float)) or seconds <= 0):
        raise ValueError(f"job {path.name} seconds must be a number above 0")
    for layer in ("issue", "milestone"):
        value = job.get(layer) or {}
        if not isinstance(value, dict) or set(value) - LAYER_KEYS:
            raise ValueError(f"job {layer} must be an object using only {sorted(LAYER_KEYS)}")
        job[layer] = value
    job["dir"] = path.parent
    job["out"] = path.parent / job.get("out", job["name"])
    return job


def approved(value):
    """True for an owner-approved budget: an approved YYYY-MM-DD date and a positive credits, eur or usd amount."""
    return (isinstance(value, dict) and bool(DATE.fullmatch(str(value.get("approved", ""))))
            and any(isinstance(value.get(k), (int, float)) and not isinstance(value.get(k), bool) and value[k] > 0
                    for k in ("credits", "eur", "usd")))


def budget(job):
    """{"from": issue|milestone, ...budget} of the approved budget that governs the job (the task's wins); None."""
    for layer in ("issue", "milestone"):
        if approved(job[layer].get("budget")):
            return {"from": layer, **job[layer]["budget"]}
    return None


WAIT = ("no approved task or milestone budget: the owner states one (approved date and credits, eur or usd) on the "
        "issue or milestone, then run plan again")


def plan(job_path):
    """(issues, report, wait reason or None); writes <out>/plan.json unless there are issues."""
    job = load_job(job_path)
    (job["out"] / "plan.json").unlink(missing_ok=True)  # a FAIL must not leave an older plan to act on
    category = job["category"]
    try:
        provider, where = providers.resolve(KEY, category, CATEGORIES, job["issue"].get(KEY),
                                            job["milestone"].get(KEY), job["dir"])
    except ValueError as error:
        return [str(error)], {"category": category}, None
    base = {"category": category, "provider": provider, "provider_from": where}
    operation = OPERATIONS.get(provider, {}).get(category)
    if operation is None:
        known = ", ".join(f"{p} ({', '.join(ops)})" for p, ops in OPERATIONS.items())
        return [f"{provider} has no {category} operation: providers are {known}"], base, None
    try:
        verdict, refused = licences.check(provider, job["dir"], job.get("route"))
    except ValueError as error:
        return [str(error)], base, None
    if refused:
        return [refused], {**base, "licence": verdict}, None
    manual, found = lyria.handoff(provider, verdict["route"]), budget(job)
    cost, unpriced = (None, None) if manual else spend.estimate(provider, operation, {**job, "route": verdict["route"]})
    refused = None if manual else unpriced or spend.refusal(provider, cost, found)
    if refused:
        return [refused], {**base, "estimate": cost, "budget": found}, None
    wait = manual or (None if found else WAIT)
    result = {"name": job["name"], "job": str(Path(job_path).resolve()), **base, "route": verdict["route"],
              "model": job.get("model"), "operation": operation, "prompt": job.get("prompt"), "estimate": cost,
              "budget": found, "licence": licences.kept(verdict), "wait": wait,
              "status": "HANDOFF" if manual else "WAIT" if wait else "READY"}
    out = Path(job["out"])
    out.mkdir(parents=True, exist_ok=True)
    (out / "plan.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return [], {**result, "plan": str(out / "plan.json")}, wait


def command(args, finish, write_report):
    """cli.py `plan`: PASS (plan ready), `WAIT: <reason>` (exit 0, plan.json written) or FAIL with no plan.json."""
    try:
        issues, report, wait = plan(args.job)
    except ValueError as error:
        return finish("plan", [str(error)], {"job": args.job}, args.report)
    if wait:
        write_report("plan", {"command": "plan", "passed": True, "issues": [], **report}, args.report)
        print(f"WAIT: {wait}")
        return 0
    return finish("plan", issues, report, args.report)


def add_parser(sub, finish, write_report):
    """The `plan` argparse command for cli.py."""
    cmd = sub.add_parser("plan", help="write plan.json for one audio job with the owner's provider for its category")
    cmd.add_argument("job", help="job.json (see audio/API.md)")
    cmd.add_argument("--report", help="where to write the full report")
    cmd.set_defaults(run=lambda args: command(args, finish, write_report))
    return cmd
