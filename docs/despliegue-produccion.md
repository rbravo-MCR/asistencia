# Guía de despliegue, respaldo y reversión a producción

## 1. Requisitos previos y variables de entorno

Copia [`.env.example`](../.env.example) a `.env` con permisos `600` y configura valores reales:

- `DJANGO_SECRET_KEY`: clave aleatoria de al menos 50 caracteres.
- `DJANGO_ALLOWED_HOSTS`: dominios productivos (sin `*`).
- `DJANGO_CSRF_TRUSTED_ORIGINS`: orígenes HTTPS (`https://tu-dominio.com`).
- `DJANGO_SECURE_SSL_REDIRECT=true`: fuerza redirección a HTTPS detrás del proxy inverso (`X-Forwarded-Proto: https`).
- `ATTENDANCE_PIN_PEPPER`: secreto aleatorio independiente de `DJANGO_SECRET_KEY`.
- `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`: credenciales de PostgreSQL.

## 2. Secuencia de despliegue

```bash
# 1. Respaldo previo obligatorio de PostgreSQL
./scripts/ops/backup_postgres.sh /var/backups/asistencia

# 2. Migraciones, roles base, festivos y archivos estáticos
export DJANGO_SETTINGS_MODULE=config.settings.production
.venv/bin/python manage.py migrate --noinput
.venv/bin/python manage.py seed_roles
.venv/bin/python manage.py seed_mx_holidays --year 2026 --year 2027
.venv/bin/python manage.py collectstatic --noinput

# 3. Verificación previa al corte de tráfico
./scripts/ops/deploy_check.sh
```

## 3. Comprobaciones de HTTPS y salud en el entorno de destino

- **HTTPS y geolocalización**: el proxy inverso (Nginx/Caddy) debe terminar TLS 1.2+/1.3 y enviar `X-Forwarded-Proto: https`. La geolocalización del navegador en marcaje presencial requiere contexto seguro HTTPS.
- **Health checks**:
  - Liveness: `GET /api/v1/health/live` → `200 {"status": "ok"}`.
  - Readiness (PostgreSQL): `GET /api/v1/health/ready` → `200 {"status": "ok", "database": "ok"}` (devuelve `503` si la base de datos no responde).
- **Auditoría con RH**: antes de abrir a operación general, ejecutar:
  ```bash
  .venv/bin/python manage.py audit_hr_readiness --year 2026 --strict
  ```

## 4. Respaldos y restauración

- Crear respaldo con checksum SHA-256:
  ```bash
  ./scripts/ops/backup_postgres.sh /var/backups/asistencia
  ```
- Restaurar un respaldo (verifica automáticamente `.sha256`):
  ```bash
  ./scripts/ops/restore_postgres.sh /var/backups/asistencia/<archivo>.dump
  ```
- Simulacro no destructivo (crea base temporal, restaura, valida `migrate --check` y elimina la base temporal):
  ```bash
  ./scripts/ops/verify_backup_restore.sh
  ```

## 5. Reversión del despliegue (rollback)

1. Detener el servicio ASGI (`uvicorn` / `systemd`).
2. Restaurar la versión anterior del código / artefacto.
3. Si el despliegue aplicó migraciones destructivas o inconsistentes, restaurar el respaldo tomado antes del despliegue:
   ```bash
   ./scripts/ops/restore_postgres.sh /var/backups/asistencia/<respaldo_previo>.dump
   ```
   (Si solo se requiere revertir una migración reversible sin pérdida de datos, usar `manage.py migrate <app> <migracion_anterior>`.)
4. Reconstruir estáticos (`collectstatic --noinput`), reiniciar el servicio ASGI y confirmar `GET /api/v1/health/ready` → `200`.
