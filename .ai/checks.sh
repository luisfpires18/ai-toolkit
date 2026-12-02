#!/usr/bin/env bash
# Pre-push gate for this repository. scripts/gate.py runs the integration
# branch's copy of this file inside the task's worktree, so a branch cannot
# weaken its own checks. Fast and non-interactive: Blender, FFmpeg and engine
# suites stay in CI (.github/workflows/).
set -euo pipefail
for f in scripts/*.sh .ai/checks.sh; do bash -n "$f"; done
python -m unittest discover -s common/tests -q
python -m unittest discover -s image/tests -q
