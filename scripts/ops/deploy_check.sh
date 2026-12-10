#!/usr/bin/env bash
set -euo pipefail

# Comprobaciones previas al cierre / despliegue a producción.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"
PYTHON="$APP_DIR/.venv/bin/python"

cd "$APP_DIR"

echo "==> 1. Verificando migraciones pendientes..."
"$PYTHON" manage.py makemigrations --check --dry-run
"$PYTHON" manage.py migrate --check

echo "==> 2. Verificando configuración de producción (HTTPS/HSTS/cookies)..."
DJANGO_SETTINGS_MODULE=config.settings.production "$PYTHON" manage.py check --deploy

echo "==> 3. Verificando recolección de estáticos..."
DJANGO_SETTINGS_MODULE=config.settings.production "$PYTHON" manage.py collectstatic --noinput --dry-run >/dev/null
echo "Estáticos OK."

echo "==> 4. Verificando auditoría de datos RH..."
"$PYTHON" manage.py audit_hr_readiness || true
