# Guía de solicitudes y respuestas MCP

## Flujo del equipo y del cliente

1. Administración o Consultoría crea una solicitud con fuente, responsable, fecha e instrucciones.
2. La persona responsable aporta el dato y el soporte en la plataforma o responde mediante una integración MCP con permiso `b2g:requests:respond`.
3. La respuesta MCP queda guardada con empresa, usuario, actor y evidencia opcional. La solicitud pasa a **En revisión** y permanece abierta.
4. El equipo revisa la respuesta y decide si pide una aclaración, la devuelve o la cierra como completada.

## Cierres y reaperturas

- **Completada:** solo Administración o Consultoría puede cerrar normalmente la solicitud.
- **Cerrada con pendientes:** solo Administración puede usar este cierre excepcional y debe registrar el motivo.
- **Reapertura:** Administración o Consultoría puede reabrir una solicitud cerrada; debe registrar el motivo. Luego el equipo vuelve a revisar la información y la cierra por el flujo normal.
- No se permite pasar directamente de **Cerrada con pendientes** a **Completada**; primero se reabre y queda auditado el motivo.
- El incumplimiento no bloquea el siguiente inventario; el estado y su justificación quedan visibles para seguimiento.

## Límites del MCP

El MCP puede consultar recursos autorizados, cargar evidencia, registrar actividad y responder una solicitud. Las escrituras requieren permiso separado, confirmación por operación e idempotencia; el dato queda pendiente de revisión. La herramienta MCP de respuesta no cierra, reabre ni aprueba solicitudes. Esas decisiones continúan en manos de los roles autorizados en la plataforma y se auditan con los estados anterior y nuevo.

## Estado de implementación

Esta guía describe el comportamiento del candidato apilado sobre el PR #375. El endpoint MCP autenticado, OAuth, el proveedor real de Microsoft 365 y la aceptación desde Codex y Claude Code siguen pendientes; no presentar el contrato local como servicio habilitado para clientes.
