#!/bin/bash
# Recall: double-click, type what you are looking for, e.g. "voice memo Person A in the car".
cd "$(dirname "$0")" || exit 1
read -r -p "What are you looking for? " q
PY=python3
[ -x .venv/bin/python3 ] && PY=.venv/bin/python3
"${AVMAPPER_PYTHON:-$PY}" search.py "$q"
result=$?
read -r -p "Press Enter to close."
exit "$result"
