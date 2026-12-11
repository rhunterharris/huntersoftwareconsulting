#!/usr/bin/env bash
# Verify and build a committed HSC revision in an Offload operator worktree.
set -euo pipefail

fail() {
    printf 'predeploy: %s\n' "$*" >&2
    exit 1
}

if [[ $# -ne 1 || ! $1 =~ ^[0-9a-f]{40}$ ]]; then
    fail "usage: bash scripts/predeploy.sh <full Git commit SHA>"
fi
expected_commit=$1
cd "$(git rev-parse --show-toplevel)"
commit=$(git rev-parse --verify HEAD)
[[ $commit == "$expected_commit" ]] || fail "expected HEAD $expected_commit, found $commit"
git show -s --format='Candidate: %H %s' HEAD

for theme in themes/ananke themes/hugo-coder; do
    gitlink=$(git ls-tree HEAD -- "$theme")
    theme_root=$(git -C "$theme" rev-parse --show-prefix)
    [[ -z $theme_root ]] || fail "$theme is not initialized"
    theme_commit=$(git -C "$theme" rev-parse --verify HEAD)
    [[ $gitlink == "160000 commit $theme_commit"$'\t'"$theme" ]] ||
        fail "$theme checkout $theme_commit does not match the candidate gitlink: $gitlink"
    printf 'Theme: %s %s\n' "$theme_commit" "$theme"
done

changes=$(git status --porcelain --untracked-files=all --ignore-submodules=none)
[[ -z $changes ]] || fail "worktree differs from $commit:"$'\n'"$changes"
[[ $(uname -s) == Darwin ]] || fail "the pinned package requires macOS"

# Keep this release pin with the version in .github/workflows/hugo.yml.
hugo_version=0.154.4
package="hugo_extended_${hugo_version}_darwin-universal.pkg"
package_sha=600299aa0a4d23f7b6fdf591f82b62e79d37dc2e10738ce75c68082427813373
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
curl -fsSL --retry 2 --max-time 120 \
    "https://github.com/gohugoio/hugo/releases/download/v${hugo_version}/$package" \
    -o "$scratch/$package"
printf '%s  %s\n' "$package_sha" "$scratch/$package" | shasum -a 256 -c -
pkgutil --expand-full "$scratch/$package" "$scratch/expanded"
hugo_bin=$(find "$scratch/expanded" -type f -name hugo)
[[ -x $hugo_bin ]] || fail "expected one Hugo executable in the verified package"
version=$("$hugo_bin" version)
printf '%s\n' "$version"
version_pattern="^hugo v${hugo_version//./\\.}-[0-9a-f]{40}\\+extended darwin/(arm64|amd64)([[:space:]]|$)"
[[ $version =~ $version_pattern ]] || fail "expected Hugo Extended $hugo_version for macOS"

export TZ=Europe/Oslo
site=https://huntersoftwareconsulting.com/
"$hugo_bin" --gc --minify --baseURL "$site" \
    --cacheDir "$scratch/cache" --destination "$scratch/public"
python3 scripts/check_site.py "$scratch/public" --base-url "$site"
