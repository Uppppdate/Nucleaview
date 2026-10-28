#!/usr/bin/env sh
set -eu
python3 -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements-dev.txt
printf '%s\n' "Nucleaview development environment is ready. Select .venv as the VS Code interpreter."
