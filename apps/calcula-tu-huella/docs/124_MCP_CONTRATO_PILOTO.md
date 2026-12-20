# Contrato MCP ejecutable · primer corte

## Estado

El contrato local ya incluye autorización de membresía en cada llamada, persistencia de idempotencia para escrituras y auditoría mínima de uso. Sigue sin endpoint MCP montado, proveedor OAuth de producción, backend de dominio enlazado a las rutas MCP ni conector Microsoft Graph. No hay conexión real desde Codex o Claude Code ni cobro. El servidor no está expuesto desde la app.

## Requisito de producto confirmado · 20 de diciembre de 2026

Cada empresa debe poder conectar su propio cliente LLM compatible con MCP. Codex y Claude Code son los primeros clientes previstos. Desde el cliente LLM se deben poder consultar fuentes y documentos, cargar evidencias, registrar actividad y responder solicitudes; las escrituras requieren scopes separados y dejan el dato pendiente de revisión. El LLM nunca aprueba datos, evidencia o factores, ni cierra excepciones. La identidad del cliente LLM pertenece a la empresa; B2G autentica y autoriza el acceso a sus propios recursos por organización, actor, herramienta y operación. La conexión a Microsoft 365 es un conector de datos aparte y solo busca en ubicaciones que la empresa autorice.

Esta confirmación es alcance de V1.0, no evidencia de integración comercial. Codex y Claude Code se conectarán como clientes MCP al servicio de Back 2 Green y usarán el modelo y la suscripción que cada empresa ya administra. La auditoría de Back 2 Green puede medir llamadas, actor, herramienta, resultado, latencia y tamaños de solicitud/respuesta. No puede inferir tokens de inferencia del proveedor: cobrar tokens requiere telemetría verificable del proveedor o un proxy de inferencia controlado y aprobado por la empresa.

## Conexión desde el LLM elegido por la empresa

La empresa conecta su propio cliente LLM al endpoint HTTPS MCP de B2G. Codex y Claude Code son los primeros objetivos de compatibilidad; el modelo, proveedor y cuenta de inferencia los administra la empresa. B2G no recibe por esta conexión las credenciales del proveedor LLM. La autorización MCP identifica al usuario y a la organización en B2G; la autorización del conector Microsoft 365 es aparte y limita qué ubicaciones y buzones puede consultar B2G. El modelo no obtiene acceso directo a la base de datos, a Microsoft 365 ni a credenciales de esos servicios.

Cuando el endpoint OAuth esté implementado, la guía de instalación para clientes puede partir de estos ejemplos con una URL de ejemplo que debe reemplazarse por la dirección real del entorno:

**Codex CLI** (agregar y verificar el servidor):

```sh
codex mcp add back2green --url https://b2g.example.com/mcp
codex mcp list
```

Completar el inicio de sesión OAuth que solicite el cliente y comprobar que aparezcan las herramientas autorizadas. La URL es ilustrativa; solo se debe usar la URL oficial del entorno de B2G.

**Claude Code:**

```sh
claude mcp add --transport http back2green https://b2g.example.com/mcp
```

Después, iniciar Claude Code, abrir `/mcp` y completar la autorización OAuth del servidor. Confirmar el estado con `claude mcp list`.

Estos son ejemplos de instalación, no prueban que el endpoint actual acepte OAuth. En el corte actual no hay endpoint montado en esta aplicación ni aceptación real desde ninguno de los dos clientes; no repartir claves API compartidas como sustituto de esa autenticación. El primer piloto debe comprobar que el mismo endpoint aplica los mismos permisos y controles desde ambos clientes y que cada empresa autoriza solo su propio acceso.

## Herramientas de contrato

| Herramienta | Permiso | Comportamiento esperado |
| --- | --- | --- |
| `list_emission_sources` | `b2g:read` | Lista fuentes de la organización autenticada. |
| `search_enterprise_documents` | `b2g:read` | Busca metadatos en SharePoint, OneDrive u Outlook autorizados. |
| `upload_evidence` | `b2g:evidence:write` | Copia un documento identificado por referencia opaca solo con confirmación para esa carga y una clave de idempotencia; queda pendiente de revisión. |
| `submit_activity` | `b2g:activity:write` | Crea actividad solo con confirmación de ese registro y una clave de idempotencia; queda para revisión y no permite aprobar ni calcular. |
| `respond_to_information_request` | `b2g:requests:respond` | Envía una respuesta confirmada con clave de idempotencia a una solicitud; no la cierra. |

Organización, `user_id` interno de Back 2 Green y actor externo vienen del token verificado, nunca de argumentos del modelo. Todas las llamadas al backend reciben esa identidad y deben comprobar de nuevo que el usuario esté activo, tenga membresía y capacidad vigentes y que inventario, fuente, documento y solicitud pertenezcan a su organización. No se acepta URL remota arbitraria para buscar o cargar archivos.

## Guardas y composición pendiente

- Solo se admite issuer y recurso HTTPS; el SDK comprueba que el token se emitió para este recurso.
- Al montar Streamable HTTP hay que configurar host/origin allowlist, DNS-rebinding, CORS solo si se usa navegador y tamaño máximo de carga. El `lifespan` de FastAPI debe iniciar el gestor de sesiones MCP.
- El proveedor OAuth debe entregar permisos cortos y verificables por herramienta. El token del cliente no puede elevar a Administración o Revisor.
- El código de este corte vive en `app/mcp_contract.py`; `requirements-dev.txt` fija `mcp==2.3.0` solo para este contrato y sus pruebas. Se añade la dependencia de producción al montar el endpoint autenticado.
- `tests/test_mcp_contract.py` ejercita las cinco herramientas mediante el cliente SDK en memoria: lectura de fuentes, búsqueda documental sintética, carga, creación de actividad y respuesta a solicitud. También conecta por Streamable HTTP a un servidor ASGI sintético: dos tokens de lectura reciben datos de organizaciones distintas, el token con permiso escribe evidencia con confirmación, y la misma carga se rechaza para lectura solamente o sin confirmación antes de llegar al backend. Cubre además rechazo de periodos inválidos.
- La confirmación se envía por operación (`confirm_upload`, `confirm_submit`, `confirm_reply`) y no amplía scopes ni permisos. Es una guarda del contrato MCP, no prueba criptográfica de quién pulsó confirmar; la aceptación desde Codex y Claude debe verificar que ambos clientes soliciten confirmación del usuario antes de estas llamadas.
- Cada escritura requiere una clave de idempotencia con formato acotado, que el contrato pasa al backend junto con la empresa y el actor verificados. El backend de aplicación todavía debe persistir esa clave por ámbito y garantizar resultado estable en reintentos; el corte in-memory no demuestra deduplicación persistente.
- `mcp_operation_audits` registra empresa, usuario, actor LLM, herramienta, resultado, duración, tamaños y hash de la clave de idempotencia. No conserva consultas, notas, respuestas ni documentos. Estos datos habilitan métricas de uso por empresa y soporte; no equivalen a tokens facturables.
- `SQLAlchemyMCPUsageReader` resume llamadas, errores, bytes y duración media por empresa y rango UTC; excluye otros tenants y devuelve explícitamente `model_tokens: null` y `billing_enabled: false`.
- El auditor se inyecta al componer el servidor y el contrato falla cerrado si falta. Los tests usan un auditor sintético en memoria; la migración crea la tabla persistente. La UI de administración, retención configurable, exportación de auditoría y límites de uso por plan aún no están implementados.
- El bloque MCP local más reciente pasó **17 pruebas focales** (contrato, idempotencia, auditoría y resumen de uso). La migración vacía SQLite llegó a `20261220_0036` como head; `git diff --check` pasó. No se repitió la suite completa en este bloque.
- La prueba Streamable HTTP usa dos tokens sintéticos y un backend de prueba; no prueba OAuth integrado, conexión desde las aplicaciones Codex o Claude Code, ni backend de base de datos, conector Microsoft real, auditoría persistente, malware scanning o idempotencia. Esos gates siguen pendientes.
- La aceptación deberá ejecutar los ejemplos anteriores con dos organizaciones sintéticas y verificar el mismo contrato desde Codex y Claude Code. Un cliente con solo lectura debe fallar al intentar cargar evidencia; un cliente con permiso de escritura podrá subir y enviar el registro a revisión, nunca aprobarlo.

## Siguiente orden de ingeniería

1. Backend de aplicación que reusa las validaciones existentes y aplica separación de empresa en cada operación; conectar la nueva auditoría y transacciones idempotentes con los side effects.
2. Adaptador OAuth 2.1 de la plataforma y credenciales de integración con scopes administrables, revocación y expiración.
3. Adaptador Microsoft Graph para búsqueda de facturas/soportes y carga controlada a SharePoint/OneDrive/Outlook según permisos acordados.
4. Pruebas HTTP con tokens válidos, expirados, sin scope, recurso incorrecto y organización cruzada; límites de contenido, SSRF y auditoría.
5. Ledger de eventos de uso. No cobrar tokens de un modelo externo sin telemetría del proveedor o proxy propio confiable.

Este corte no es todavía una integración empresarial instalable ni se cuenta como porcentaje V1.0 hasta completar transporte autenticado, conectores, pruebas, integración en `main` y aceptación.
