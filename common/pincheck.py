"""Test helper: rebuild a toolkit copy the way its README "Pin a tag" step extracts it, and run its cli.py --help.

Reads the `tar ... --wildcards` patterns from the README, copies the tracked files they match into a temporary
folder (the tarball's top folder stands in as `x/`), and returns the `--help` exit code and output. Stdlib only.
"""
import fnmatch
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def patterns(readme):
    """The quoted wildcard patterns on the README's `tar ... --wildcards` line."""
    line = next(l for l in Path(readme).read_text(encoding="utf-8").splitlines() if "--wildcards" in l)
    return re.findall(r"'([^']+)'", line.split("--wildcards", 1)[1])


def run_help(kit):
    """(exit code, output) of `python <kit>/cli.py --help` in a copy built from the README patterns."""
    wild = patterns(ROOT / kit / "README.md")
    files = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()
    with tempfile.TemporaryDirectory() as tmp:
        for name in files:
            if any(fnmatch.fnmatchcase("x/" + name, w) for w in wild):
                dest = Path(tmp, name)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(ROOT / name, dest)
        done = subprocess.run([sys.executable, str(Path(tmp, kit, "cli.py")), "--help"], capture_output=True, text=True)
    return done.returncode, done.stdout + done.stderr
