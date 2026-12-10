# Asignación semanal por empleado

En Operación → Turnos, elegir empleado y semana, asignar modalidad por día y marcar guardias en Reservas y Atención al Cliente. El departamento proviene del alta del empleado. Cada día se guarda por separado.

- Centralizar en planning/domain/modality.py la elegibilidad por departamento y probar las variantes del nombre que existen en el catálogo.
- Registrar la asignación diaria con una restricción única por empleado y fecha. El formulario valida modalidad, guardia, permiso y alcance sobre el empleado antes de guardar.
- Conectar la pantalla con el sidebar. Comprobar en Chromium el valor inicial de una guardia, su cambio a presencial, la persistencia y la vista de un empleado de otro departamento.
- Ejecutar la suite sobre PostgreSQL temporal y aplicar la migración en desarrollo.
