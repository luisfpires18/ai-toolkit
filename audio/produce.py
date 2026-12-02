"""cli.py `produce <job.json>`: one audio job through plan, generate, import, process, validate and provenance.

Stages, in order (report["stages"], each {name, status PASS|FAIL|SKIP|WAIT, notes, issues, data}): plan, generate,
import, process, validate, provenance. The job is plan's job (audio/plan.py). Plan runs first and calls nothing:
without an approved task or milestone budget, or on a handoff route, produce stops there, prints `WAIT: <reason>`
and exits 0 with no provider call. Inside an approved budget generate makes the one call and imports the file into
--dest with its provenance record (generate.py re-checks the plan). A job with "input" (a file made elsewhere, e.g.
after a Lyria Gemini-app handoff) skips plan and generate, so it needs no budget, and imports that file instead.
Then process makes the game file in the job's out folder with the category's profile ("loop": true gives music
music_loop and ambience the ambience profile with the loop seam), validate checks it against that profile, and
provenance checks every audio file in --dest. The report is <out>/report.json. Never falls back to another provider.

  "input": {"file": path relative to the job, "source", "licence", "route"?: a common/licences.json route}
"""
import json
from pathlib import Path

from audio import elevenlabs, generate, measure, plan, process, provenance

STAGES = ("plan", "generate", "import", "process", "validate", "provenance")
INPUT = {"file", "source", "licence", "route"}
LOOPS = {"music": "music_loop", "ambience": "ambience"}  # the categories that loop, and the profile name they use


def profile(job):
    """(profile name, profile) for the job's category and loop flag; ValueError for a loop on sfx or voice."""
    category = job["category"]
    if not job.get("loop"):
        return category, measure.profiles()[category]
    if category not in LOOPS:
        raise ValueError(f"loop is for music or ambience, not {category}")
    return LOOPS[category], elevenlabs.loop_profile() if category == "ambience" else measure.profiles()["music_loop"]


def made_elsewhere(job):
    """The job's checked "input" with its file made absolute, or None; ValueError on a bad input."""
    found = job.get("input")
    if found is None:
        return None
    if not isinstance(found, dict) or set(found) - INPUT or not all(found.get(k) for k in ("file", "source",
                                                                                           "licence")):
        raise ValueError(f"job input needs file, source and licence, using only {sorted(INPUT)}")
    return {**found, "file": job["dir"] / found["file"]}


def row(stage, issues=(), status=None, notes=(), data=None):
    """One stage row of the report."""
    return {"name": stage, "status": status or ("FAIL" if issues else "PASS"), "notes": list(notes),
            "issues": list(issues), "data": data or {}}


def produce(job_path, dest, registry):
    """Run the job; returns the report (also written to <out>/report.json). ValueError on a bad job file."""
    job = plan.load_job(job_path)
    name, settings = profile(job)
    found, stages, dest = made_elsewhere(job), [], Path(dest)
    if found:
        note = "the job has input: no provider call, no spend"
        stages += [row("plan", status="SKIP", notes=[note]), row("generate", status="SKIP", notes=[note])]
    else:
        issues, ready, wait = plan.plan(job_path)
        stages.append(row("plan", issues, "WAIT" if wait and not issues else None, [wait] if wait else [], ready))
        if issues or wait:
            return _report(job, stages, wait)
    missing = measure.missing_tools()  # before any call or copy: nothing is made that cannot be processed
    if missing:
        stages.append(row("process", [f"{' and '.join(missing)} not on PATH: install FFmpeg; nothing made"]))
        return _report(job, stages)
    if found:
        details = {"tool": "audio/cli.py produce", "category": job["category"]}
        issues, made = provenance.import_audio(found["file"], found["source"], found["licence"], dest, registry,
                                               details, route=found.get("route"))
        made = {**(made or {"input": str(found["file"])}), "file": str(dest / found["file"].name)}  # not the bare name
        stages.append(row("import", issues, data=made))
    else:
        issues, made = generate.generate(ready["plan"], dest, registry)
        stages.append(row("generate", issues, data=made))
        if not issues:
            stages.append(row("import", notes=["generate imported the file with its provenance record"],
                              data={"file": made["file"], "provenance": made.get("provenance")}))
    if issues:
        return _report(job, stages)
    if made.get("loop"):  # ElevenLabs ambience: generate already cut and checked the loop
        issues, result, notes = [], made["loop"], ["generate cut the loop"]
    else:
        try:
            issues, result = process.process(made["file"], name, settings, job["out"])
        except RuntimeError as error:  # FFmpeg failed: the imported file and its record stay
            issues, result = [str(error)], {}
        notes = []
    stages.append(row("process", issues, notes=notes, data={"profile": name, **result}))
    output = result.get("output")
    if not output or not Path(output).is_file():  # nothing to validate: a refusal or an FFmpeg failure
        return _report(job, stages)
    issues, facts = measure.check(output, settings)
    stages.append(row("validate", issues, data={"file": str(output), "profile": name, "facts": facts}))
    stages.append(row("provenance", provenance.check(dest), data={"folder": str(dest)}))
    return _report(job, stages)


def _report(job, stages, wait=None):
    issues = [f"{s['name']}: {i}" for s in stages for i in s["issues"]]
    status = "FAIL" if issues else "WAIT" if wait else "PASS"
    data = {s["name"]: s["data"] for s in stages}
    evidence = {"plan": data.get("plan", {}).get("plan"), "file": data.get("import", {}).get("file"),
                "provenance": data.get("import", {}).get("provenance"),
                "output": data.get("validate", {}).get("file"), "manifest": data.get("process", {}).get("manifest")}
    report = {"command": "produce", "passed": not issues, "issues": issues, "status": status, "wait": wait,
              "name": job["name"], "category": job["category"], "stages": stages,
              "evidence": {k: v for k, v in evidence.items() if v}}
    out = Path(job["out"])
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.json").write_text(json.dumps(report, indent=2, default=str) + "\n", encoding="utf-8")
    return report


def command(args, finish):
    """cli.py `produce`: PASS, `WAIT: <reason>` (exit 0, no call) or FAIL with the first issue."""
    try:
        report = produce(args.job, args.dest, args.registry)
    except ValueError as error:  # a bad job, or one changed into a bad one between plan and generate
        return finish("produce", [str(error)], {"job": args.job}, args.report)
    out = Path(plan.load_job(args.job)["out"]) / "report.json"
    if report["status"] == "WAIT":
        if args.report:
            Path(args.report).write_text(out.read_text(encoding="utf-8"), encoding="utf-8")
        print(f"WAIT: {report['wait']}")
        return 0
    data = {k: v for k, v in json.loads(out.read_text(encoding="utf-8")).items()
            if k not in ("command", "passed", "issues")}
    return finish("produce", report["issues"], data, args.report or out)


def add_parser(sub, finish):
    """The `produce` argparse command for cli.py."""
    cmd = sub.add_parser("produce", help="run one audio job through plan, generate, import, process, validate and "
                         "provenance")
    cmd.add_argument("job", help="job.json (see audio/API.md)")
    cmd.add_argument("--dest", default="audio", help="the game's audio folder (default audio)")
    cmd.add_argument("--registry", default="assets.md", help="the game's assets.md (default ./assets.md)")
    cmd.add_argument("--report", help="where to write the full report (default <out>/report.json)")
    cmd.set_defaults(run=lambda args: command(args, finish))
    return cmd
