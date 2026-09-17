#!/usr/bin/env bash
# Bump the app version, commit, tag and push a release.
#   From the repo root:  bash scripts/release.sh   (or ./scripts/release.sh after chmod +x)
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

# read current version from app.py
CUR="$(sed -n 's/.*"app_version": *"\([0-9]*\.[0-9]*\.[0-9]*\)".*/\1/p' app.py | head -1)"
[ -n "$CUR" ] || { echo "could not find app_version in app.py"; exit 1; }
NEW="$(awk -F. '{print $1"."$2"."($3+1)}' <<<"$CUR")"

read -r -p "Current $CUR — next version [$NEW]: " NEXT
NEW="${NEXT:-$NEW}"
[[ "$NEW" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "invalid version: $NEW"; exit 1; }
sed -i "s/\"app_version\": *\"$CUR\"/\"app_version\": \"$NEW\"/" app.py

git add -A
git diff --cached --quiet && { echo "nothing to commit"; exit 0; }
git commit -q -m "Release v$NEW"

git tag -a "v$NEW" -m "Release v$NEW"
git push origin main --tags
echo "Released v$NEW"