#!/usr/bin/env bash
# Backup and restore drill (docs/runbook-backup.md): dump a database, restore it into a scratch
# database on the same server, compare exact row counts of every table, then drop the scratch copy.
#   scripts/backup-drill.sh [postgresql://user:pass@host:5432/dbname]
set -euo pipefail

SOURCE="${1:-${FORGE_DATABASE_URL:-postgresql://forge:forge@localhost:5432/forge}}"
SOURCE="${SOURCE/+asyncpg/}"   # accept the app's SQLAlchemy URL too
case "$SOURCE" in *prod*) echo "Refusing: run the drill against a restored snapshot, not production." >&2; exit 2;; esac
command -v pg_dump >/dev/null || PATH="$HOME/.local/share/forge-dev/env/bin:$PATH"

SCRATCH="forge_drill_$(date +%Y%m%d%H%M%S)"
TARGET="${SOURCE%/*}/$SCRATCH"
WORK="$(mktemp -d)"
cleanup() { dropdb --if-exists --maintenance-db="$SOURCE" "$SCRATCH" 2>/dev/null || true; rm -rf "$WORK"; }
trap cleanup EXIT

counts() {  # "table count" for every table in public, sorted
  psql "$1" -Atq -c "select format('select %L, count(*) from public.%I;', tablename, tablename)
                     from pg_tables where schemaname = 'public' order by tablename" \
    | psql "$1" -Atq -F ' ' | sort
}

started=$(date +%s)
pg_dump --format=custom --no-owner --file="$WORK/forge.dump" "$SOURCE"
createdb --maintenance-db="$SOURCE" "$SCRATCH"
pg_restore --no-owner --exit-on-error --dbname="$TARGET" "$WORK/forge.dump"
counts "$SOURCE" >"$WORK/source.txt"
counts "$TARGET" >"$WORK/restored.txt"

tables=$(wc -l <"$WORK/source.txt" | tr -d ' ')
rows=$(awk '{s += $2} END {print s}' "$WORK/source.txt")
size=$(du -h "$WORK/forge.dump" | cut -f1 | tr -d ' ')
if diff -u "$WORK/source.txt" "$WORK/restored.txt"; then
  echo "PASS: $tables tables, $rows rows, dump $size, $(( $(date +%s) - started )) s. Scratch copy dropped."
else
  echo "FAIL: row counts differ (above)." >&2
  exit 1
fi
