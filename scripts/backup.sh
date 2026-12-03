#!/bin/sh
# Dump the database of the running stack: scripts/backup.sh [FILE]
# Uses the current Compose project (set COMPOSE_PROJECT_NAME for another). The model
# volume is not backed up; `make model` downloads it again.
set -eu
cd "$(dirname "$0")/.."
out="${1:-backups/sitemaprelay-$(date -u +%Y%m%dT%H%M%SZ).dump}"
mkdir -p "$(dirname "$out")"
umask 077
docker compose exec -T db pg_dump -U sitemaprelay -Fc --no-owner sitemaprelay > "$out"
# A dump that cannot be listed is not a backup.
docker compose exec -T db pg_restore --list < "$out" > /dev/null
echo "backup written: $out ($(wc -c < "$out" | tr -d ' ') bytes)"
