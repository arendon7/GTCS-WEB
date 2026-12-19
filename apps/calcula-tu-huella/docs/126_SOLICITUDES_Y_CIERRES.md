# Solicitudes de información: cierre y reapertura

## Estados terminales

- **Completado:** Administración o Consultoría cierra cuando la respuesta resuelve la solicitud.
- **Cerrada con pendientes:** solo Administración puede cerrar excepcionalmente. Debe registrar un motivo; el estado mantiene visible que hay información pendiente y no convierte una brecha en dato resuelto.
- La persona Cliente puede actualizar el avance de la solicitud, pero no cerrarla como completada ni usar el cierre excepcional.
- Al reabrir una solicitud cerrada, Administración o Consultoría debe indicar el motivo; Cliente ve el estado sin controles de reapertura.

## Reapertura

Si llega información nueva después del cierre, Administración o Consultoría puede reabrir la solicitud y devolverla a un estado activo. La fecha de cierre se limpia y la bitácora conserva el estado anterior, el nuevo estado, el actor y el motivo obligatorio. Cliente no puede reabrir directamente. No se puede pasar directamente de **Cerrada con pendientes** a **Completado**: primero se reabre con motivo y luego el equipo cierra nuevamente tras revisar la información recibida.

## Aplicación de cargas

Aplicar un lote puede mover una solicitud abierta a **En revisión** cuando la fuente alcanza la cobertura disponible, o dejarla **En curso** si aún falta cobertura. No completa solicitudes automáticamente: el equipo debe revisar la respuesta y cerrarla. Las solicitudes **Completado** y **Cerrada con pendientes** no cambian ni se reabren por la aplicación de un lote. Cada avance automático a revisión queda registrado en auditoría con el lote que lo originó.

## Controles de cumplimiento

Marcar un control como **No aplica** exige una justificación en las notas. La interfaz lo anuncia antes de guardar y el servidor rechaza notas vacías. Esto permite una excepción explicada sin convertirla en una casilla vacía ni una omisión silenciosa.

## Evidencia de aceptación

Las pruebas de aplicación comprueban que Cliente no puede cerrar o reabrir y ve el estado sin controles engañosos; que el cierre excepcional está limitado a Administración y requiere motivo; que Consultoría y Administración pueden reabrir con motivo; que una solicitud cerrada con pendientes debe reabrirse antes de completarse; y que la bitácora distingue `CERRAR_CON_PENDIENTES` de `REABRIR`. La prueba del control **No aplica** verifica rechazo sin motivo y guardado con justificación.

Estas reglas describen comportamiento de la candidata local. La aceptación de producto, la integración en `main` y el despliegue se gestionan como gates separados.
