# Decisiones metodológicas con información incompleta

Plan aprobado para V1.0. Esta propuesta acompaña el primer incremento de implementación: registro versionado de supuestos con alcance acotado, revisión independiente, impacto explicable, ratificación anual pendiente y acciones de mejora. La aprobación registra una decisión de gobernanza; todavía no modifica cálculo, cobertura, factores, informes ni exportaciones. Las solicitudes repetidas son una fricción reportada por Consultoría; su frecuencia en empresas aún no se ha medido.

## Decisión de diseño

| Alternativa | Ventaja | Límite |
|---|---|---|
| Nota en la solicitud | Se puede usar hoy | El cálculo y el informe no conocen el alcance de la nota |
| Permiso general para omitir requisitos | Agiliza el cierre administrativo | Puede esconder vacíos, duplicados y métodos incompatibles. Descartar |
| Decisión por fuente y periodo, con revisión proporcional al impacto | Mantiene trazabilidad y evita repetir preguntas | Exige conectar captura, revisión, cálculo e informe. Recomendada |

## Dónde intervenir

| Superficie | Evidencia en código | Acción propuesta |
|---|---|---|
| Solicitud | app/information_web.py, 2248–2254. Cierre especial con nota reservado a Administración | Al cerrar con pendientes, ofrecer abrir una decisión técnica vinculada. Conservar el estado original |
| Observación de cobertura anual | app/review_web.py, 633–670. Puede impedir cerrar si faltan meses, aprobaciones o soportes | Separar mes sin actividad documentada, estimación aprobada y mes desconocido. El último sigue incompleto |
| Factores | app/factor_compatibility.py, 64–114. Hay filtros de categoría y unidad | Conservar filtros y añadir justificación de representatividad geográfica, tecnológica, temporal y de proceso |
| Incertidumbre | app/methodology_closure.py, 160–249 y 302. La cobertura cuantitativa requiere datos y factores documentados | Mostrar por separado evaluación cualitativa y cobertura numérica. El control metodológico puede seguir pendiente. No se comprobó un bloqueo universal del informe por este solo motivo |
| Informe | app/services/reports.py, 315–343. Exige inventario aprobado o cerrado, resultados y revisiones resueltas para el informe ordinario | Incorporar decisiones vigentes en la versión del informe y en la memoria, conservar aprobación independiente y controles de cada exportación |

## Recorrido propuesto

1. El cliente aporta lo que tiene y puede marcar «No disponible», indicando qué sí conoce y si espera recibir algo más. Se conserva su declaración y se deriva al equipo. El cliente no debe asignar factores ni inventar porcentajes.
2. Desde la fila afectada, Consultoría abre «Resolver con información disponible». La ficha hereda empresa, inventario, sede, periodo, fuente, solicitudes, originales y versiones. Muestra qué se conoce, qué falta y qué impide resolverlo. Elegir evidencia alternativa, estimación de actividad, factor sustitutivo, incertidumbre cualitativa o pendiente sin cuantificar. Se pueden combinar con motivos separados.
3. Registrar método, referencia y versión, fórmula y unidades cuando procedan, supuestos, limitación, efecto probable, responsable y mejora con fecha. El cliente puede confirmar el hecho operativo o corregirlo. Registrar fecha y referencia de la reunión si el acuerdo fue externo. Nunca inferir aceptación por silencio.
4. Administración puede resolver la gestión del pedido. Para un cambio que afecte emisiones, cobertura o cierre, alguien distinto de quien preparó el caso revisa el criterio y su soporte. Mostrar comparación antes/después, componentes afectados y sensibilidad cuando existan alternativas defendibles. Si falta una base suficiente, conservar la brecha visible en el subtotal. No rellenar con cero.
5. Al aprobar, enlazar la versión al cálculo y a la memoria. Agrupar preguntas al cliente por gestor y periodo. Evitar recordatorios duplicados sobre el mismo faltante ya resuelto. Mantener abiertas las demás tareas y las revisiones de actividad y archivo que correspondan.
6. Si llega evidencia mejor, reabrir la solicitud cuando proceda y crear una revisión vinculada. Invalidar solo decisiones y resultados dependientes, marcar informes afectados como desactualizados y preservar los anteriores. En el siguiente periodo sugerir revisar el criterio, sin aplicarlo automáticamente.

## Caso sintético para aceptación

Se conocen 280 kg biosanitarios y 140 kg ordinarios. Los tipos no demuestran el tratamiento. Conservar los 420 kg y sus soportes. Si se verifica gestión por terceros, examinar la categoría 5 de alcance 3. Si hay equipo bajo control propio, revisar el límite y la clasificación antes de calcular.

- Si se conocen destinos y masas, calcular por corriente y sumar. Conciliar contra 420 kg, impedir incluir también el agregado. Registrar por separado la fracción sin tratamiento conocido.
- Si solo se conoce el total, el método de promedios necesita proporciones por tratamiento y factores correspondientes. Un promedio nacional requiere una referencia que represente la mezcla aplicable. No inferir la disposición de residuos de riesgo biológico a partir de basura municipal. Sin base defendible mostrar masa, brecha y acción, sin atribuirle emisiones cero.
- Si hay un factor representativo solo para los ordinarios, calcular únicamente la fracción compatible. La falta del certificado de biosanitarios no debe originar otra solicitud por los ordinarios ya resueltos.

Texto ilustrativo para informe parcial. «Se registraron 420 kg en enero. Los soportes identifican dos tipos de residuo, pero no permiten asignar el tratamiento. La estimación con el factor de práctica se presenta únicamente en la simulación. Para el próximo periodo, Compras solicitará al gestor el detalle mensual por tipo, masa, tratamiento y planta de destino. Indicador de mejora propuesto: porcentaje de masa con tratamiento trazable».

Cuando se acepte una estimación, mostrar además la referencia, el supuesto, la masa cubierta, el resultado y su participación en el subtotal, sin sumar dos veces registros afectados por varios supuestos. Mostrar incertidumbre de actividad, factor y limitación de modelo por separado.

## Orden de desarrollo y aceptación

1. Piloto vertical de residuos con evidencia alternativa y rutas de estimación y pendiente. Validar con dos organizaciones ficticias, roles separados, datos tardíos, ausencia de duplicación y correspondencia entre pantalla, PDF y Excel.
2. Extender a compras de combustible frente a consumo, electricidad con factor de otro año, viajes y movilidad por muestra, compras por gasto y refrigerantes con recuperación. Probar que la sustitución de carga nunca se convierta automáticamente en fuga.
3. Evaluar en un recorrido con Administración, Consultoría y Cliente. Medir devoluciones repetidas por caso, tiempo por responsable, proporción del subtotal estimada y masa pendiente. Comparar con el flujo anterior. Sin acreditar avance porcentual por esta propuesta.

Referencias del análisis: [GHG Protocol, categoría 5, métodos y fórmula 5.3](https://ghgprotocol.org/sites/default/files/standards_supporting/Ch5_GHGP_Tech.pdf#page=5) y [Scope 3 Standard, capítulo 7](https://ghgprotocol.org/sites/default/files/standards/Corporate-Value-Chain-Accounting-Reporing-Standard_041613_2.pdf). Los controles de roles propuestos son decisiones de producto.
