# Demo sintética aislada: Centro Médico Horizonte Claro

Este recorrido crea un tenant y un inventario sintéticos en una base SQLite local separada. No importa la base de práctica compartida ni incluye credenciales. La semilla se detiene si encuentra otra organización, y al repetirse no duplica registros.

## Requisitos

- Python 3.11 o superior.
- Terminal en `apps/calcula-tu-huella`.
- Una carpeta local exclusiva para esta práctica.

## Instalación y primera carga

En macOS/Linux, ejecuta desde la carpeta `apps/calcula-tu-huella`:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt

export INSTANCE_DIR="$HOME/.local/share/back2green-horizonte-demo"
mkdir -p "$INSTANCE_DIR"
export DATABASE_URL="sqlite:///$INSTANCE_DIR/horizonte.db"
export APP_ENV=local
export SEED_DEMO=false
export SCHEDULER_ENABLED=false
export OPEN_BROWSER=0
export SESSION_SECRET="$(openssl rand -hex 32)"

.venv/bin/alembic upgrade head
.venv/bin/python scripts/seed_horizonte_claro_demo.py
.venv/bin/python run.py
```

La semilla solicita tres claves locales (Administración, Cliente y Revisor) sin mostrarlas ni guardarlas. Usa claves únicas de al menos 12 caracteres y guárdalas en el gestor que el equipo elija; no las pegues en GitHub ni en recibos. Los correos visibles son `horizonte-admin@demo.local`, `horizonte-cliente@demo.local` y `horizonte-revisor@demo.local`.

Si el servidor se reinicia, vuelve a exportar el mismo `INSTANCE_DIR` y `DATABASE_URL`; genera un `SESSION_SECRET` nuevo si no conservaste el anterior y ejecuta `.venv/bin/python scripts/seed_horizonte_claro_demo.py` antes de `run.py`. La semilla existente se detecta sin volver a pedir claves ni duplicar datos. Para una sesión de login ya abierta, conservar el mismo `SESSION_SECRET` mantiene las cookies válidas.

No uses `scripts/dev/run.sh` para este recorrido: carga `.env.local`, cuyo seed general agrega organizaciones demostrativas distintas. No configures el modo de demo genérico (`SEED_DEMO=true`) en esta práctica aislada.

## Contenido

- Un inventario 2025 con GHG Protocol como marco, AR6 a 100 años y materialidad supuesta del 10 %.
- Dos sedes ficticias, ocho fuentes incluidas y once registros sintéticos con distintos estados de revisión.
- Archivos CSV creados por la semilla, con hash verificado, rotulados como demostrativos; ninguno es una factura ni evidencia de una operación real.
- Una solicitud y una observación sintéticas para recorrer el intercambio con Cliente y Revisor.
- Ningún factor asignado ni cálculo de emisiones: revisar catálogo y decidir factores es parte del recorrido, no una premisa codificada por la semilla.

## Reinicio de la base

Para empezar de cero, detén el servidor y elimina manualmente solo la carpeta `INSTANCE_DIR` que creaste para esta demo. Este comando no tiene opción de borrado y nunca elimina la base por sí mismo. No apuntes `INSTANCE_DIR` a la carpeta compartida ni a una instancia productiva.

## Prueba

Desde la carpeta `apps/calcula-tu-huella`:

```bash
.venv/bin/python -m pytest -q -p no:cacheprovider tests/test_horizonte_claro_demo_seed.py
```

La prueba construye una base temporal en memoria; no necesita ni lee la base de Horizonte Claro existente.
