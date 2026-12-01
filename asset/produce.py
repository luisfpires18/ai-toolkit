"""cli.py `produce <job.json>`: one asset through the whole pipeline, for whichever provider the owner chose.

Stages, in order (report["stages"], each {name, provider_specific, status PASS|FAIL|SKIP|WAIT, notes, issues, data}):
reference, plan, record, correct, normalize, uv_bake, palette, lod, rig, animation, export, contract, evidence.
Only plan, record and correct (PROVIDER_STAGES) depend on the provider; switching it changes nothing else.
Without an `input` the run stops after plan: it writes <out>/plan.json (the adapter's mcp/rest call) and prints
`WAIT: ...` with exit 0; the agent makes the call, adds the result as `input` and runs produce again. The contract
is checked on the exported manifest, so it runs after export. Never falls back to another provider.

Job JSON (paths relative to the job file):
  {"name", "class", "reference": reference.json, "provider"?: meshy|tripo|polyhaven (else ASSET_PROVIDER,
   .ai/PROJECT.md), "prompt"?, "asset_id"?: a Poly Haven model id for the plan,
   "overrides"?: {"profile", "recipe", "contract"} (a game's override files),
   "input"?: a recorded result for Provider.record ({"file" | "model_url", "task_id", "model", ...}, or
             {"result": result.json}), "out"?: folder (default <job dir>/<name>)}

The module top is stdlib only: cli.py imports it in system Python to build its parser; produce() needs Blender.
"""
import json
import os
from pathlib import Path

PROVIDER_STAGES = ("plan", "record", "correct")
STAGES = ("reference", "plan", "record", "correct", "normalize", "uv_bake", "palette", "lod", "rig", "animation",
          "export", "contract", "evidence")
STOPPERS = ("reference", "plan", "record", "correct")  # a failure here leaves nothing worth processing
KEYS = {"name", "class", "reference", "provider", "prompt", "overrides", "input", "out", "asset_id"}
OVERRIDES = {"profile", "recipe", "contract"}


def load_job(path):
    """The job file as a dict with every path made absolute; ValueError on a bad job."""
    path = Path(path).resolve()
    try:
        job = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ValueError(f"cannot read job {path}: {error}")
    if not isinstance(job, dict) or set(job) - KEYS:
        raise ValueError(f"job {path.name} must be an object using only {sorted(KEYS)}")
    missing = [k for k in ("name", "class", "reference") if not job.get(k)]
    if missing:
        raise ValueError(f"job {path.name} has no {', '.join(missing)}")
    overrides = job.get("overrides") or {}
    if not isinstance(overrides, dict) or set(overrides) - OVERRIDES:
        raise ValueError(f"job overrides must be an object using only {sorted(OVERRIDES)}")
    here = path.parent
    job["dir"] = here
    job["reference"] = here / job["reference"]
    job["overrides"] = {k: str(here / v) for k, v in overrides.items()}
    job["out"] = here / job.get("out", job["name"])
    found = job.get("input")
    if found is not None:
        if not isinstance(found, dict):
            raise ValueError("job input must be a recorded result object")
        if isinstance(found.get("result"), str):
            found = {**json.loads((here / found["result"]).read_text(encoding="utf-8")),
                     **{k: v for k, v in found.items() if k != "result"}}
        if found.get("file"):
            found["file"] = str(here / found["file"])
        job["input"] = found
    return job


class Run:
    """The stage rows of one run and the state the stages hand on (obj, arm, lods, albedo, ...)."""

    def __init__(self, job):
        self.job, self.stages, self.evidence = job, [], {}
        self.obj = self.arm = self.albedo = self.manifest = None
        self.lods, self.metrics = [], {}

    def stage(self, name, issues=(), status=None, notes=(), **data):
        row = {"name": name, "provider_specific": name in PROVIDER_STAGES,
               "status": status or ("FAIL" if issues else "PASS"), "notes": list(notes), "issues": list(issues),
               "data": data}
        self.stages.append(row)
        return row

    def skip(self, name, note):
        return self.stage(name, status="SKIP", notes=[note])


def produce(job_path, env=None):
    """Run the job; returns the report (also written to <out>/report.json). ValueError on a bad job file."""
    from asset import produce_stages as stages, providers  # cli.py imports this file as top-level `produce`
    from common import licences
    env = os.environ if env is None else env
    job = load_job(job_path)
    run = Run(job)
    try:
        name, where = providers.resolve(job.get("provider"), env, job["dir"])
    except ValueError as error:
        return _report(run, None, None, [str(error)])
    refused = licences.check(name, job["dir"])[1]  # before any stage: no plan.json, no copy
    if refused:
        return _report(run, name, where, [refused])
    run.provider, run.adapter = name, providers.get(name, env)
    for stage in STAGES:
        if stage == "evidence" and run.obj is None:
            run.skip(stage, "no model: nothing to render or measure")
            continue
        try:
            row = getattr(stages, stage)(run)
        except (OSError, ValueError, RuntimeError, KeyError) as error:  # ProviderError is a RuntimeError
            row = run.stage(stage, [f"{type(error).__name__}: {error}"])
        if row["status"] == "WAIT" or (row["status"] == "FAIL" and stage in STOPPERS):
            break
    return _report(run, name, where, [])


def _report(run, provider, where, issues):
    issues = issues + [f"{s['name']}: {i}" for s in run.stages for i in s["issues"]]
    waiting = any(s["status"] == "WAIT" for s in run.stages)
    status = "FAIL" if issues else "WAIT" if waiting else "PASS"
    out = Path(run.job["out"])
    report = {"command": "produce", "passed": not issues, "issues": issues, "status": status,
              "name": run.job["name"], "class": run.job["class"], "provider": provider, "provider_from": where,
              "provider_stages": list(PROVIDER_STAGES), "stages": run.stages,
              "evidence": {k: str(v) for k, v in run.evidence.items()}}
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def command(args, finish):
    """cli.py `produce`: PASS, `WAIT: <next step>` (exit 0, plan.json written) or FAIL with the first issue."""
    try:
        report = produce(args.job)
    except ValueError as error:
        return finish("produce", [str(error)], {"job": args.job}, args.report)
    if report["status"] == "WAIT":
        plan = report["evidence"].get("plan")
        print(f"WAIT: make the provider call in {plan}, then add its result as the job's input and run produce again")
        if args.report:
            Path(args.report).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        return 0
    data = {k: v for k, v in report.items() if k not in ("command", "passed", "issues")}
    return finish("produce", report["issues"], data, args.report or Path(load_job(args.job)["out"]) / "report.json")


def add_parser(sub, finish):
    """The `produce` argparse command for cli.py."""
    run = sub.add_parser("produce", help="run one asset job through reference, provider, processing, contract, "
                         "export and evidence")
    run.add_argument("job", help="job.json (see asset/API.md)")
    run.add_argument("--report", help="where to write the full report (default <out>/report.json)")
    run.set_defaults(run=lambda args: command(args, finish))
