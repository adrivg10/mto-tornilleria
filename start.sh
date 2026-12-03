#!/usr/bin/env bash
# Arranque en frío del front MTO: crea .venv si falta, instala dependencias (solo si
# requirements.txt cambió) y sirve la aplicación en http://127.0.0.1:${MTO_PORT:-8000}.
# MTO_LLM=off fuerza el modo solo determinista; sin el CLI `claude` también funciona.
set -euo pipefail
cd "$(dirname "$0")"
PORT="${MTO_PORT:-8000}"

# Elige un Python >= 3.10 que pueda crear un venv con pip (ensurepip + venv).
# MTO_PYTHON, si está definido, se usa sin alternativas: si no sirve, falla.
python_apto() {
  "$1" -c 'import sys, ensurepip, venv; sys.exit(0 if sys.version_info >= (3, 10) else 1)' >/dev/null 2>&1
}
elegir_python() {
  if [ -n "${MTO_PYTHON:-}" ]; then
    if python_apto "$MTO_PYTHON"; then echo "$MTO_PYTHON"; return 0; fi
    return 1
  fi
  local c
  for c in python3.10 python3 "$HOME"/.pyenv/versions/3.1*/bin/python /usr/bin/python3; do
    if command -v "$c" >/dev/null 2>&1 && python_apto "$c"; then echo "$c"; return 0; fi
  done
  return 1
}
if [ ! -x .venv/bin/python ] || ! .venv/bin/python -m pip --version >/dev/null 2>&1; then
  if ! PY="$(elegir_python)"; then
    if [ -n "${MTO_PYTHON:-}" ]; then
      echo "ERROR: MTO_PYTHON=${MTO_PYTHON} no es un Python >= 3.10 con ensurepip y venv." >&2
      echo "ERROR: MTO_PYTHON=${MTO_PYTHON} is not a Python >= 3.10 with ensurepip and venv." >&2
    else
      echo "ERROR: no se encontró un Python >= 3.10 con ensurepip y venv para crear .venv." >&2
      echo "ERROR: no Python >= 3.10 with ensurepip and venv found to create .venv." >&2
    fi
    echo "  Solución / Fix: sudo apt install python3.10-venv   o / or: MTO_PYTHON=/ruta/a/python3.10 ./start.sh" >&2
    exit 1
  fi
  echo "Creando entorno virtual en .venv con ${PY} ..."
  "$PY" -m venv .venv
fi
STAMP=".venv/.requirements-instalados"
if ! cmp -s requirements.txt "$STAMP" 2>/dev/null; then
  echo "Instalando dependencias ..."
  .venv/bin/python -m pip install --quiet --disable-pip-version-check -r requirements.txt
  cp requirements.txt "$STAMP"
fi
mkdir -p data/runs data/uploads
echo "MTO tornillería listo en: http://127.0.0.1:${PORT}   (MTO_LLM=${MTO_LLM:-auto})"
exec .venv/bin/python -m uvicorn app.server:app --host 127.0.0.1 --port "$PORT"
