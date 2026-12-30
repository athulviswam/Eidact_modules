#!/bin/sh
# Nightly backup: the database (accounts, plays, decisions, audit log) and
# every client's uploaded files. The analytics databases are not backed up:
# a build recreates them from the files.
#
#   sudo crontab -e     then add:   15 3 * * * /opt/eidact/scripts/backup.sh
#
# Copy /opt/eidact-backups off the server too (see docs/deploy.md). A backup
# that lives only on the machine that failed is not a backup.
set -eu
cd "$(dirname "$0")/.."
OUT=/opt/eidact-backups
STAMP=$(date +%Y-%m-%d)
mkdir -p "$OUT"

docker compose exec -T db pg_dump -U eidact -d eidact --format=custom > "$OUT/db-$STAMP.dump"
docker compose exec -T worker sh -c 'cd /data && tar czf - --exclude="*.duckdb" --exclude="*.duckdb.wal" tenants' > "$OUT/files-$STAMP.tar.gz"

find "$OUT" -name 'db-*.dump' -mtime +14 -delete
find "$OUT" -name 'files-*.tar.gz' -mtime +14 -delete
echo "backup $STAMP: $(du -sh "$OUT" | cut -f1) in $OUT"
