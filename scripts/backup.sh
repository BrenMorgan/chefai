#!/usr/bin/env bash
# Nightly backup of the live recipes database → same dir, dated, never leaves the machine.
# Privacy rule: bit-for-bit copy of the local-only DB; nothing is sent anywhere.
set -euo pipefail

DB="${RECIPES_DB:-$HOME/.local/share/recipes-server/recipes.db}"
STAMP="$(date +%F)"            # e.g. 2026-09-19
BAK="$DB.bak.$STAMP"
KEEP=14                        # keep 2 weeks of nightly copies

if [ ! -f "$DB" ]; then
  echo "backup.sh: no DB at $DB — nothing to back up" >&2
  exit 0
fi

# Byte-exact copy (cp, not sqlite backup API — we want the literal file bytes).
cp -f "$DB" "$BAK"
echo "backup.sh: $DB → $BAK ($(stat -c%s "$BAK") bytes)"

# Prune: keep only the newest $KEEP dated copies.
ls -1t "$DB".bak.[0-9]* 2>/dev/null \
  | tail -n +$((KEEP + 1)) \
  | while read -r old; do rm -f -- "$old"; echo "backup.sh: pruned $old"; done

exit 0
