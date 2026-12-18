# Backlog priorizado hacia V1.0

## Críticos

- `TD-001`: dividir el controlador principal por dominios.
- `SEC-001`: protección CSRF explícita.
- `MET-001`: biblioteca oficial y documentada de factores.
- `MET-002`: casos patrón independientes del motor.
- `PIL-001`: piloto real Greenatics.
- `INT-001`: MCP bidireccional por empresa: lectura de información y búsqueda de facturas en sistemas autorizados, más carga de documentos y avance de tareas/solicitudes permitidas. Requiere permisos por herramienta, aislamiento de organización, auditoría y medición de uso; el alcance y sus gates están en [`123_V1_MCP_LECTURA_Y_ESCRITURA.md`](123_V1_MCP_LECTURA_Y_ESCRITURA.md).

## Altos

- separación progresiva de modelos;
- recorridos completos por rol;
- rate limiting compartido;
- CI/CD con análisis de dependencias;
- restauración y continuidad ensayadas.

## Medios

- distribución de pruebas por dominio;
- documentos jurídicos y SLA;
- validación de marca, dominio y activos digitales.

La base de datos de V0.21 contiene estos hallazgos y permite actualizar estado, responsable, versión objetivo y evidencia.
