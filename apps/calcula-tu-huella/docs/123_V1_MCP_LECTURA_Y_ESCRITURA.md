# V1.0: MCP de lectura y escritura

**Estado:** contrato MCP local con autorización de membresía, idempotencia persistente, auditoría mínima, resumen de uso y adaptador SQLAlchemy de fuentes, documentos, actividad y respuestas; sin endpoint expuesto, conexión activa a cuentas, facturación habilitada ni despliegue.

## Corte técnico verificado en el código actual

- La app tiene una API REST para listar fuentes (`GET /api/v1/sources`) y recibir actividad (`POST /api/v1/activity-data`), con una clave ligada a una organización.
- El API REST todavía no expone un endpoint MCP remoto. Sí existe un contrato de herramientas MCP ejecutable en memoria (`app/mcp_contract.py`); por ahora no tiene negociación mediante HTTP ni conexión comercial desde clientes.
- La clave REST identifica una integración de organización, pero hoy no define permisos por herramienta, usuario, tipo de operación o recurso. No se debe reutilizar como autorización completa del MCP.
- El API actual no busca ni lee documentos y no ofrece carga de evidencias o respuesta a solicitudes desde esa integración.
- `UsageCounter` guarda snapshots mensuales de usuarios, sedes, inventarios y almacenamiento; no es un ledger de consumo de MCP ni registra tokens por operación.

El primer conector priorizado por el propietario es **Microsoft 365: SharePoint/OneDrive y Outlook**. Además, cada empresa debe poder elegir su propio cliente LLM compatible con MCP, empezando por Codex y Claude Code. La identidad corporativa podrá venir de cualquier proveedor compatible con OIDC que la organización configure; B2G no debe depender de un proveedor único. La cuenta y el proveedor de inferencia pertenecen a la empresa: B2G no exige que el cliente entregue sus claves de OpenAI o Anthropic. El cliente se conecta al servidor MCP de B2G por HTTPS y autoriza a un usuario de su organización mediante OAuth; Microsoft 365 se autoriza aparte, desde B2G y solo para los sitios, carpetas o buzones permitidos. El cliente LLM nunca recibe acceso directo a la base de B2G ni las credenciales de Microsoft. En desarrollo local se puede usar un transporte local; para el servicio comercial multiempresa, el objetivo es un endpoint HTTPS autenticado. En este turno no se conectan cuentas ni se solicitan credenciales.

## Resultado esperado

Cada empresa podrá conectar sistemas que autorice para consultar información, localizar documentos de soporte —incluidas facturas— y, con permisos de escritura, cargar documentos y avanzar tareas del proceso de huella desde el MCP.

## Capacidades

- **Lectura:** consultar fuentes, periodos, solicitudes, actividades, estados de revisión y documentos disponibles dentro de la organización autenticada.
- **Búsqueda documental:** buscar facturas y otros soportes únicamente en conectores y carpetas que el cliente autorice; devolver metadatos y candidatos con referencia a origen, fecha y empresa. La coincidencia automática propone; no certifica ni aprueba el documento.
- **Escritura:** subir documentos, registrar o completar datos de actividad y asociar evidencia a un registro cuando el usuario o la integración tenga ese permiso. Permitir responder solicitudes y avanzar estados operativos de acuerdo con la matriz de roles.
- **Acciones sensibles:** aprobar datos o factores, cerrar excepciones, reabrir solicitudes cerradas y emitir exportaciones definitivas siguen sujetas a permisos y confirmación humana del rol competente. El MCP no puede elevar permisos ni convertir una carga en aprobación.

## Controles y aceptación

1. Toda llamada se autentica y autoriza por organización, usuario, herramienta y operación. Para identidad OIDC, el issuer y subject del token verificado se enlazan explícitamente con un usuario y una organización interna; no se aceptan `organization_id` o `user_id` arbitrarios emitidos por el proveedor. El autorizador SQLAlchemy vuelve a comprobar usuario, membresía y capacidad del rol en cada llamada. El servidor falla cerrado si no se inyecta.
2. Cada escritura deja actor, organización, herramienta, recurso, momento, resultado y referencia al origen en la auditoría. Las operaciones de carga y creación reciben una clave de idempotencia; el backend debe guardarla con ámbito de empresa, actor y herramienta, y devolver el resultado previo o un conflicto ante un reintento incompatible.
3. Los archivos se validan por tipo, tamaño, malware y asociación; la carga queda en estado de revisión y nunca aprueba automáticamente el soporte ni la actividad.
4. Las credenciales de conectores se revocan y rotan sin exponer secretos al modelo, a logs ni a respuestas de herramientas. El cliente puede desconectar un sistema y consultar el historial de acceso.
5. Pruebas de aceptación cubren lectura y escritura autorizadas, denegación por rol, aislamiento multiempresa, carga duplicada, auditoría, revocación, errores/reintentos y confirmación antes de acciones sensibles.
6. La misma suite de aceptación se recorre desde Codex y Claude Code, primero en lectura y luego con permisos de escritura limitados: el cliente debe mostrar quién/qué empresa autoriza, pedir confirmación para cada carga o envío y devolver el estado pendiente de revisión. La confirmación booleana que ve el servidor no sustituye la aprobación humana ni demuestra por sí sola consentimiento; la integración cliente/servidor debe verificarlo como parte del flujo OAuth y de llamadas sensibles.

## Medición y cobro

Registrar cada operación por empresa, instalación/conector, herramienta, actor, resultado y periodo. Medir llamadas, bytes/documentos y los contadores efectivamente informados por los servicios externos. No inferir tokens a partir del tamaño del JSON o del archivo.

Hay una distinción técnica para el cobro: si un cliente conecta un MCP a un asistente/modelo que corre fuera de Back 2 Green, el servidor MCP no necesariamente ve los tokens de entrada/salida de ese modelo. Para cobrar tokens exactos se requiere ejecutar el modelo mediante un servicio propio o recibir telemetría verificable del proveedor. Hasta decidirlo, el ledger registra consumo observable del MCP y cualquier token informado por una fuente confiable, separado de la facturación. Tarifas, saldo/prepago, corte y suspensión requieren decisión comercial y legal aparte.

## Brechas contra la base existente

La integración actual puede seguir coexistiendo con MCP durante la transición. Antes de habilitar escrituras MCP para empresas, hace falta una identidad autenticada con permisos mínimos por herramienta, separar claves/API REST de autorizaciones OAuth, adaptar la carga a la validación documental existente, y auditar tanto acceso como escrituras. La integración no puede asignar estado de aprobado ni ejecutar acciones reservadas a Administración o Revisor.

## Incrementos de implementación

1. **Contrato local sin credenciales:** servidor MCP con herramientas tipadas y conector falso; verificar protocolo, esquemas, errores, aislamiento por empresa, confirmación por operación y paso de claves de idempotencia al backend con fixtures sintéticos. La candidata incluye `SQLAlchemyMCPIdempotencyStore`, clave única por empresa/usuario/actor/herramienta, hash de solicitud, reproducción de respuestas terminadas, rechazo de reuso con contenido distinto y bloqueo de reintentos cuyo resultado quedó incierto. El backend de dominio todavía debe aplicar la clave en su transacción.
2. **Autorización y auditoría:** se añadió una comprobación de usuario y membresía activa en cada llamada y un auditor inyectable que falla cerrado si no está configurado. `mcp_operation_audits` conserva herramienta, empresa, actor, resultado, duración, tamaños y hash de clave; no guarda consultas, notas, respuestas ni archivos. `SQLAlchemyMCPUsageReader` resume métricas observables por tenant y periodo; no inventa tokens ni habilita facturación. El adaptador SQLAlchemy aplica separación por empresa y reglas de escritura; actividades quedan “En revisión”, evidencia se valida y almacena, y respuestas quedan registradas sin cerrar solicitudes. `DataRequestResponse` guarda respuesta append-only con usuario/actor/evidencia opcional. La migración `0038` añade una tabla de vínculo por issuer+subject y un resolvedor que rechaza issuer/subject sin mapeo activo; el resolvedor puede recibir cualquier issuer OIDC HTTPS validado por el verificador inyectado. Esta base local aún requiere flujo administrativo de alta/revocación y composición completa del servidor remoto.
3. **Lectura Microsoft 365:** buscar metadatos y documentos autorizados en SharePoint/OneDrive y mensajes de Outlook; devolver candidatos con vínculo de origen, periodo y razones de coincidencia. El resultado es sugerencia, no validación del soporte.
4. **Escritura documental:** cargar el archivo elegido al repositorio de la empresa con validación, hash, clasificación de fuente/periodo, idempotencia y estado pendiente de revisión.
5. **Avance operativo permitido:** crear/completar actividad y responder solicitudes según los permisos delegados; rechazar aprobación, cierre sensible y exportación definitiva. Dejar confirmación humana cuando una acción vaya a cambiar registros o compartir información.
6. **Medición auditable:** ledger por llamada/operación, con unidades externas observables. Mantener los contadores de plan separados y decidir modelo de cobro cuando exista una fuente fiable de tokens y aprobación comercial/legal.

**Siguiente entrega de ingeniería:** incremento 1, aislado y sin llamadas externas. No se atribuye avance funcional comercial hasta que pase los gates de seguridad, aislamiento, pruebas de contrato e integración descritos arriba.

### Corte local de idempotencia persistente

- La migración candidata `20261219_0035` crea el registro de idempotencia; `20261220_0036` añade auditoría MCP con índices por empresa, usuario, herramienta, resultado y fecha. Ambas conservan historial en downgrade.
- La cadena migratoria se aplicó en SQLite temporal y aislada desde la base vacía hasta `20261220_0036`, que queda como head de este checkout.
- Se agregaron pruebas de replay entre instancias del almacén, rechazo de contenido cambiado, aislamiento por actor, bloqueo de escrituras sin almacén y reconciliación explícita después de un resultado incierto.
- Se añadió autorización SQLAlchemy de usuario/membresía/rol por llamada y pruebas para membresía revocada, usuario inactivo, tenant cruzado, capacidad insuficiente y fallo cerrado sin autorizador.
- En este bloque, **42 pruebas combinadas** de MCP y arquitectura pasaron y la regresión completa pasó **304 pruebas en 210.54 s**, con una advertencia deprecada existente de Starlette/AnyIO. La cadena de migraciones vacía SQLite llegó a `20261220_0037`; `git diff --check` pasó.
- La vista “Datos y evidencias” ya muestra las respuestas MCP asociadas a cada solicitud, con actor y evidencia opcional; el estado sigue abierto/en revisión.
- No está montado un servidor MCP en la aplicación web ni existe OAuth de producción; el adaptador documental solo tiene una interfaz, no Microsoft Graph real. No se hicieron llamadas a Microsoft 365, Codex ni Claude Code. Por tanto, este corte sigue siendo infraestructura local verificable, no una integración comercial habilitada.
- La migración depende de `20261218_0034`, que a su vez depende de `20261217_0033`; la colisión conocida de esa `0033` con el trabajo de ROE/RUA debe reconciliarse antes de integrar ambas ramas o publicar la cadena.

## Nota de implementación MCP

El runtime actual es Python 3.12 con FastAPI. El SDK oficial de Python para MCP (línea v2) requiere Python 3.11+ y permite montar el transporte **Streamable HTTP** como aplicación ASGI dentro de una app existente. Es el candidato técnico para el adaptador; la implementación debe fijar una versión concreta en dependencias y validar explícitamente DNS rebinding, allowlist de host/origen y límite de cuerpo. La configuración segura para localhost no debe trasladarse a un dominio público sin ajustar esa allowlist.

Referencias oficiales consultadas: [instalación del SDK Python](https://py.sdk.modelcontextprotocol.io/get-started/installation/), [montaje ASGI](https://github.com/modelcontextprotocol/python-sdk/blob/main/docs/run/asgi.md) y [migración a SDK v2](https://py.sdk.modelcontextprotocol.io/migration/).

## Despliegue por etapas

1. Contrato de herramientas y pruebas con datos sintéticos, incluyendo lectura y escrituras aisladas en un tenant de prueba.
2. Piloto con un conector autorizado, permisos mínimos y revisión humana de documentos sugeridos.
3. Ampliación de conectores tras aceptar seguridad, trazabilidad, límites de uso, recuperación ante fallos y experiencia de autorización.

**Fuera de alcance de este registro:** conectar cuentas reales, recuperar credenciales, configurar cobros, automatizar aprobaciones o desplegar el servicio.

## Incremento local: federación de identidades OIDC

- La tabla `mcp_external_identities` vincula un `issuer + subject` OIDC verificado a una organización y usuario internos. La restricción única impide mapear la misma identidad externa a dos usuarios distintos.
- `SQLAlchemyMCPExternalIdentityResolver` acepta cualquier issuer HTTPS validado por el `TokenVerifier` que compone el servidor y solo devuelve una identidad con vínculo activo. El resolvedor ignora claims externos `organization_id` y `user_id`; los permisos y la membresía se vuelven a comprobar con el autorizador local en cada herramienta.
- `build_mcp_server(..., identity_resolver=...)` ya admite esa ruta de resolución. Se conserva la resolución por claims para fixtures/local legacy; una composición remota multiempresa debe inyectar el resolvedor OIDC y no usar el modo legacy.
- La migración candidata `20261221_0038` llega a head desde una base SQLite vacía. Prueba sintética confirma aislamiento por issuer y rechazo de identidad no vinculada.
- Esto no implementa descubrimiento OIDC, configuración administrativa de proveedores por organización, autorización/consentimiento OAuth interactivo, revocación de sesiones, ni endpoint MCP remoto. No se conectó Codex, Claude ni Microsoft 365.
