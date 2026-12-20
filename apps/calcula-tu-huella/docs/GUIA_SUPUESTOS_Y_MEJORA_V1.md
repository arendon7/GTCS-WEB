# Guía V1.0: supuestos metodológicos y mejora continua

## Propósito

Registrar de forma transparente una decisión defendible cuando la empresa no puede entregar el nivel ideal de detalle o soporte. El mecanismo conserva el rigor: documenta lo conocido, el supuesto, su alcance, la limitación, el acuerdo con la empresa y la revisión independiente. No convierte la falta de información en cero ni oculta una brecha.

## Flujo disponible en esta candidata

1. Administración o Consultoría abre **Metodología → Supuestos y mejora** o el acceso desde el inventario y crea una propuesta.
2. Se define el alcance: inventario, fuente, actividad, sede o periodo. La aplicación valida que las referencias seleccionadas pertenezcan a la organización e inventario activos.
3. Se registra fundamento, referencia metodológica, evidencia disponible, limitación y tratamiento de incertidumbre. Cuando no puede cuantificarse, se exige explicar por qué; la excepción solo puede aprobarla un perfil **Revisor** distinto de quien preparó la propuesta.
4. La empresa puede quedar concertada mediante reunión documentada o confirmación digital. Se guarda la referencia y fecha; el sistema no infiere aceptación por silencio.
5. Una clasificación transparente recomienda impacto alto si puede cambiar límites o emisiones, medio si afecta factor o incertidumbre y bajo si no se marcó alguno de esos efectos. El profesional puede corregir la recomendación, con justificación obligatoria.
6. El Revisor aprueba con notas o devuelve. Cada cambio se conserva en la bitácora por organización; para corregir una decisión revisada se crea otra versión, sin sobrescribir la anterior.
7. Desde una decisión aprobada se puede crear una acción de mejora con responsable, fecha y evidencia esperada. El atraso aparece como alerta en esta pantalla y exige justificación al registrar o actualizar la acción. El atraso no bloquea el siguiente inventario.
8. Un supuesto aprobado puede copiarse al siguiente inventario como **propuesta pendiente de ratificación**. No se copian IDs de fuente, actividad o sede y no se aplica automáticamente; el alcance debe seleccionarse de nuevo.
9. Si la propuesta aprobada declara que afecta límites, emisiones, factor o incertidumbre, se invalidan solo los cálculos dentro de su alcance y periodo. Sus valores y fórmulas se conservan como instantáneas históricas y dejan de sumar hasta recalcular.
10. El recálculo conserva la relación entre cálculo invalidado y cálculo nuevo en la bitácora. Los informes guardados pasan a **Desactualizado**; el archivo anterior se conserva y no se puede aprobar o descargar como versión vigente.

## Límite funcional actual

La invalidación no calcula automáticamente un valor nuevo: el equipo técnico debe revisar los datos y factores, y ejecutar el recálculo. Las exportaciones regulatorias todavía no se invalidan con la misma granularidad ni hay notificaciones programadas. La migración y su recuperación ante fallos aún requieren una prueba dedicada en PostgreSQL antes de liberar el ciclo completo V1.0.

## Criterios de uso

- Mantener separados incertidumbre del dato, del factor y de la limitación del método.
- Identificar valores, documentos o ejemplos sintéticos como práctica; nunca presentarlos como evidencia de operación real.
- Registrar proporción o alcance afectado cuando pueda estimarse y dejarlo pendiente cuando no exista base suficiente.
- No aplicar la decisión a otra fuente, sede o periodo sin que esté explícitamente dentro de su alcance.
- El nuevo inventario puede avanzar aunque haya acciones vencidas; el atraso debe permanecer visible, con explicación y responsable.

## Verificación realizada y pendiente antes de liberar

En esta candidata, las pruebas focales de supuestos, permisos, invalidación selectiva, cierre y reapertura de solicitudes, y justificación de «No aplica» pasaron. La regresión completa de `apps/calcula-tu-huella` pasó **273 pruebas**; incluye pruebas de la semilla sintética aislada de Horizonte Claro y de las dos rutas de importación. Una instalación nueva y aislada en SQLite aplicó toda la cadena de migraciones hasta `20261218_0034`; falta repetir el gate en PostgreSQL antes de liberar. La inspección visual en navegador y la revisión accesible también siguen pendientes; estos resultados no equivalen a aceptación del propietario ni a despliegue.

### Verificación focal adicional · 18 de diciembre de 2026

- La validación focal de solicitudes y cargas operativas reportó **20 pruebas aprobadas**. La regresión completa actual de la app pasó **273 pruebas**; `git diff --check` quedó limpio.
- Se verificó que las dos rutas de importación llevan solicitudes abiertas a revisión, conservan cierres terminales y registran en auditoría el avance originado por un lote. La inspección visual posterior al cambio y la vista móvil siguen pendientes, no aprobadas.
- Se fortalecieron ambas pruebas de importación para cubrir los dos estados terminales (`Completado` y `Cerrada con pendientes`); la última corrida focal quedó en **20 pruebas aprobadas**. La última regresión completa de 273 pruebas ocurrió antes de añadir esas aserciones; el CI del PR queda como gate completo siguiente.
- Se añadió una versión explícita a `app.css` para evitar servir estilos almacenados en caché. La pestaña integrada conservó una captura anterior y el shell no pudo alcanzar el puerto local; por tanto, la revisión visual posterior al cambio y la vista móvil siguen pendientes, no aprobadas.
- Impeccable detectó acentos laterales y uso heredado de Inter en `app.css`; el detector estático no pudo resolver hojas enlazadas mediante Jinja, así que su lectura de color y variables quedó incompleta. No se hizo rediseño global por hallazgos fuera del alcance de cierres.
- Revisión visual de escritorio en la ruta Datos y evidencias con datos sintéticos: el estado de actividad quedaba recortado cuando compartía una tabla angosta con el formulario. La tabla ahora tiene un ancho mínimo dentro de su contenedor desplazable; al desplazarla horizontalmente se leen completos Estado y Soporte. Verificación en navegador: viewport 1280×720, local aislado; falta revisar el mismo flujo en móvil y otras rutas.
- La corrección de cierres e importaciones está en el PR borrador #376, junto con `docs/126_SOLICITUDES_Y_CIERRES.md`. En la revisión hallé que el código de su head verde `b8afe4cf241ba70a80fc962ab0241023c9a3c706` no exigía el motivo prometido al cerrar con pendientes o reabrir. El head nuevo `b6875913f1eec23e9e5353cfc7b6cf14a675909f` corrige ese hueco, registra la razón en auditoría, actualiza la interfaz y agrega cinco pruebas; su CI run `50425486373` está ejecutando los tres jobs.
- El head previo `b8afe4cf241ba70a80fc962ab0241023c9a3c706` pasó CI en Public Web, Huella y GREENATICS OPS. Public Web ejecutó check, build, auditoría estática, smoke visual de escritorio/móvil y accesibilidad; ese gate no se debe atribuir al head nuevo hasta que su CI termine.
- CI del PR #375 (head `5a73cfca730d9f7c48977c834d3664d614cc3581`) terminó con éxito en sus tres jobs: Public Web, Huella y GREENATICS OPS. El PR sigue en borrador, y su migración aún debe reconciliarse con la candidata de supuestos.
- La candidata local de supuestos y la PR #375 de ROE/RUA crean cada una una revisión `0033` con `down_revision=20260916_0032`, pero con IDs distintos (`20261217_0033` y `20261211_0033`). No se pueden integrar juntas así: la secuencia de migraciones debe reconciliarse después de la decisión de integración de ROE/RUA y antes de publicar supuestos.
- El porcentaje V1.0 no se actualiza desde esta candidata local: no se ha integrado en `main` ni pasado aceptación del propietario. Mantener separados el estado del PR, la certificación PostgreSQL, la revisión visual y el release.

### Revisión de Impeccable y seguimiento · 18 de diciembre de 2026

- Corrección puntual de interfaz: la tabla de registros de actividad tiene ancho mínimo dentro del contenedor desplazable, evitando cortar Estado y Soporte junto al formulario de carga. La inspección local de escritorio se hizo con datos sintéticos a 1280×720; CI de #376 pasó además el smoke de escritorio/móvil y accesibilidad.
- Alcance de la revisión visual: solo queda verificada esa tabla y el flujo del PR #376. Otras rutas, dispositivos y una aceptación visual del propietario siguen fuera de lo comprobado.
- Impeccable `context` ubicó el sistema visual existente, pero reportó que no hay `PRODUCT.md` de Calcula tu Huella; al ser una refinación puntual, no bloqueó esta corrección. `detect` sin filtros halló advertencias heredadas en el CSS global (acento de borde lateral y fuente Inter); `detect --scope layout` no encontró hallazgos en el flujo revisado. No se generalizó la remediación a otras pantallas.
- El PR borrador #377 añade el contrato MCP de lectura y escritura solicitado (Microsoft 365 como primer conector) y actualiza el backlog, sin implementar servidor ni conectar cuentas. CI run `50423902605` terminó en verde en Public Web, Huella y GREENATICS OPS; la PR sigue siendo solo documentación.
- No se pudo correr `pytest` localmente: el entorno actual no ofrece el comando y Python 3.12 disponible no tiene instalado el módulo `pytest`; tampoco se instaló nada. Los gates de CI ejecutan pruebas en checkout aislado. Se evitó el script local de pruebas porque elimina `instance/test_repository.db` antes de empezar.
- No se modificó la candidata de desarrollo en esta actualización de documentación. Su árbol mantiene cambios locales de cierres, seed sintético y MCP; conservarlos hasta reconciliar de forma explícita la colisión de migraciones `0033` con PR #375.

### Seguimiento de Impeccable · 18 de diciembre de 2026

- Revisión visual manual adicional en una instancia temporal aislada, con la semilla sintética de Horizonte Claro, ruta `Datos y evidencias`, viewport 1280×720. La tabla mantiene las ocho columnas dentro de un contenedor desplazable; al desplazarla se ven completas Estado y Soporte.
- La inspección detectó que el desplazamiento funcionaba pero no se anunciaba. Se añadió una instrucción visible, nombre accesible para la región y foco de teclado visible. La captura posterior confirma el texto y la contención; se conserva el desplazamiento horizontal en pantallas estrechas.
- Impeccable `detect --scope layout` devolvió `[]` para `information.html` y `app.css`. El análisis general sigue mostrando advertencias heredadas fuera de este alcance; no se amplió el cambio a estilos globales.
- Esta verificación cubre escritorio en el viewport indicado; la vista móvil y otras páginas no quedan aprobadas por esta revisión.
- No se modificó ningún dato del inventario durante la inspección; la instancia temporal usó una base desechable y un usuario sintético.
- Después de la mejora visual, la suite completa de `apps/calcula-tu-huella` aprobó **277 pruebas** en 202.53 s. Quedó una advertencia deprecada de Starlette/AnyIO (`BlockingPortal`); no hubo fallos.

### Revalidación focal posterior

- `tests/test_app.py` (4 pruebas de solicitudes) más `tests/test_v029_operational_imports.py::test_v029_apply_never_auto_closes_or_reopens_data_requests`: **5 passed**.
- `tests/test_v029_operational_imports.py` y `tests/test_v0454_first_inventory.py`: **16 passed**. Una prueba se repitió respecto al comando anterior; son 20 casos distintos en 21 ejecuciones.
- `tests/test_v032_methodology_closure.py` y `tests/test_v027_period_close.py`: **17 passed**.
- `tests/test_v028_colombia_library.py`: **8 passed**, y la prueba de inventario de catálogo fija 7 documentos, 13 factores, 5 con uso clasificado como Formal, 8 Piloto y 8 casos patrón.
- La comprobación focal de CSRF pasó después de añadir el límite del cuerpo. Las pruebas ASGI rechazan longitud declarada excesiva y transmisión por partes que rebasa el máximo; una ruta FastAPI multipart representativa recibe completa la carga dentro del límite y rechaza la sobredimensionada. Falta verificar los endpoints reales de carga de la app.
- Tras la prueba de la ruta multipart representativa, la regresión completa pasó **284 pruebas en 200.47 s**, con la advertencia deprecada existente de Starlette/AnyIO. Es un resultado local de esta candidata; no cambia el porcentaje V1.0 ni sustituye CI en un candidato remoto, integración en `main` o aceptación.
- Después de esa regresión se añadieron pruebas focales para `/informacion/evidencias/nueva` y `/informacion/importar`: ambas rutas reales rechazaron una carga por encima del máximo configurado. La suite focal de seguridad pasó (**12 passed**). Una prueba ASGI no exenta validó sesión, token CSRF y los límites de middleware y ruta en la carga real de evidencias; pasó en forma aislada. La regresión completa posterior pasó **287 pruebas en 228.95 s**, con una advertencia deprecada existente de Starlette/AnyIO, y `git diff --check` pasó. Este resultado es local a la candidata; falta CI en un head remoto.
- La prueba conjunta del seed aislado de Horizonte Claro y del contrato MCP pasó **12 pruebas**. Después, la suite completa actual de `apps/calcula-tu-huella` pasó **287 pruebas en 400.55 s**, con una advertencia deprecada existente de Starlette/AnyIO. Las dependencias se instalaron en un entorno temporal fuera del proyecto; no se modificó la instancia compartida.
- Todos estos resultados son locales. No cambian el porcentaje V1.0, no equivalen a integración en `main` ni aceptación. La verificación PostgreSQL, la inspección visual integral y la conexión real desde Codex/Claude a un servidor MCP desplegado siguen pendientes.

### Revalidación de infraestructura MCP · candidata local

- La suite completa más reciente pasó **294 pruebas en 227.97 s**; incluye el almacén persistente de idempotencia, el rechazo de reintentos concurrentes, autorización de membresía/rol por llamada y los conteos de arquitectura actualizados. Solo quedó la advertencia existente de Starlette/AnyIO.
- Las **15 pruebas focales MCP** también pasaron. La migración `20261219_0035` aplicó desde base vacía en SQLite aislada.
- Sigue pendiente la verificación PostgreSQL, el backend de dominio con deduplicación transaccional, la integración OAuth y una conexión real de aceptación desde Codex y Claude Code. El cambio está en candidata local, no integrado en `main`; el porcentaje V1.0 no se actualiza.
