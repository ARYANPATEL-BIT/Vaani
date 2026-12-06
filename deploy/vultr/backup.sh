#!/bin/sh
# deploy/vultr/backup.sh - copy Vaani's SQLite database out of the container.
#
# SQLite's own backup API (Python's sqlite3.Connection.backup) makes a
# consistent copy while the server keeps writing; copying the .db file with
# cp could catch it half-written. The copy is made inside the container (the
# image has Python, not the sqlite3 tool), then moved to the host folder
# ~/vaani-backups, and only the newest KEEP copies are kept.
# Cron runs it daily (runbook, docs/deploy/vultr-gpu.md, "Backups"):
#   15 3 * * * sh /home/vaani/Vaani-OJT/deploy/vultr/backup.sh >> /home/vaani/vaani-backups/backup.log 2>&1
set -eu

KEEP=14
DIR="$(cd "$(dirname "$0")" && pwd)"
OUT="$HOME/vaani-backups"
STAMP="$(date -u +%Y%m%d-%H%M%S)"
TMP="/app/backend/data/backup-$STAMP.db"

mkdir -p "$OUT"
cd "$DIR"
docker compose exec -T app .venv/bin/python -c "
import sqlite3, sys
src = sqlite3.connect('file:data/vaani.db?mode=ro', uri=True)
dst = sqlite3.connect(sys.argv[1])
src.backup(dst)
dst.close()
src.close()
" "$TMP"
docker compose cp "app:$TMP" "$OUT/vaani-$STAMP.db"
docker compose exec -T app rm -f "$TMP"
# Newest first; delete everything after the first KEEP.
ls -1t "$OUT"/vaani-*.db | tail -n +$((KEEP + 1)) | xargs -r rm -f
echo "backup ok: $OUT/vaani-$STAMP.db"
