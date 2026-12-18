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

Las pruebas locales focales cubren permisos y revisión independiente, alcance por organización, propuesta heredada, justificación de acciones atrasadas, invalidación selectiva, obsolescencia de informes, conservación de fórmulas y recálculo sin duplicar eventos. En la candidata local, 7 pruebas focales pasaron; la regresión completa detectó expectativas de recuento desactualizadas y se actualizaron. La validación completa de la última edición, la migración en PostgreSQL, el renderizado visual y la revisión accesible siguen pendientes antes de liberar.
