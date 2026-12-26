# Desarrollo local

## Requisitos

- Python 3.11 o superior.
- Git.
- Docker Desktop opcional.

## Instalación Python

```bash
git clone https://github.com/arendon7/CALCULAHUELLA.git
cd CALCULAHUELLA
./scripts/dev/setup.sh
./scripts/dev/run.sh
```

El setup selecciona automáticamente Python 3.13, 3.12 o 3.11 antes del alias
genérico `python3`. Si necesitas fijar una instalación concreta, usa
`PYTHON_BIN=/ruta/a/python3.12 ./scripts/dev/setup.sh`. El setup valida también
la versión dentro de `.venv`; si ya existe un entorno incompatible, se detiene
sin borrarlo y muestra cómo conservarlo como respaldo antes de recrearlo.
Si `.venv` no trae `pip`, el setup intenta recuperarlo con `ensurepip`; si eso no
funciona, se detiene con un mensaje claro y conserva el entorno. Si falla solo la
actualización de `pip`, continúa con la versión instalada; la instalación de
dependencias requeridas sí se detiene si no puede completarse.

La aplicación queda disponible por defecto en `http://127.0.0.1:8765`.

## Pruebas

```bash
./scripts/dev/test.sh
```

## Docker y PostgreSQL

```bash
docker compose -f docker-compose.local.yml up --build
```

Los datos locales se guardan en volúmenes Docker y no se confirman en Git.
