#!/usr/bin/env bash
# Carga segura de variables DB_* desde .env (sin evaluar sintaxis shell)
# y envoltorios DRY para pg_dump / pg_restore / psql (nativo o contenedor Docker).

load_db_env() {
  local env_file="$1"
  [[ -f "$env_file" ]] || return 0
  local line key value
  while IFS= read -r line || [[ -n "$line" ]]; do
    [[ -z "$line" || "$line" == \#* ]] && continue
    [[ "$line" == *=* ]] || continue
    key="${line%%=*}"
    value="${line#*=}"
    case "$key" in
      DB_NAME|DB_USER|DB_PASSWORD|DB_HOST|DB_PORT|DB_TEST_NAME|PG_CONTAINER)
        value="${value%$'\r'}"
        if [[ "$value" == \"*\" && "$value" == *\" ]]; then
          value="${value:1:${#value}-2}"
        elif [[ "$value" == \'*\' && "$value" == *\' ]]; then
          value="${value:1:${#value}-2}"
        fi
        if [[ -z "${!key:-}" ]]; then
          export "$key=$value"
        fi
        ;;
    esac
  done < "$env_file"
}

use_docker_pg() {
  if command -v pg_dump >/dev/null 2>&1 && pg_dump --version >/dev/null 2>&1; then
    return 1
  fi
  local container="${PG_CONTAINER:-asistencia-postgres-1}"
  command -v docker >/dev/null 2>&1 && docker inspect -f '{{.State.Running}}' "$container" 2>/dev/null | grep -q true
}

run_pg_dump_stdout() {
  local db="$1"
  if use_docker_pg; then
    local container="${PG_CONTAINER:-asistencia-postgres-1}"
    docker exec -e PGPASSWORD="${DB_PASSWORD:-}" "$container" \
      pg_dump --format=custom --no-owner --no-privileges --username="$DB_USER" "$db"
  else
    PGPASSWORD="${DB_PASSWORD:-}" pg_dump \
      --format=custom --no-owner --no-privileges \
      --host="$DB_HOST" --port="$DB_PORT" --username="$DB_USER" "$db"
  fi
}

run_pg_restore_stdin() {
  local db="$1"
  if use_docker_pg; then
    local container="${PG_CONTAINER:-asistencia-postgres-1}"
    docker exec -i -e PGPASSWORD="${DB_PASSWORD:-}" "$container" \
      pg_restore --clean --if-exists --no-owner --no-privileges --exit-on-error \
      --username="$DB_USER" --dbname="$db"
  else
    PGPASSWORD="${DB_PASSWORD:-}" pg_restore \
      --clean --if-exists --no-owner --no-privileges --exit-on-error \
      --host="$DB_HOST" --port="$DB_PORT" --username="$DB_USER" --dbname="$db"
  fi
}

run_psql() {
  local db="$1"
  shift
  if use_docker_pg; then
    local container="${PG_CONTAINER:-asistencia-postgres-1}"
    docker exec -e PGPASSWORD="${DB_PASSWORD:-}" "$container" \
      psql --username="$DB_USER" --dbname="$db" "$@"
  else
    PGPASSWORD="${DB_PASSWORD:-}" psql \
      --host="$DB_HOST" --port="$DB_PORT" --username="$DB_USER" --dbname="$db" "$@"
  fi
}
