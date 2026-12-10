#!/usr/bin/env bash
set -euo pipefail

# Prueba real de respaldo y restauración en una base temporal de PostgreSQL.
# No modifica la base de datos principal.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"

# shellcheck disable=SC1091
source "$SCRIPT_DIR/_load_db_env.sh"
load_db_env "$APP_DIR/.env"

: "${DB_NAME:?DB_NAME no definido}"
: "${DB_USER:?DB_USER no definido}"
: "${DB_HOST:=127.0.0.1}"
: "${DB_PORT:=5432}"

TMP_DIR="$(mktemp -d)"
VERIFY_DB="${DB_NAME}_restore_verify_$$"

cleanup() {
  run_psql "postgres" --command="DROP DATABASE IF EXISTS \"$VERIFY_DB\";" >/dev/null 2>&1 || true
  rm -rf "$TMP_DIR"
}
trap cleanup EXIT

DUMP_FILE="$("$SCRIPT_DIR/backup_postgres.sh" "$TMP_DIR")"
echo "Respaldo creado: $DUMP_FILE"

run_psql "postgres" --command="CREATE DATABASE \"$VERIFY_DB\";" >/dev/null

"$SCRIPT_DIR/restore_postgres.sh" "$DUMP_FILE" "$VERIFY_DB"

ORIG_MIGRATIONS="$(run_psql "$DB_NAME" -tAc "SELECT count(*) FROM django_migrations;")"
RESTORED_MIGRATIONS="$(run_psql "$VERIFY_DB" -tAc "SELECT count(*) FROM django_migrations;")"

if [[ "$ORIG_MIGRATIONS" != "$RESTORED_MIGRATIONS" ]]; then
  echo "ERROR: Migraciones restauradas ($RESTORED_MIGRATIONS) != originales ($ORIG_MIGRATIONS)" >&2
  exit 1
fi

DB_NAME="$VERIFY_DB" "$APP_DIR/.venv/bin/python" "$APP_DIR/manage.py" migrate --check >/dev/null

echo "VERIFICACIÓN OK: respaldo + checksum + restauración + migrate --check ($RESTORED_MIGRATIONS migraciones)."
