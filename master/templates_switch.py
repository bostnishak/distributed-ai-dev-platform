"""Ready-made apps and skeletons are off: the local model writes the code and the platform only checks it.

TEMPLATES=on brings the tested ready-made versions back.
"""

from __future__ import annotations

import os


def enabled() -> bool:
    return os.environ.get("TEMPLATES", "").strip().lower() == "on"
