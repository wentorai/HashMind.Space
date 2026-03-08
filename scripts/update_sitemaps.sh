#!/bin/bash
# Update static Q&A sitemaps: generate inside Docker, copy to web root.
#
# Usage:
#   ./scripts/update_sitemaps.sh --latest   # Refresh last shard only (default)
#   ./scripts/update_sitemaps.sh --full     # Regenerate all shards
#
# Environment variables (all optional, with defaults):
#   HASHMIND_DIR — Project root (default: /opt/hashmind)
#   WEB_ROOT    — Nginx web root (default: /var/www/hashmind)
set -e

HASHMIND_DIR="${HASHMIND_DIR:-/opt/hashmind}"
WEB_ROOT="${WEB_ROOT:-/var/www/hashmind}"

cd "${HASHMIND_DIR}"

MODE=${1:---latest}

docker compose -f docker-compose.prod.yml exec -T api \
  python -m scripts.generate_sitemaps $MODE --output /tmp/sitemap-output

CONTAINER=$(docker compose -f docker-compose.prod.yml ps -q api)
docker cp "$CONTAINER:/tmp/sitemap-output/." "${WEB_ROOT}/"

echo "[$(date -u)] Sitemaps updated ($MODE)"
