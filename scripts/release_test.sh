#!/usr/bin/env bash
# Tests for scripts/release.sh in a throwaway repository with a local bare remote. Never touches this repository's tags.
# Usage: bash scripts/release_test.sh   (prints PASS or FAIL per case; exit 1 on any FAIL)
set -u
release="$(cd "$(dirname "$0")" && pwd)/release.sh"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
failed=0
ok() { echo "PASS $1"; }
bad() { echo "FAIL $1"; echo "$out" | sed 's/^/    /'; failed=1; }
run() { out=$(cd "$repo" && RELEASE_ROOT="$repo" bash "$release" "$@" 2>&1); code=$?; }
g() { git -C "$repo" -c user.name=t -c user.email=t@t "$@" >/dev/null 2>&1; }

repo=$tmp/repo
git init -q --bare "$tmp/remote.git"
git init -q "$repo"
mkdir -p "$repo/image/tests"
echo '__version__ = "0.1.0"' > "$repo/image/__init__.py"
printf '# Changelog\n\n## 0.1.0 - 2026-11-30\n\n- First.\n' > "$repo/image/CHANGELOG.md"
printf 'import unittest\n\n\nclass T(unittest.TestCase):\n    def test_ok(self):\n        pass\n' > "$repo/image/tests/test_ok.py"
echo '__pycache__/' > "$repo/.gitignore"
g add -A && g commit -m init && g remote add origin "$tmp/remote.git"
export RELEASE_SKIP_TESTS=1
export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@t GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@t  # CI has no git identity

run --check image 0.1.0
[ $code -eq 0 ] && echo "$out" | grep -q "^PASS release image-v0.1.0" && ok "--check PASSes on a clean tree" || bad "--check PASSes on a clean tree"

echo '__version__ = "0.2.0"' > "$repo/image/__init__.py"
g commit -am "bump code only"
run --check image 0.2.0
[ $code -eq 1 ] && echo "$out" | grep -q "^FAIL changelog: newest image/CHANGELOG.md entry is '0.1.0', want 0.2.0" \
    && echo "$out" | grep -q "^FAIL release image-v0.2.0" && ok "--check FAILs when __version__ and CHANGELOG differ" \
    || bad "--check FAILs when __version__ and CHANGELOG differ"
echo '__version__ = "0.1.0"' > "$repo/image/__init__.py"
g commit -am "back"

echo scratch > "$repo/notes.txt"
run --check image 0.1.0
[ $code -eq 1 ] && echo "$out" | grep -q "^FAIL tree: not clean" && echo "$out" | grep -q "notes.txt" \
    && ok "--check FAILs on a dirty tree (untracked file)" || bad "--check FAILs on a dirty tree (untracked file)"
rm "$repo/notes.txt"

printf '\n' >> "$repo/image/CHANGELOG.md"
run --check image 0.1.0
[ $code -eq 1 ] && echo "$out" | grep -q "^FAIL tree: not clean" && ok "--check FAILs on a dirty tree (modified file)" \
    || bad "--check FAILs on a dirty tree (modified file)"
g checkout -- image/CHANGELOG.md

unset RELEASE_SKIP_TESTS
run --check image 0.1.0
[ $code -eq 0 ] && echo "$out" | grep -q "^PASS tests: python -m unittest discover -s image/tests" \
    && ok "--check runs the toolkit tests" || bad "--check runs the toolkit tests"
export RELEASE_SKIP_TESTS=1

run image 0.1.0 < /dev/null
[ $code -eq 1 ] && echo "$out" | grep -q "not confirmed, no tag made" && ! git -C "$repo" tag | grep -q . \
    && ok "without --yes and no answer, no tag is made" || bad "without --yes and no answer, no tag is made"

run --yes image 0.1.0
[ $code -eq 0 ] && [ "$(git -C "$repo" tag)" = image-v0.1.0 ] \
    && [ "$(git -C "$repo" cat-file -t image-v0.1.0)" = tag ] \
    && git -C "$tmp/remote.git" rev-parse -q --verify refs/tags/image-v0.1.0 >/dev/null \
    && ok "without --check: annotated tag created and pushed to origin" || bad "without --check: annotated tag created and pushed to origin"

before=$(git -C "$repo" rev-parse image-v0.1.0)
g commit --allow-empty -m later
run --yes image 0.1.0
[ $code -eq 1 ] && echo "$out" | grep -q "^FAIL tag: image-v0.1.0 exists locally" \
    && [ "$(git -C "$repo" rev-parse image-v0.1.0)" = "$before" ] \
    && ok "refuses an existing tag and leaves it where it was" || bad "refuses an existing tag and leaves it where it was"

g tag -d image-v0.1.0
run --check image 0.1.0
[ $code -eq 1 ] && echo "$out" | grep -q "^FAIL tag: image-v0.1.0 exists on origin" \
    && ok "refuses a tag that exists only on origin" || bad "refuses a tag that exists only on origin"

run --check sound 0.1.0
[ $code -eq 2 ] && ok "unknown toolkit exits 2" || bad "unknown toolkit exits 2"

exit $failed
