#!/bin/sh
set -eu
cd "$(dirname "$0")"

usable_python() {
  "$@" -c 'import sys; sys.exit(sys.version_info < (3, 10))' >/dev/null 2>&1
}

if [ ! -x .venv/bin/python ] && [ ! -x .venv/Scripts/python.exe ]; then
  if usable_python python3; then
    python3 -m venv .venv
  elif usable_python python; then
    python -m venv .venv
  elif usable_python py -3; then
    py -3 -m venv .venv
  else
    printf '%s\n' 'Python 3.10 or newer is required. Install it and make python3, python, or py available on PATH.' >&2
    exit 1
  fi
fi

if [ -x .venv/bin/python ]; then
  venv_python=.venv/bin/python
else
  venv_python=.venv/Scripts/python.exe
fi

"$venv_python" -m pip install --quiet -r requirements.txt
exec "$venv_python" app.py
