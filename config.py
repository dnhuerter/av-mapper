"""One place for settings: environment first, else avmapper.local.json (gitignored), else the default.

Read on every call, so all launchd jobs and tests see the same, current values. Template: avmapper.config.example.json
"""
from __future__ import annotations

import json
import os
from pathlib import Path


def file() -> Path:
    return Path(os.environ.get("AVMAPPER_CONFIG_FILE") or Path(__file__).resolve().parent / "avmapper.local.json").expanduser()


def local() -> dict:
    path = file()
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        print(f"Note: config file {path} not readable: {e!r}")
        return {}
    return {str(k): str(v) for k, v in data.items() if v not in (None, "")} if isinstance(data, dict) else {}


def get(*names: str, default: str = "") -> str:
    """First name set in the environment, else in the local file (older names as fallbacks)."""
    for name in names:
        if os.environ.get(name):
            return os.environ[name]
    saved = local()
    return next((saved[n] for n in names if saved.get(n)), default)


def source_folders() -> list[str]:
    return [p.strip() for p in get("AVMAPPER_SOURCES").split(";") if p.strip()]


def cache_dir() -> Path:
    return Path(get("AVMAPPER_CACHE_DIR") or Path(__file__).resolve().parent / ".cache").expanduser()
