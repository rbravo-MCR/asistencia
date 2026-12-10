#!/usr/bin/env bash
set -euo pipefail

# Crea un respaldo en formato custom de PostgreSQL con checksum SHA-256.
# Uso: ./scripts/ops/backup_postgres.sh [directorio_destino]

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"
BACKUP_DIR="${1:-$APP_DIR/backups}"

# shellcheck disable=SC1091
source "$SCRIPT_DIR/_load_db_env.sh"
load_db_env "$APP_DIR/.env"

: "${DB_NAME:?DB_NAME no definido}"
: "${DB_USER:?DB_USER no definido}"
: "${DB_HOST:=127.0.0.1}"
: "${DB_PORT:=5432}"

mkdir -p "$BACKUP_DIR"
chmod 700 "$BACKUP_DIR"

TIMESTAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT_FILE="$BACKUP_DIR/${DB_NAME}_${TIMESTAMP}.dump"

run_pg_dump_stdout "$DB_NAME" > "$OUT_FILE"

sha256sum "$OUT_FILE" > "${OUT_FILE}.sha256"
chmod 600 "$OUT_FILE" "${OUT_FILE}.sha256"

echo "$OUT_FILE"
