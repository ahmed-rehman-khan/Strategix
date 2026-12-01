#!/usr/bin/env bash
# Nightly PostgreSQL backup for Strategix. Keeps 14 days of compressed dumps outside the repository.
# Install:  chmod +x backup.sh, then run `crontab -e` and add:   0 3 * * * /home/admin/projects/strategix/deploy/backup.sh
# Restore:  gunzip -c FILE.sql.gz | docker compose exec -T db psql -U strategix strategix
set -euo pipefail
cd "$(dirname "$0")"
DIR="${BACKUP_DIR:-$HOME/backups/strategix}"
mkdir -p "$DIR"
docker compose exec -T db pg_dump -U strategix strategix | gzip > "$DIR/strategix-$(date +%F).sql.gz"
find "$DIR" -name 'strategix-*.sql.gz' -mtime +14 -delete
echo "Backup written to $DIR"
