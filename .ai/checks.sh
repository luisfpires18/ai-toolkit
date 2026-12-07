#!/usr/bin/env bash
# Project checks. The ai-workflow runner runs this on the PR branch before merge.
# Fast and non-interactive: Blender, FFmpeg and engine
# suites stay in CI (.github/workflows/).
set -euo pipefail
for f in scripts/*.sh .ai/checks.sh; do bash -n "$f"; done
python -m unittest discover -s common/tests -q
python -m unittest discover -s image/tests -q
