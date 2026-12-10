#!/usr/bin/env bash
set -euo pipefail

# Restaura un respaldo custom de PostgreSQL tras verificar su checksum SHA-256.
# Uso: ./scripts/ops/restore_postgres.sh <archivo.dump> [base_destino]

if [[ $# -lt 1 ]]; then
  echo "Uso: $0 <archivo.dump> [base_destino]" >&2
  exit 1
fi

DUMP_FILE="$1"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"

if [[ ! -f "$DUMP_FILE" ]]; then
  echo "Archivo de respaldo no encontrado: $DUMP_FILE" >&2
  exit 1
fi

if [[ -f "${DUMP_FILE}.sha256" ]]; then
  sha256sum --check "${DUMP_FILE}.sha256" >/dev/null
fi

# shellcheck disable=SC1091
source "$SCRIPT_DIR/_load_db_env.sh"
load_db_env "$APP_DIR/.env"

TARGET_DB="${2:-${DB_NAME:?DB_NAME no definido}}"
: "${DB_USER:?DB_USER no definido}"
: "${DB_HOST:=127.0.0.1}"
: "${DB_PORT:=5432}"

run_pg_restore_stdin "$TARGET_DB" < "$DUMP_FILE"

echo "Restauración completada en: $TARGET_DB"
