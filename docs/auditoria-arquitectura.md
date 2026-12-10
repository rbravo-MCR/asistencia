# Auditoría de arquitectura — `django_app`

## Veredicto general

| Criterio | Nota | Estado |
|---|---|---|
| SOLID | 7/10 | Buena SRP, DIP ausente |
| KISS | 8/10 | Código pequeño y directo |
| DRY | 7/10 | Bien en servicios, duplicación de dominio |
| Modularidad / piezas intercambiables | 6/10 | Capas claras, sin contratos/DI |
| Tolerancia a fallos | 5.5/10 | Buena en escritura, débil en observabilidad y degradación |

Base sólida, pero **no hay una capa de contratos (puertos/Protocol)**, por lo que las piezas no son realmente intercambiables sin tocar imports.

---

## SOLID

**Bien**

- **SRP fuerte**: `attendance_credentials/services/` separa generar (`generate_pin.py`), hashear (`hash_pin.py`), lookup HMAC (`pin_lookup.py`) y orquestar (`assign_pin.py:35`). El dominio de modalidad es puro y aislado de transporte (`apps/planning/domain/modality.py`).
- **ISP**: DTOs pequeños y específicos (`OnboardEmployeeCommand`, `ModalitySelection`), sin interfaces gordas.
- **LSP/sustitución**: `UserManager` respeta el contrato de `BaseUserManager` (`apps/identity/models/manager.py`).

**Débil**

- **DIP violado en toda la capa de servicio**: `onboard_employee` importa ORM y modelos concretos (`onboard_employee.py:9-14`), `assign_pin` acopla a `psycopg.errors` (`assign_pin.py:2`). No hay puertos `Protocol`/ABC ni inyección; probar requiere `monkeypatch` del import (lo hacen en `tests/test_onboard_employee.py`).
- **OCP**: `allowed_modalities` es una cadena de `if` (`modality.py:27-33`); añadir híbrido obliga a editar la función, no a extender.
- `get_accessible_employees` mezcla autenticación, autorización, grupos y query en una función (`access_control/policies/employee_access.py`). Es correcta pero es un punto de crecimiento tipo "God policy".

---

## KISS — 8/10

Código corto, funciones con una responsabilidad, sin sobre-ingeniería. Único ruido: **carpetas vacías de relleno** en casi todas las apps (`selectors/`, `validators/`, `permissions/`, `views/`, `forms/`, `services/` vacíos) y una app fantasma `apps/attendance/` sin dominio. Eso es scaffold especulativo (roza YAGNI), no complejidad real.

---

## DRY — 7/10

**Bien**: lookup HMAC centralizado, `ROLE_PERMISSIONS` como fuente única (`seed_roles.py:6`), reutiliza `normalize_identifier` en vez de repetir normalización (`onboard_employee.py:26`).

**Duplicación real**: la taxonomía de categorías existe dos veces — `EmploymentCategory` (`employees/models/categories.py:5-6`) y `ShiftCategory` (`planning/domain/modality.py`). Al integrar planificación habrá dos fuentes de verdad y un mapeo manual. Falta un *shared kernel*.

---

## Arquitectura modular / piezas intercambiables — 6/10

**Bien**

- Estructura por dominio + capas (`models/services/policies/management`) es consistente y "screaming architecture".
- El dominio de modalidad es el mejor ejemplo de pieza reutilizable: sin Django, testeable en aislamiento (`tests/test_modality.py`).

**Problemas de intercambiabilidad**

- **Sin interfaces**: ningún `Protocol`/ABC. Cambiar el generador de PIN, el hasher o el lookup exige editar imports, no inyectar una implementación.
- **`apps/planning` está desconectada**: sin `__init__.py`, sin `apps.py` y fuera de `INSTALLED_APPS` (`config/settings/base.py:17-27`). El README lo admite; hoy es un módulo colgante que importa por *namespace package* (frágil).
- **Acoplamiento entre apps**: `access_control` importa `employees` y `departments` concretos; `employees` importa `attendance_credentials`. No hay regla de dependencias. `import-linter` está en dev-deps pero **sin configurar** (`pyproject.toml`), así que la arquitectura no se verifica automáticamente.

---

## Tolerancia a fallos — 5.5/10

**Bien**

- Transacción atómica de extremo a extremo en el alta (`onboard_employee.py:22`) y por intento de PIN (`assign_pin.py:44`), con test de rollback (`test_onboard_employee.py:...test_rollback_when_pin_assignment_fails`).
- Detección precisa de colisión por **nombre de constraint** de PostgreSQL en vez de capturar `IntegrityError` genérico (`assign_pin.py:22-33`) — buena práctica.
- Reintento acotado (`MAX_PIN_ATTEMPTS=100`, `assign_pin.py:41`) + `PinExhaustedError` propio.
- Defensa en profundidad: constraints DB (email único case-insensitive, exención con motivo, `employee_number`, `pin_lookup` único) + validación de password + validaciones de comando.
- Seguridad decente: PIN Argon2 + índice HMAC con pepper, `connect_timeout=5`.

**Carencias relevantes**

1. **Sin observabilidad**: cero `logging`/métricas/trazas en todo el proyecto. Un fallo solo se ve como excepción 500.
2. **`failed_attempts` y `locked_until` existen pero nadie los usa** (`credential.py:28,32`): el bloqueo por intentos fallidos no está implementado. El espacio de PIN es 10 000, así que sin lockout es fuerza-bruta viable.
3. **TOCTOU** en `assign_pin`: `exists()` y luego `create()` sin lock (`assign_pin.py:38`). La carrera la cubre el `OneToOne`, pero devuelve `IntegrityError` en vez de `PinAlreadyAssignedError`.
4. **Sin manejo de errores de dominio en bordes**: `Department.DoesNotExist` sube sin capturar (`onboard_employee.py:39`) → 500 salvo que la vista lo maneje (no hay vistas).
5. **Health check solo `live`, sin `ready` con DB** (`config/api.py:14`); no sirve para orquestadores/K8s.
6. **No hay read model/fallback ni degradación**: todo es "falla o revienta"; sin reintentos de infraestructura, sin timeouts de negocio, sin idempotencia explícita.
7. **Tooling roto**: `pytest` no está configurado con `DJANGO_SETTINGS_MODULE`, así que las 3 suites Django fallan al recolectar; `ruff` reporta 16 errores, incluido un archivo basura `pin_lookup.py` (un heredoc `cat > ...` commiteado por error) con `F821`. `mypy`/`import-linter` instalados pero sin config.

---

## Prioridades recomendadas

1. Introducir `Protocol` para `PinGenerator`, `PinHasher`, `PinLookup` e inyectarlos en `assign_pin`; idem repositorio para alta de empleado (DIP + intercambiabilidad).
2. Implementar el bloqueo usando `failed_attempts`/`locked_until` (cierra el riesgo de fuerza bruta).
3. Configurar `pytest` (`DJANGO_SETTINGS_MODULE=config.settings.testing`), contrato de `import-linter` y limpiar `pin_lookup.py` + carpetas vacías.
4. Añadir logging estructurado en servicios y un `/health/ready` que consulte la DB.
5. Unificar `EmploymentCategory`/`ShiftCategory` en un módulo de dominio compartido antes de integrar planificación.
