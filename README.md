# Portal de asistencia MCR

## Asignación de turnos

En **Operación → Turnos**, abre la semana y arrastra un empleado a un turno del calendario. En móvil o con teclado también puedes seleccionar el empleado y pulsar **Asignar** en el turno. **Crear turno** permite especificar fecha, entrada y salida (requiere además el permiso `planning.add_shiftslot`). Una salida anterior a la entrada corresponde al día siguiente.

Para cambiar la modalidad o marcar una guardia, pulsa el nombre asignado en el turno. La vista por empleado conserva las asignaciones diarias previas. Mientras les falte horario aparecen al principio del día bajo **Horario pendiente**. Pulsa **Elegir horario**, selecciona el turno y guarda el día. El presencial ordinario usa automáticamente 08:00 a 17:00 de lunes a viernes. El calendario muestra ese bloque cada día hábil. Home Office y guardias conservan sus horarios específicos. Al trasladarla a otro turno del mismo día se conserva su modalidad y guardia. «Sin turno» en la vista por empleado libera ese día.

En Reservas y Atención al Cliente (también registrado como «Atención a Clientes») se puede elegir Presencial o Home Office. Marcar Guardia selecciona Home Office y permite cambiar a Presencial. Los demás departamentos admiten turnos presenciales. La categoría laboral del empleado es independiente de esta regla.

El acceso requiere el permiso Django `planning.assign_shifts`. El formulario usa el alcance de empleados existente. La selección de centro y la validación de GPS corresponden al marcaje, separado de esta asignación semanal.

Para comprobar el proyecto, ejecuta `.venv/bin/python -m pytest` con la base de pruebas PostgreSQL configurada.

## Marcaje de asistencia

En **Operación → Asistencia**, inicia sesión con la cuenta del empleado, indica su PIN y registra la entrada o la salida del turno que aparece en pantalla. La hora se registra en el servidor y se muestra en la zona de Mérida. Un turno nocturno conserva la fecha de inicio aunque la salida ocurra al día siguiente. Los reenvíos no cambian la hora registrada.

El portal admite el marcaje durante la fecha asignada. En turnos nocturnos, admite la entrada hasta la hora programada de salida y permite cerrar una jornada iniciada durante el día siguiente. Tras cinco PIN incorrectos, el portal bloquea esa credencial durante 15 minutos.

Para presencial, selecciona un centro autorizado y permite la ubicación en el navegador. La geolocalización requiere HTTPS salvo en `localhost`. Home Office permite entrada y salida con PIN sin solicitar ubicación. El historial personal muestra los últimos 60 marcajes.

Después de aplicar `manage.py migrate`, un operador puede configurar centros con `manage.py attendance_center`. Al crear un centro, proporciona su nombre, `--latitude` y `--longitude` con las coordenadas reales. `--authorize NUMERO` y `--revoke NUMERO` agregan o retiran acceso y se pueden repetir. Para operar sobre un centro existente, basta con identificarlo por nombre. El radio y la precisión máxima vienen configurados en 10 m y pueden ajustarse con `--radius METROS` y `--max-accuracy METROS`. Usa `--status inactive` para deshabilitar un centro o `--status active` para reactivarlo.

## Cambios de turno e incidencias

**Operación → Cambios de turno** muestra quién hizo cada asignación, modificación o retiro desde el calendario y desde la vista por empleado. El historial muestra el estado anterior y el nuevo, incluidos horario, modalidad y guardia. Está disponible para quienes pueden asignar turnos y se limita a los empleados de su alcance. El registro empieza con esta implementación.

**Solicitudes → Justificaciones** detecta el retardo si la entrada es posterior al inicio asignado. Las faltas sin entrada y las salidas sin registro aparecen una vez que pasa la hora de salida programada, que en una jornada nocturna corresponde al día siguiente. Para un administrativo presencial con horario ordinario de 08:00, una entrada desde las 08:30 genera una falta justificable y conserva la hora de entrada.

Al enviar el motivo, el portal guarda la incidencia con el turno correspondiente. La jefatura abre **Mi equipo** y puede justificarla o rechazarla indicando el motivo del rechazo. El jefe inmediato tiene prioridad. Si el empleado no tiene jefe asignado, puede resolver el supervisor designado de su departamento que tenga el rol de Jefe de departamento. El portal conserva la decisión, el usuario que la tomó y su fecha, junto con el marcaje original.

## Vacaciones, permisos y aprobaciones

En **Solicitudes → Vacaciones** el empleado consulta su saldo (**disponibles**, **en trámite** y **utilizados**), registra solicitudes por rango de fechas y revisa sus movimientos de saldo. El conteo de vacaciones considera días hábiles (lunes a viernes) excluyendo días festivos activos y suma cualquier fin de semana con turno asignado. En **Solicitudes → Permisos** registra permisos por tipo y rango de días calendario sin afectar el saldo de vacaciones. No se permiten traslapes entre solicitudes activas.

El flujo de aprobación es lineal y auditable: **Solicitud enviada → Autorización de jefatura → Visto bueno de dirección → Aprobada con notificación automática a RH**. El jefe inmediato tiene prioridad; si no hay jefe asignado, resuelve el supervisor departamental con rol `Jefe de departamento`. El visto bueno corresponde a usuarios con rol `Director` (o permiso `leaves.director_approve_leaverequest`). Ningún usuario puede aprobar su propia solicitud y todo rechazo exige motivo.

Al enviar vacaciones, los días pasan de **disponibles** a **en trámite** (`RESERVE`); al aprobar dirección se descuentan a **utilizados** (`CONSUME`); al rechazar o cancelar en trámite se liberan (`RELEASE`); y al cancelar una solicitud ya aprobada se reembolsan a **disponibles** (`REFUND`) emitiendo una nueva notificación a RH. El empleado puede cancelar solicitudes pendientes en cualquier momento y aprobadas antes de su fecha de inicio; Recursos Humanos puede cancelar solicitudes aprobadas en cualquier momento y marcar notificaciones como enteradas desde **Solicitudes → Aprobaciones**.

Después de ejecutar `manage.py migrate` y `manage.py seed_roles`, Recursos Humanos puede consultar y ajustar saldos en **Solicitudes → Aprobaciones → Saldos de vacaciones** o desde consola con `manage.py vacation_balance --employee NUMERO --days DIAS --actor CORREO --note "MOTIVO"`.

## Dashboard, reportes y configuración

El **Dashboard** (`/dashboard/`) muestra un resumen adaptado al rol del usuario autenticado: asistencia del día (propia y del equipo/alcance), incidencias recientes, justificaciones pendientes, solicitudes de vacaciones/permisos por resolver según etapa (Jefatura, Dirección o avisos a RH) y saldo de vacaciones.

En **Gestión → Reportes** (`/gestion/reportes/`), jefes con equipo, Dirección, Recursos Humanos y administradores consultan reportes consolidados por periodo (hasta 93 días) y departamento, con exportación a CSV. Los subtotales por departamento y el total general se calculan directamente a partir del detalle de cada empleado (turnos, entradas, salidas, jornadas completas, modalidad, guardias, retardos, faltas, salidas sin registro, justificaciones y días de vacaciones/permisos aprobados dentro del periodo).

Los administradores cuentan además con:
- **Gestión → Roles y permisos** (`/gestion/roles/`): alta y edición de permisos por rol, sincronización de roles base y asignación de roles a usuarios.
- **Gestión → Configuración** (`/gestion/configuracion/`): parámetros operativos vigentes en tiempo real (horario presencial ordinario, corte administrativo de falta, intentos y bloqueo de PIN, radio y precisión GPS por defecto), calendario de días festivos y administración de centros de trabajo (incluida la autorización de empleados presenciales).

## Operación, carga con RH y despliegue a producción

- Festivos oficiales de México (LFT Art. 74): `.venv/bin/python manage.py seed_mx_holidays --year 2026`.
- Auditoría previa de datos reales con RH: `.venv/bin/python manage.py audit_hr_readiness --year 2026 --strict`.
- Comprobaciones de producción (`check --deploy`, migraciones, estáticos): `./scripts/ops/deploy_check.sh`.
- Respaldo, restauración y simulacro de recuperación en PostgreSQL: `./scripts/ops/backup_postgres.sh`, `./scripts/ops/restore_postgres.sh` y `./scripts/ops/verify_backup_restore.sh`.
- Health checks: `GET /api/v1/health/live` y `GET /api/v1/health/ready` (valida conexión a PostgreSQL). Consulta el runbook completo en [docs/despliegue-produccion.md](docs/despliegue-produccion.md).



