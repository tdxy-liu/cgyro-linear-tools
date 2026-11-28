#!/usr/bin/env bash
set -euo pipefail
app_dir="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
python_bin="${app_dir}/.venv/bin/python"
if [[ ! -x "$python_bin" ]]; then python_bin="${PYTHON:-python3}"; fi
exec "$python_bin" "$app_dir/app.py" "$@"
