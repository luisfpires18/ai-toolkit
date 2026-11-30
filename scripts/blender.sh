#!/usr/bin/env bash
# Run a bpy script in headless Blender and exit with its status.
#   blender.sh [file.blend] <script.py> [script args...]
# Script args arrive after "--" in sys.argv. Binary: $BLENDER_BIN, then blender on PATH, then the default install paths.
# One Blender per machine: a mkdir lock at ${AI_TOOLKITS_STATE:-$HOME/.ai-toolkits}/blender.lock. A second run waits up to
# BLENDER_LOCK_WAIT seconds (default 1800) naming the holder, then exits 75. A lock whose PID is dead is taken over.
set -euo pipefail

usage="usage: blender.sh [file.blend] <script.py> [args...]"
blend=()
if [[ ${1:-} == *.blend ]]; then blend=("$1"); shift; fi
script=${1:?$usage}; shift
[ -f "$script" ] || { echo "no such script: $script" >&2; exit 2; }

bin=${BLENDER_BIN:-}
if [ -z "$bin" ]; then
  bin=$(command -v blender || true)
fi
if [ -z "$bin" ]; then
  for c in /c/Program\ Files/Blender\ Foundation/Blender*/blender.exe /Applications/Blender.app/Contents/MacOS/Blender; do
    [ -x "$c" ] && bin=$c
  done
fi
[ -n "$bin" ] || { echo "Blender not found: set BLENDER_BIN" >&2; exit 2; }

lock=${AI_TOOLKITS_STATE:-$HOME/.ai-toolkits}/blender.lock
wait_max=${BLENDER_LOCK_WAIT:-1800}
mkdir -p "$(dirname "$lock")"
told=0
until mkdir "$lock" 2>/dev/null; do
  holder_pid=$(sed -n 1p "$lock/info" 2>/dev/null || true)
  # shortcut: a lock dir without info (holder died between mkdir and write) is treated as held, not stale
  if [ -n "$holder_pid" ] && ! kill -0 "$holder_pid" 2>/dev/null; then
    echo "blender lock: taking over stale lock of dead pid $holder_pid" >&2
    # rename is atomic: only one racing run wins the takeover
    mv "$lock" "$lock.stale.$$" 2>/dev/null && rm -rf "$lock.stale.$$"
    continue
  fi
  holder=$(tr '
' ' ' < "$lock/info" 2>/dev/null || true)
  if [ "$SECONDS" -ge "$wait_max" ]; then
    echo "blender lock still held after ${wait_max}s by: ${holder:-unknown}" >&2
    exit 75
  fi
  if [ "$told" = 0 ]; then echo "blender lock held by: ${holder:-unknown}; waiting up to ${wait_max}s" >&2; told=1; fi
  sleep 1
done
printf '%s
%s
%s
%s
' "$$" "$(date '+%Y-%m-%d %H:%M:%S')" "$PWD" "$script" > "$lock/info"
child=
trap 'rm -rf "$lock"' EXIT
trap '[ -n "$child" ] && kill "$child" 2>/dev/null; exit 130' INT TERM

# Not exec: the lock must be released after Blender exits. Background + wait lets the trap fire on SIGINT.
"$bin" --background ${blend[@]+"${blend[@]}"} --python-exit-code 1 --python "$script" -- "$@" &
child=$!
rc=0
wait "$child" || rc=$?
exit "$rc"
