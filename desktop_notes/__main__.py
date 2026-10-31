"""Allow ``python -m desktop_notes``."""

from __future__ import annotations

import sys

from desktop_notes.app import run

if __name__ == "__main__":
    sys.exit(run())
