"""Import the toolkit's output into real Unity, Unreal and Godot editors, headless, and compare with Blender.

Run with a system Python 3 from the repository root (not inside Blender; engines do not run in CI):

  python asset/engines/smoke.py [--engines unity unreal godot] [--keep]

1. Blender builds the fixtures (engines/export_fixtures.py): the orientation marker, the hammer with its LODs, the
   panel with its baked maps, the lamp rig, the contract humanoid with its walk clip, the Godot sprite atlas, and
   expected.json.
2. Each engine found (UNITY_BIN, UNREAL_BIN, GODOT_BIN, else the paths below) gets a throwaway fixture project under
   asset/out/engines/<engine>/ (gitignored): Unity with URP added from the editor's built-in package, a
   minimal Unreal project with the Python plugin, a Godot project. The engine imports the fixtures and its script
   writes what it imported. Playback: Unity reimports the humanoid as a Humanoid avatar and reports each clip's
   length; Godot plays each clip in its AnimationPlayer for its length, reports the final bone positions, and loads
   the SpriteFrames .tres. Unreal playback is not checked.
3. compare.py checks each report against expected.json. report.json holds every row; an engine that is not found
   is "not run", never a pass. Exits 1 unless every engine asked for ran and passed.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = ROOT / "asset" / "out" / "engines"
sys.path.insert(0, str(HERE))

import compare  # noqa: E402

DEFAULTS = {
    "blender": [r"D:\Apps\Blender 5.2\blender.exe", "blender"],
    "unity": [r"D:\Unity\Editor\Editor\Unity.exe", r"C:\Program Files\Unity\Editor\Unity.exe"],
    "unreal": [r"D:\Apps\Epic Games\UE_5.8\Engine\Binaries\Win64\UnrealEditor-Cmd.exe"],
    "godot": [r"C:\Workspace\Godot\Godot_v4.7.1-stable_win64_console.exe",
              r"D:\Workspace\godot\Godot_v4.7.2-stable_win64.exe\Godot_v4.7.2-stable_win64_console.exe", "godot"],
}
TIMEOUT = 1800


def find(name):
    for candidate in [os.environ.get(f"{name.upper()}_BIN"), *DEFAULTS[name]]:
        if candidate and (Path(candidate).exists() or shutil.which(candidate)):
            return candidate
    return None


def run(command, log, env=None, cwd=None):
    started = time.time()
    with open(log, "w", encoding="utf-8", errors="replace") as handle:
        result = subprocess.run(command, stdout=handle, stderr=subprocess.STDOUT, env={**os.environ, **(env or {})},
                                cwd=cwd, timeout=TIMEOUT)
    return result.returncode, round(time.time() - started, 1)


def finish(report, steps):
    """The engine's report, marked failed when any step ([(label, exit code)]) exited non-zero or no report was
    written: a report file alone does not make a run good."""
    report = dict(report) if isinstance(report, dict) else {"error": "no report written"}
    bad = [f"{label} exited {code}" for label, code in steps if code != 0]
    if bad:
        report["error"] = "; ".join(filter(None, [report.get("error"), *bad]))
    return report


def _read(path):
    return json.loads(path.read_text()) if path.exists() else None


def fixtures(blender):
    folder = OUT / "fixtures"
    code, seconds = run([blender, "--background", "--factory-startup", "--python-exit-code", "1", "--python",
                         str(HERE / "export_fixtures.py"), "--", "--out", str(folder)], OUT / "blender.log")
    if code:
        raise SystemExit(f"Blender failed to build the fixtures; see {OUT / 'blender.log'}")
    print(f"fixtures built in {seconds} s")
    return folder, json.loads((folder / "expected.json").read_text())


def copy(folder, target, patterns):
    target.mkdir(parents=True, exist_ok=True)
    for pattern in patterns:
        for file in folder.glob(pattern):
            shutil.copy2(file, target / file.name)


def unity(binary, folder):
    project = OUT / "unity"
    if not (project / "ProjectSettings").exists():
        code, _ = run([binary, "-batchmode", "-nographics", "-createProject", str(project), "-quit"],
                      OUT / "unity_create.log")
        if code:
            raise RuntimeError(f"Unity could not create the project (exit {code})")
    manifest_path = project / "Packages" / "manifest.json"
    manifest = json.loads(manifest_path.read_text())
    package = Path(binary).parent / "Data" / "Resources" / "PackageManager" / "BuiltInPackages" / \
        "com.unity.render-pipelines.universal" / "package.json"
    if package.exists():
        manifest["dependencies"]["com.unity.render-pipelines.universal"] = json.loads(package.read_text())["version"]
        manifest_path.write_text(json.dumps(manifest, indent=2))
    fixture = project / "Assets" / "Fixture"
    shutil.rmtree(fixture, ignore_errors=True)
    copy(folder, fixture, ["*.fbx", "*.png", "textures.json", "humanoid_avatar.txt"])
    copy(HERE / "unity", project / "Assets" / "Editor", ["*.cs"])
    out = OUT / "unity_report.json"
    out.unlink(missing_ok=True)
    code, seconds = run([binary, "-batchmode", "-nographics", "-projectPath", str(project), "-executeMethod",
                         "ToolkitSmoke.Run", "-quit", "-logFile", str(OUT / "unity.log")], OUT / "unity_stdout.log",
                        env={"SMOKE_OUT": str(out)})
    print(f"unity ran in {seconds} s (exit {code})")
    return finish(_read(out), [("unity", code)])


def godot(binary, folder):
    project = OUT / "godot"
    shutil.rmtree(project, ignore_errors=True)
    project.mkdir(parents=True)
    (project / "project.godot").write_text('config_version=5\n\n[application]\n\nconfig/name="toolkit smoke"\n')
    copy(folder, project, ["*.glb", "*.png", "*.tres", "textures.json"])
    copy(HERE / "godot", project, ["*.gd"])
    imported, _ = run([binary, "--headless", "--path", str(project), "--import"], OUT / "godot_import.log")
    # Apply the manifest's Godot settings to each texture's .import file, then import again so Godot rewrites it.
    spec = json.loads((folder / "textures.json").read_text())
    for file, item in spec.items():
        path = project / f"{file}.import"
        if not path.exists():
            continue
        text = path.read_text()
        for key, value in item.get("godot", {}).items():
            line = f"{key}={str(value).lower() if isinstance(value, bool) else value}"
            text, count = re.subn(rf"^{re.escape(key)}=.*$", line, text, flags=re.M)
            if not count:
                text = text.replace("[params]\n", f"[params]\n\n{line}\n", 1)
        path.write_text(text)
    reimported, _ = run([binary, "--headless", "--path", str(project), "--import"], OUT / "godot_reimport.log")
    out = OUT / "godot_report.json"
    out.unlink(missing_ok=True)
    code, seconds = run([binary, "--headless", "--path", str(project), "--script", "res://smoke.gd"],
                        OUT / "godot.log", env={"SMOKE_OUT": str(out)})
    print(f"godot ran in {seconds} s (exit {code})")
    return finish(_read(out), [("godot --import", imported), ("godot --import (settings)", reimported),
                               ("godot smoke.gd", code)])


def unreal(binary, folder):
    project = OUT / "unreal"
    shutil.rmtree(project / "Content" / "Smoke", ignore_errors=True)
    project.mkdir(parents=True, exist_ok=True)
    (project / "Content").mkdir(exist_ok=True)
    uproject = project / "Smoke.uproject"
    uproject.write_text(json.dumps({"FileVersion": 3, "Plugins": [{"Name": "PythonScriptPlugin", "Enabled": True},
                                                                  {"Name": "EditorScriptingUtilities",
                                                                   "Enabled": True}]}))
    out = OUT / "unreal_report.json"
    out.unlink(missing_ok=True)
    code, seconds = run([binary, str(uproject), "-run=pythonscript", f"-script={HERE / 'unreal' / 'smoke.py'}",
                         "-unattended", "-nullrhi", "-nosplash", "-nop4"], OUT / "unreal.log",
                        env={"SMOKE_FIXTURES": str(folder), "SMOKE_OUT": str(out)})
    print(f"unreal ran in {seconds} s (exit {code})")
    return finish(_read(out), [("unreal", code)])


def main(argv):
    parser = argparse.ArgumentParser(prog="smoke.py")
    parser.add_argument("--engines", nargs="*", default=["unity", "unreal", "godot"])
    args = parser.parse_args(argv)
    OUT.mkdir(parents=True, exist_ok=True)
    blender = find("blender")
    if not blender:
        raise SystemExit("Blender not found; set BLENDER_BIN")
    folder, expected = fixtures(blender)
    runners = {"unity": unity, "unreal": unreal, "godot": godot}
    reports, rows = {}, []
    for engine in args.engines:
        binary = find(engine)
        report = None
        if binary:
            try:
                report = runners[engine](binary, folder)
            except (RuntimeError, OSError, subprocess.TimeoutExpired, ValueError) as error:
                report = {"error": repr(error)}
        reports[engine] = report
        rows += compare.compare(engine, report, expected)
    summary = {"date": time.strftime("%Y-%m-%d"), "blender": expected["blender"],
               "versions": {e: (r or {}).get("version", "not run") for e, r in reports.items()},
               "passed": compare.passed(rows), "rows": rows}
    (OUT / "report.json").write_text(json.dumps(summary, indent=2))
    for engine, report in reports.items():
        if report is not None:
            (OUT / f"{engine}_report.json").write_text(json.dumps(report, indent=2))
    for row in rows:
        if row["status"] != "pass":
            print(f"  {row['status'].upper()} {row['engine']} {row['fixture']} {row['check']}: {row['detail']}")
    counts = {s: sum(r["status"] == s for r in rows) for s in ("pass", "fail", "not run")}
    print(f"SMOKE passed={summary['passed']} {counts} versions={summary['versions']} report={OUT / 'report.json'}")
    return 0 if summary["passed"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
