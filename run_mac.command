#!/usr/bin/env bash
# First run sets up a private Python environment in .venv, later runs just start.
set -e
cd "$(dirname "$0")"
PY=${PYTHON:-python3}  # install Python 3 from python.org if this is missing
if [ ! -x .venv/bin/python ]; then
    echo "Setting up (first run only)..."
    "$PY" -m venv .venv || { echo "Install Python 3 from https://www.python.org/downloads/ first"; exit 1; }
    .venv/bin/python -m pip install --upgrade pip >/dev/null
    .venv/bin/python -m pip install -e . 
fi
exec .venv/bin/python -m bcg_viewer "$@"
