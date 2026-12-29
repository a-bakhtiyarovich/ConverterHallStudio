#!/bin/bash
# Запуск из исходников на Mac:  ./run.sh
set -euo pipefail
cd "$(dirname "$0")"
export PYTHONUTF8=1
if [[ ! -f .venv/ready.txt ]] || ! cmp -s requirements.txt .venv/ready.txt; then
  echo "Готовлю библиотеки. В первый раз это займёт 1-2 минуты..."
  if [[ ! -x .venv/bin/python ]]; then
    python=""
    for name in python3.11 python3.12 python3.13 python3; do
      if command -v "$name" >/dev/null && "$name" -c 'import sys; sys.exit(sys.version_info < (3, 11))'; then python=$name; break; fi
    done
    if [[ -z $python ]]; then echo "Не найден Python 3.11 или новее: https://www.python.org/downloads/macos/"; exit 1; fi
    "$python" -m venv .venv
  fi
  .venv/bin/python -m pip install --disable-pip-version-check -r requirements.txt
  cp requirements.txt .venv/ready.txt
fi
exec .venv/bin/python main.py "$@"
