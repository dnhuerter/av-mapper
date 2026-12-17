#!/bin/bash
# Recall: double-click, type what you are looking for, e.g. "voice memo Person A in the car".
cd "$(dirname "$0")" || exit 1
read -r -p "What are you looking for? " q
python3 search.py "$q"
read -r -p "Press Enter to close."
