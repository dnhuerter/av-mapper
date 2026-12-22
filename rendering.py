"""Best-effort output only. Archive, state and delivery stay outside these guards."""
from __future__ import annotations

import json
import os
import subprocess
import tempfile
from pathlib import Path

from storage import atomic_text


def optional(label, render, fallback=None):
    try:
        return render()
    except Exception as exc:
        # Renderer errors can include private paths and the command line.
        print(f"Note: skipped {label} ({type(exc).__name__}).")
        return fallback


def page(path: Path, render) -> bool:
    def publish():
        atomic_text(path, render())
        return True
    return optional(path.name, publish, False)


def images(archive: dict, new: list[str], python: Path, lang: str):
    """Render a project-specific snapshot without transcripts, names or paths."""
    fields = ("session", "recorded_at", "kind", "duration_s", "device", "source_app", "source", "outdoors")
    fresh = set(new)
    snapshot = {str(i): {k: track.get(k) for k in fields} for i, track in enumerate(archive.values())}
    ids = [str(i) for i, key in enumerate(archive) if key in fresh]
    with tempfile.TemporaryDirectory() as tmp:
        index, image, chart = (Path(tmp) / name for name in ("data.json", "timeline.png", "chart.png"))
        index.write_text(json.dumps(snapshot), encoding="utf-8")
        subprocess.run([str(python), "-I", str(Path(__file__).with_name("timeline.py")), "png", str(index), str(image), *ids],
                       env={**os.environ, "AVMAPPER_CHART_OUT": str(chart), "AVMAPPER_MAIL_LANG": lang},
                       check=True, capture_output=True, timeout=120)
        if not image.exists() or not chart.exists():
            print("Note: incomplete graphics, using available images and mail text.")
        return (image.read_bytes() if image.exists() else None, chart.read_bytes() if chart.exists() else None)
