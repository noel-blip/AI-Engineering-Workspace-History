"""Console encoding hardening for Windows command prompts and redirected logs."""

from __future__ import annotations

import os
import sys
from typing import TextIO


def _reconfigure(stream: TextIO | None) -> None:
    if stream is None:
        return
    reconfigure = getattr(stream, "reconfigure", None)
    if callable(reconfigure):
        try:
            reconfigure(encoding="utf-8", errors="backslashreplace")
            return
        except (AttributeError, OSError, ValueError):
            pass


def configure_console_output() -> None:
    """Make all entry-point output safe regardless of the active Windows code page."""
    os.environ.setdefault("PYTHONUTF8", "1")
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    _reconfigure(sys.stdout)
    _reconfigure(sys.stderr)
