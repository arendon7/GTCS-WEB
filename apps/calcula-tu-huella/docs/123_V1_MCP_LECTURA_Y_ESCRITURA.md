# V1.0: MCP de lectura y escritura

**Estado:** alcance solicitado; diseño por implementar y validar. No implica conexión activa a cuentas, facturación habilitada ni despliegue.

## Resultado esperado

Cada empresa podrá conectar sistemas que autorice para consultar información, localizar documentos de soporte —incluidas facturas— y, con permisos de escritura, cargar documentos y avanzar tareas del proceso de huella desde el MCP.

## Capacidades

- **Lectura:** consultar fuentes, periodos, solicitudes, actividades, estados de revisión y documentos disponibles dentro de la organización autenticada.
- **Búsqueda documental:** buscar facturas y otros soportes únicamente en conectores y carpetas que el cliente autorice; devolver metadatos y candidatos con referencia a origen, fecha y empresa. La coincidencia automática propone; no certifica ni aprueba el documento.
- **Escritura:** subir documentos, registrar o completar datos de actividad y asociar evidencia a un registro cuando el usuario o la integración tenga ese permiso. Permitir responder solicitudes y avanzar estados operativos de acuerdo con la matriz de roles.
- **Acciones sensibles:** aprobar datos o factores, cerrar excepciones, reabrir solicitudes cerradas y emitir exportaciones definitivas siguen sujetas a permisos y confirmación humana del rol competente. El MCP no puede elevar permisos ni convertir una carga en aprobación.

## Controles y aceptación

1. Toda llamada se autentica y autoriza por organización, usuario, herramienta y operación; los identificadores de otra empresa no permiten leer ni modificar sus recursos.
2. Cada escritura deja actor, organización, herramienta, recurso, momento, resultado y referencia al origen en la auditoría. Las operaciones de carga y creación son idempotentes o detectan duplicados.
3. Los archivos se validan por tipo, tamaño, malware y asociación; la carga queda en estado de revisión y nunca aprueba automáticamente el soporte ni la actividad.
4. Las credenciales de conectores se revocan y rotan sin exponer secretos al modelo, a logs ni a respuestas de herramientas. El cliente puede desconectar un sistema y consultar el historial de acceso.
5. Pruebas de aceptación cubren lectura y escritura autorizadas, denegación por rol, aislamiento multiempresa, carga duplicada, auditoría, revocación, errores/reintentos y confirmación antes de acciones sensibles.

## Medición y cobro

Registrar uso por empresa, conector, herramienta y operación, incluyendo unidades de consumo necesarias para diseñar cobro por tokens. La medición debe poder auditarse y mostrar límites y consumo al cliente. Cobro efectivo, tarifas, saldo/prepago y suspensión por agotamiento requieren decisión comercial y legal aparte; no forman parte de la primera conexión de prueba.

## Despliegue por etapas

1. Contrato de herramientas y pruebas con datos sintéticos, incluyendo lectura y escrituras aisladas en un tenant de prueba.
2. Piloto con un conector autorizado, permisos mínimos y revisión humana de documentos sugeridos.
3. Ampliación de conectores tras aceptar seguridad, trazabilidad, límites de uso, recuperación ante fallos y experiencia de autorización.

**Fuera de alcance de este registro:** conectar cuentas reales, recuperar credenciales, configurar cobros, automatizar aprobaciones o desplegar el servicio.
