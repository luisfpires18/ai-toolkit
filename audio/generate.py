"""cli.py `generate <plan.json>`: run the one provider call a plan describes, then import the result.

Never trusts the saved plan: it runs plan.plan() again on the plan's job, so the provider, the commercial licence,
API billing, the allowance and the approved budget are checked against today's ledger. Only a READY plan calls a
provider; a WAIT, HANDOFF or FAIL plan calls nothing. Each provider has its own adapter module; there is no default
provider and no fallback.
"""
import json
from pathlib import Path

from audio import elevenlabs, lyria, plan

ADAPTERS = {"elevenlabs": elevenlabs.generate, "lyria": lyria.generate}


def generate(plan_path, dest, registry):
    """(issues, report) of one generation."""
    try:
        saved = json.loads(Path(plan_path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        return [f"cannot read plan {plan_path}: {error}"], {}
    if not isinstance(saved, dict) or not saved.get("job"):
        return [f"{plan_path} names no job: run `plan <job.json>` again"], {}
    issues, ready, wait = plan.plan(saved["job"])
    if issues:
        return issues, ready
    if wait:
        return [f"not ready, nothing generated: {wait}"], ready
    adapter = ADAPTERS.get(ready["provider"])
    if adapter is None:
        return [f"generate has no {ready['provider']} adapter: providers are {', '.join(ADAPTERS)}"], ready
    issues, report = adapter(plan.load_job(saved["job"]), ready, dest, registry)
    return issues, {"plan": ready["plan"], "category": ready["category"], **report}


def add_parser(sub, finish):
    """The `generate` argparse command for cli.py."""
    cmd = sub.add_parser("generate", help="make the audio a READY plan.json describes and import it with provenance")
    cmd.add_argument("plan", help="plan.json written by `plan`")
    cmd.add_argument("--dest", default="audio", help="the game's audio folder (default audio)")
    cmd.add_argument("--registry", default="assets.md", help="the game's assets.md (default ./assets.md)")
    cmd.add_argument("--report", help="where to write the full report")

    def run(args):
        try:
            issues, report = generate(args.plan, args.dest, args.registry)
        except ValueError as error:  # a job changed into a bad one since plan ran
            issues, report = [str(error)], {}
        return finish("generate", issues, report or {"plan": args.plan}, args.report)
    cmd.set_defaults(run=run)
    return cmd
