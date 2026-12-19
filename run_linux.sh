#!/usr/bin/env bash
# First run sets up a private Python environment in .venv, later runs just start.
set -e
cd "$(dirname "$0")"
PY=${PYTHON:-python3}
if [ ! -x .venv/bin/python ]; then
    echo "Setting up (first run only)..."
    "$PY" -m venv .venv || { echo "Install python3-venv first (e.g. sudo apt install python3-venv)"; exit 1; }
    .venv/bin/python -m pip install --upgrade pip >/dev/null
    .venv/bin/python -m pip install -e . 
fi
if ! groups | grep -qwE 'dialout|uucp'; then
    echo "Note: to use the USB port you may need:  sudo usermod -aG dialout \$USER  (then log out and in)"
fi
exec .venv/bin/python -m bcg_viewer "$@"
