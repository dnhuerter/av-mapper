"""Problems are never swallowed: a small one is a line in the log, one that stops the run reaches the operator."""
from __future__ import annotations

import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path

from storage import atomic_text


def warn(message: str, exc: BaseException | None = None) -> None:
    """The run goes on without this. One line on stderr (launchd.err.log); stdout carries data for other processes."""
    detail = getattr(exc, "stderr", None) or exc or ""
    if isinstance(detail, bytes):
        detail = detail.decode("utf-8", "replace")
    detail = " ".join(str(detail).split())[-300:]
    print(f"Warning: {message}" + (f" ({type(exc).__name__}: {detail})" if exc else ""), file=sys.stderr)


def notify_macos(title: str, message: str) -> None:
    safe_title, safe_msg = (s.replace("\\", "\\\\").replace('"', '\\"') for s in (title, message))
    try:
        subprocess.run(["osascript", "-e", f'display notification "{safe_msg}" with title "{safe_title}"'],
                       check=True, capture_output=True)
    except (OSError, subprocess.CalledProcessError) as exc:
        warn("no macOS notification", exc)


@contextmanager
def announce_stop(marker: Path, tell):
    """An error that ends the run is announced, then raised as before. tell(reason) sends the mail and returns whether
    it went out. The marker remembers the reason, so the same trouble is mailed once and not every night."""
    try:
        yield
    except Exception as exc:
        reason = f"{type(exc).__name__}: {exc}"
        notify_macos("audiomap stopped", reason[:180])
        if not (marker.exists() and marker.read_text(encoding="utf-8") == reason) and tell(reason):
            atomic_text(marker, reason)
        raise
    marker.unlink(missing_ok=True)
