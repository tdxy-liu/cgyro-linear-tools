#!/usr/bin/env bash
set -euo pipefail
app_dir="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
python_bin="${PYTHON:-python3}"
"$python_bin" -c 'import sys; sys.exit("Python 3.10+ required") if sys.version_info < (3,10) else None; import tkinter' || {
  printf '%s\n' 'Install Python 3.10+, Tk and venv first (Debian/Ubuntu: python3-tk python3-venv).'; exit 1;
}
"$python_bin" -m venv "$app_dir/.venv"
if [[ -n "${WHEEL_DIR:-}" ]]; then
  "$app_dir/.venv/bin/python" -m pip install --no-index --find-links="$WHEEL_DIR" -r "$app_dir/requirements.txt" -c "$app_dir/constraints.txt"
else
  "$app_dir/.venv/bin/python" -m pip install -r "$app_dir/requirements.txt" -c "$app_dir/constraints.txt"
fi
"$app_dir/.venv/bin/python" -m pip freeze > "$app_dir/.venv/installed-packages.txt"
"$app_dir/.venv/bin/python" "$app_dir/check_environment.py"
if [[ -n "${DISPLAY:-}" ]]; then
  "$app_dir/.venv/bin/python" "$app_dir/check_environment.py" --gui
else
  printf '%s\n' 'GUI rendering not checked (no DISPLAY). Run .venv/bin/python check_environment.py --gui from your desktop.'
fi
printf '%s\n' 'Start with: bash start_linux.sh' 'Optional application-menu shortcut: .venv/bin/python install_launcher.py'
