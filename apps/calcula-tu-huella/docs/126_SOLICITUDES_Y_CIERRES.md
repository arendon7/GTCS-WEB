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

## Verificación de la candidata local · 20 de diciembre de 2026

Con Python 3.12, una base aislada provista por los fixtures de pytest y sin usar el script que borra `instance/test_repository.db`, pasaron **34 pruebas** para cierres y reapertura, ambas rutas de importación, el contrato MCP de lectura/escritura y la semilla sintética aislada de Horizonte Claro. Resultado: `34 passed`, una advertencia deprecada de Starlette/AnyIO. `git diff --check` también pasó antes de registrar este resultado. Esto verifica la candidata local; no certifica integración en `main`, aceptación, interfaz móvil, PostgreSQL ni despliegue.

## Verificación focal posterior

En una ejecución focal adicional de esta candidata pasaron **5 pruebas**: reapertura de solicitudes completadas por roles autorizados, bloqueo de cierre por Cliente, cierre excepcional exclusivo de Administración, reapertura de solicitudes cerradas con pendientes y protección contra cierre/reapertura automática al aplicar lotes. Resultado: `5 passed`, una advertencia deprecada existente de Starlette/AnyIO. No se repitió la regresión completa. El test del contrato MCP no pudo recolectarse en este entorno porque `mcp==2.3.0` no está instalado y el índice de paquetes no era accesible; ese gate sigue pendiente.

Después se ejecutaron completos `tests/test_v029_operational_imports.py` y `tests/test_v0454_first_inventory.py`: **16 passed**, una advertencia deprecada existente de Starlette/AnyIO. Los dos comandos focales acumularon 21 ejecuciones; una prueba (`test_v029_apply_never_auto_closes_or_reopens_data_requests`) se repitió, por lo que fueron **20 pruebas distintas**. Esto amplía la evidencia local; no sustituye aceptación ni integración/CI en `main`.

## Regresión completa posterior · 20 de diciembre de 2026

Con las dependencias fijadas por `requirements.txt` y `requirements-dev.txt` instaladas en un entorno temporal aislado, la suite completa de esta candidata pasó **284 pruebas en 200.47 s**, con una advertencia deprecada existente de Starlette/AnyIO. Esto vuelve a ejecutar las rutas de solicitudes, importación, MCP, semilla sintética y los límites de tamaño del middleware CSRF. La prueba MCP cubre Streamable HTTP con identidades sintéticas y separación por organización, sin representar un endpoint expuesto de la aplicación ni una conexión real desde Codex o Claude Code. El test CSRF cubre una ruta multipart FastAPI representativa; falta probar las rutas reales de carga. El resultado es solo para este checkout local: aún falta CI sobre un candidato remoto, integración en `main`, aceptación de producto y revisión visual.
