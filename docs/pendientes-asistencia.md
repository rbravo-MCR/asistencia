# Pendientes de Asistencia Django

Los módulos del portal web (puntos 1 al 4), las herramientas de carga/auditoría para RH, el piloto integral automatizado, la verificación en navegador Chromium y los scripts de respaldo/restauración/despliegue ya están implementados y verificados en PostgreSQL. Sus flujos están documentados en [README.md](../README.md) y [despliegue-produccion.md](despliegue-produccion.md).

## 5. Datos reales y piloto con RH

- [x] Habilitar la configuración web y CLI de centros de trabajo, autorización de empleados presenciales, festivos oficiales (`manage.py seed_mx_holidays`) y auditoría previa (`manage.py audit_hr_readiness`).
- [x] Verificar el piloto integral automatizado en PostgreSQL con presencial, Home Office y guardias, desde la asignación del turno hasta el reporte cuadrado ([test_pilot_e2e.py](../apps/reporting/tests/test_pilot_e2e.py)).
- [ ] **Cierre operativo con RH**: cargar las coordenadas reales de los centros, empleados activos, responsables, festivos y saldos de vacaciones respaldados por RH y confirmar `manage.py audit_hr_readiness --strict` sin bloqueantes.

## 6. Validación en producción

- [x] Verificar migraciones (`makemigrations --check`, `migrate --check`) y suite completa en PostgreSQL.
- [x] Confirmar en navegador real (Chromium / Playwright) los flujos de empleado, jefe, director y RH ([test_browser_flows.py](../tests/test_browser_flows.py)).
- [x] Endurecer configuración HTTPS/HSTS/cookies (`config/settings/production.py`), `/api/v1/health/ready`, `check --deploy`, y verificar respaldo + checksum + restauración en PostgreSQL (`scripts/ops/verify_backup_restore.sh`).
- [ ] **Cierre en entorno de destino**: ejecutar `./scripts/ops/deploy_check.sh`, validar HTTPS real detrás del proxy productivo y firmar los resultados del piloto con RH antes de abrir a operación general.

La app móvil se retoma después del cierre operativo en el entorno de destino.
