"""Preview-only helper for generated pages; the files in the workspace and the ZIP are never changed.

The preview frame has no same-origin right (generated code must not reach the app), so localStorage throws there and any
page that saves data would die on its first click. An in-memory stand-in keeps it working until the preview is reloaded.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from pathlib import Path

from prompt_loader import load_prompt

_HEAD_RE = re.compile(r"<head\b[^>]*>", re.IGNORECASE)


# The sandboxed page has no origin of its own, so the browser refuses it its own scripts and styles. They are released
# only under an address with this key, which another site cannot guess or read.
_KEY = secrets.token_bytes(16)
FOR_ITS_OWN_PAGE = {"Cross-Origin-Resource-Policy": "cross-origin", "Access-Control-Allow-Origin": "*"}


def _mark(ws_id: str) -> str:
    return "~" + hmac.new(_KEY, ws_id.encode("utf-8"), hashlib.sha256).hexdigest()[:24]


def unkeyed(ws_id: str, filepath: str) -> tuple[bool, str]:
    """(whether the address carries this workspace's key, the file asked for)."""
    first, _, rest = filepath.partition("/")
    keyed = hmac.compare_digest(first.encode("utf-8"), _mark(ws_id).encode("utf-8"))
    return keyed, (rest if keyed else filepath) or "index.html"


def keyed_path(ws_id: str, filepath: str, path: str, query: str) -> str:
    start = path[: len(path) - len(filepath)] if filepath else path
    return f"{start}{_mark(ws_id)}/{filepath or 'index.html'}" + (f"?{query}" if query else "")


def with_storage(page: Path) -> str:
    """The page's HTML with the stand-in as its first script."""
    html = page.read_text(encoding="utf-8", errors="replace")
    script = load_prompt("preview_storage.js.txt")
    tag = "<script>" + script.replace("__ADDED_LINES__", str(script.count("\n"))) + "</script>"  # so reported lines are those of the user's file
    head = _HEAD_RE.search(html)
    return html[: head.end()] + tag + html[head.end() :] if head else tag + html
