#!/usr/bin/env sh
set -eu
cd "$(dirname "$0")"
if [ ! -x .venv/bin/dublaj ] || [ ! -f .venv/.dublaj-installed ]; then
  python3 install.py
fi
exec .venv/bin/python -m dublaj studio --open
