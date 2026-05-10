#!/usr/bin/env sh
# Use the project venv (macOS/Homebrew Python is PEP 668 — do not pip install globally).
cd "$(dirname "$0")" || exit 1
if [ ! -x .venv/bin/python ]; then
  echo "First run: python3 -m venv .venv && .venv/bin/pip install -r requirements.txt" >&2
  exit 1
fi
exec .venv/bin/python main.py "$@"
