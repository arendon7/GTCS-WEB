#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$PROJECT_ROOT"

source "$PROJECT_ROOT/scripts/python_selector.sh"
source "$PROJECT_ROOT/scripts/dev/pip_bootstrap.sh"

# Keep the previous PYTHON override working while preferring an explicit,
# supported interpreter over macOS's often outdated `python3` alias.
if [[ -n "${PYTHON:-}" && -z "${PYTHON_BIN:-}" ]]; then
  PYTHON_BIN="$PYTHON"
fi

if ! cth_find_python; then
  cth_print_python_diagnostics >&2
  echo "No se encontró Python 3.11 o superior. Instala Python 3.12 o ejecuta:" >&2
  echo "  PYTHON_BIN=/ruta/a/python3.12 ./scripts/dev/setup.sh" >&2
  exit 1
fi

echo "Python seleccionado: $CTH_PYTHON_BIN (Python $CTH_PYTHON_VERSION)"

if [[ ! -d .venv ]]; then
  "$CTH_PYTHON_BIN" -m venv .venv
fi

VENV_PYTHON="$PROJECT_ROOT/.venv/bin/python"
if [[ ! -x "$VENV_PYTHON" ]]; then
  echo "No fue posible crear el entorno virtual." >&2
  exit 1
fi

if ! cth_python_version_ok "$VENV_PYTHON"; then
  VENV_VERSION="$(cth_python_version "$VENV_PYTHON")"
  echo "El entorno existente .venv usa Python ${VENV_VERSION:-incompatible}; se requiere 3.11 o superior." >&2
  echo "Para conservarlo, muévelo a un nombre de respaldo y vuelve a ejecutar este setup:" >&2
  echo "  mv .venv .venv-backup && ./scripts/dev/setup.sh" >&2
  exit 1
fi

cth_ensure_pip "$VENV_PYTHON"
if ! "$VENV_PYTHON" -m pip install --upgrade pip; then
  echo "Aviso: no se pudo actualizar pip; continuaré con la instalación de dependencias usando el pip disponible." >&2
fi
if [[ -f requirements-dev.txt ]]; then
  "$VENV_PYTHON" -m pip install -r requirements-dev.txt
else
  "$VENV_PYTHON" -m pip install -r requirements.txt
fi

if [[ ! -f .env.local ]]; then
  cp .env.local.example .env.local
  echo "Creado .env.local desde la configuración local de ejemplo."
fi

mkdir -p instance/uploads instance/notifications instance/reports

set -a
# shellcheck disable=SC1091
source .env.local
set +a

"$VENV_PYTHON" -m alembic upgrade head

echo
echo "Instalación local completada."
echo "Inicia la aplicación con: ./scripts/dev/run.sh"
