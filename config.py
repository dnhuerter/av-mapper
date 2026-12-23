"""One place for settings: environment first, else avmapper.local.json (gitignored), else the default.

Read on every call, so all launchd jobs and tests see the same, current values. Template: avmapper.config.example.json
"""
from __future__ import annotations

import os
from pathlib import Path

from problems import warn
from storage import read_json


def file() -> Path:
    return Path(os.environ.get("AVMAPPER_CONFIG_FILE") or Path(__file__).resolve().parent / "avmapper.local.json")


def read() -> dict:
    """The local settings. Raises if the file is damaged: a scan must not run on defaults."""
    return {str(k): str(v) for k, v in read_json(file(), {}).items() if v not in (None, "")}


def local() -> dict:
    try:
        return read()
    except (OSError, ValueError) as exc:
        warn("settings ignored", exc)
        return {}


def get(*names: str, default: str = "") -> str:
    """First name set in the environment, else in the local file (older names as fallbacks)."""
    for name in names:
        if os.environ.get(name):
            return os.environ[name]
    saved = local()
    return next((saved[n] for n in names if saved.get(n)), default)
