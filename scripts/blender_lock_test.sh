#!/usr/bin/env bash
# Tests for the machine-wide lock in blender.sh, using a stub Blender. Run: bash scripts/blender_lock_test.sh
set -u
here=$(cd "$(dirname "$0")" && pwd)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
export AI_TOOLKITS_STATE=$tmp/state
lock=$AI_TOOLKITS_STATE/blender.lock
touch "$tmp/s.py"
# Stub: logs start/end with a tag, sleeps $STUB_SLEEP, exits $STUB_RC.
cat > "$tmp/stub.sh" <<'STUB'
#!/usr/bin/env bash
echo "start $STUB_TAG" >> "$STUB_LOG"; sleep "${STUB_SLEEP:-0}"; echo "end $STUB_TAG" >> "$STUB_LOG"; exit "${STUB_RC:-0}"
STUB
chmod +x "$tmp/stub.sh"  # Linux needs the exec bit; Git Bash does not
export BLENDER_BIN=$tmp/stub.sh STUB_LOG=$tmp/log
fail=0
check() { if [ "$2" = 0 ]; then echo "PASS $1"; else echo "FAIL $1"; fail=1; fi; }
run() { bash "$here/blender.sh" "$tmp/s.py" "$@"; }

# 1. two parallel runs never overlap
: > "$STUB_LOG"
STUB_TAG=a STUB_SLEEP=5 run >/dev/null 2>&1 & p1=$!
sleep 1
STUB_TAG=b STUB_SLEEP=1 run >/dev/null 2>&1 & p2=$!
wait $p1 $p2
[ "$(tr '\n' ' ' < "$STUB_LOG")" = "start a end a start b end b " ]; check "parallel runs do not overlap" $?

# 2. stale lock (dead pid) taken over, takeover printed
mkdir -p "$lock"; printf '999999\nthen\n/some/repo\nold.py\n' > "$lock/info"
out=$(STUB_TAG=c run 2>&1); rc=$?
{ [ $rc = 0 ] && grep -q "taking over stale lock of dead pid 999999" <<<"$out"; }; check "stale lock taken over" $?

# 3. held lock past BLENDER_LOCK_WAIT exits 75 and names holder
mkdir -p "$lock"; printf '%s\nnow\n/held/repo\nheld.py\n' "$$" > "$lock/info"
out=$(BLENDER_LOCK_WAIT=2 run 2>&1); rc=$?
{ [ $rc = 75 ] && grep -q "/held/repo" <<<"$out"; }; check "held lock exits 75 naming holder" $?
rm -rf "$lock"

# 4. lock released after exit 1 (and exit code kept)
STUB_RC=1 run >/dev/null 2>&1; rc=$?
{ [ $rc = 1 ] && [ ! -e "$lock" ]; }; check "lock gone after exit 1" $?

# 5. lock released after SIGINT
STUB_SLEEP=30 run >/dev/null 2>&1 & p=$!
for _ in 1 2 3 4 5 6 7 8 9 10; do [ -f "$lock/info" ] && break; sleep 0.5; done
kill -INT $p; wait $p 2>/dev/null
[ ! -e "$lock" ]; check "lock gone after SIGINT" $?
exit $fail
