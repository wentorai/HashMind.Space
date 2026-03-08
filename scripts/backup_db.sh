#!/bin/bash
# HashMind database backup script
# Usage: ./scripts/backup_db.sh
# Run before any schema migration or destructive operation.

set -euo pipefail

CONTAINER="hashmind-postgres"
DB_USER="${POSTGRES_USER:-hashmind}"
DB_NAME="${POSTGRES_DB:-hashmind}"
BACKUP_DIR="$(dirname "$0")/../backups"
TIMESTAMP=$(date +%Y%m%d_%H%M%S)
BACKUP_FILE="${BACKUP_DIR}/hashmind_${TIMESTAMP}.sql.gz"

mkdir -p "$BACKUP_DIR"

echo "Backing up ${DB_NAME} from ${CONTAINER}..."
docker exec "$CONTAINER" pg_dump -U "$DB_USER" "$DB_NAME" | gzip > "$BACKUP_FILE"

echo "Backup saved to: ${BACKUP_FILE}"
echo "Size: $(du -h "$BACKUP_FILE" | cut -f1)"
