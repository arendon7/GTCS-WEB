#!/usr/bin/env bash

# Ensure a selected virtual environment has a usable pip before installing deps.
cth_ensure_pip() {
  local venv_python="$1"
  if "$venv_python" -m pip --version >/dev/null 2>&1; then
    return 0
  fi

  echo "pip no está disponible en .venv; intentando recuperarlo con ensurepip." >&2
  if ! "$venv_python" -m ensurepip --upgrade; then
    echo "No se pudo habilitar pip. Conservé .venv; revisa que Python incluya ensurepip o recrea el entorno con una instalación completa." >&2
    return 1
  fi
  if ! "$venv_python" -m pip --version >/dev/null 2>&1; then
    echo "ensurepip terminó, pero pip sigue sin estar disponible en .venv." >&2
    return 1
  fi
}
