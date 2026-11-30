#!/usr/bin/env bash
# Release one toolkit: check that version, CHANGELOG, tag, tree and tests agree, then tag and push.
#   bash scripts/release.sh --check <toolkit> <version>   checks only, prints PASS/FAIL per check
#   bash scripts/release.sh [--yes] <toolkit> <version>    same checks, then asks (or --yes) and runs
#                                                           git tag -a <toolkit>-v<version> && git push origin <tag>
# Tag format <toolkit>-vX.Y.Z. Tags are never moved: an existing tag, local or on origin, is a FAIL.
# Env: RELEASE_ROOT  repository to release from (default: the repository holding this script).
#      RELEASE_SKIP_TESTS=1  skip the toolkit tests (reported as SKIP); only for scripts/release_test.sh.
set -u

check=0 yes=0
while [ $# -gt 0 ]; do
    case "$1" in
        --check) check=1 ;;
        --yes) yes=1 ;;
        -*) echo "unknown flag: $1" >&2; exit 2 ;;
        *) break ;;
    esac
    shift
done
if [ $# -ne 2 ]; then
    echo "usage: bash scripts/release.sh [--check|--yes] <asset|audio|image> <X.Y.Z>" >&2
    exit 2
fi
kit=$1 version=$2 tag="$1-v$2"
root=${RELEASE_ROOT:-$(cd "$(dirname "$0")/.." && pwd)}
cd "$root" || exit 2
failed=0
pass() { echo "PASS $1"; }
fail() { echo "FAIL $1"; failed=1; }

case "$kit" in
    asset) tests=(bash scripts/blender.sh asset/tests/run.py) ;;
    audio) tests=(python -m unittest discover -s audio/tests) ;;
    image) tests=(python -m unittest discover -s image/tests) ;;
    *) echo "unknown toolkit: $kit (asset, audio or image)" >&2; exit 2 ;;
esac
if ! [[ "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
    echo "version must be X.Y.Z: $version" >&2
    exit 2
fi

code=$(sed -n 's/^__version__ = "\(.*\)"$/\1/p' "$kit/__init__.py" 2>/dev/null | head -1)
[ "$code" = "$version" ] && pass "version: $kit/__init__.py __version__ is $code" \
    || fail "version: $kit/__init__.py __version__ is '${code:-missing}', want $version"

newest=$(sed -n 's/^## \([0-9]*\.[0-9]*\.[0-9]*\) - [0-9-]*$/\1/p' "$kit/CHANGELOG.md" 2>/dev/null | head -1)
[ "$newest" = "$version" ] && pass "changelog: newest $kit/CHANGELOG.md entry is $newest" \
    || fail "changelog: newest $kit/CHANGELOG.md entry is '${newest:-missing}', want $version"

if git rev-parse -q --verify "refs/tags/$tag" >/dev/null; then
    fail "tag: $tag exists locally; tags are never moved"
elif git remote get-url origin >/dev/null 2>&1 && [ -n "$(git ls-remote --tags origin "refs/tags/$tag")" ]; then
    fail "tag: $tag exists on origin; tags are never moved"
else
    pass "tag: $tag is new"
fi

dirty=$(git status --porcelain)
if [ -z "$dirty" ]; then
    pass "tree: clean"
else
    fail "tree: not clean (commit, stash or ignore these):"
    echo "$dirty" | sed 's/^/    /'
fi

if [ "${RELEASE_SKIP_TESTS:-0}" = 1 ]; then
    echo "SKIP tests: RELEASE_SKIP_TESTS=1"
elif "${tests[@]}" >/dev/null 2>&1; then
    pass "tests: ${tests[*]}"
else
    fail "tests: ${tests[*]} failed; run it to see why"
fi

if [ $failed -ne 0 ]; then
    echo "FAIL release $tag"
    exit 1
fi
if [ $check -eq 1 ]; then
    echo "PASS release $tag (check only, no tag made)"
    exit 0
fi
if [ $yes -ne 1 ]; then
    read -r -p "Create tag $tag on $(git rev-parse --short HEAD) and push it to origin? [y/N] " answer || answer=
    if [ "$answer" != y ] && [ "$answer" != Y ]; then
        echo "FAIL release $tag: not confirmed, no tag made"
        exit 1
    fi
fi
git tag -a "$tag" -m "$kit $version" || { echo "FAIL release $tag: git tag failed"; exit 1; }
if ! git push origin "refs/tags/$tag"; then
    echo "FAIL release $tag: push failed; the local tag stays, push it with: git push origin $tag"
    exit 1
fi
echo "PASS release $tag: tagged $(git rev-parse --short HEAD) and pushed to origin"
