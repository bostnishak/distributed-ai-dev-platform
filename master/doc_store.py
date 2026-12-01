"""What each produced document is made of, kept so that a later "shorten the introduction" changes that file."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

_LINK_RE = re.compile(r"/api/assistant/media/((?:doc|pres)-[\w-]+)\.(docx|pdf|pptx|xlsx|csv)")
_ID_RE = re.compile(r"^(?:doc|pres)-[\w-]+$")


def _folder() -> Path:
    import multimodal_studio as mms

    folder = mms.media_dir() / "specs"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def save(file_id: str, kind: str, spec: dict[str, Any]) -> None:
    """`kind` is "blocks" (reports), "sections" (slides and tables) or "workbook" (spreadsheets)."""
    if _ID_RE.match(file_id):
        (_folder() / f"{file_id}.json").write_text(json.dumps({"kind": kind, "spec": spec}, ensure_ascii=False, default=str), encoding="utf-8")


def save_sections(file_id: str, content: Any) -> None:
    save(file_id, "sections", {"title": content.title, "summary": content.summary, "sections": content.sections, "table_headers": content.headers, "table_rows": content.rows, "lang": content.lang})


def save_deck(result: dict[str, Any]) -> None:
    """The slides of a deck as parts, one per slide after the cover."""
    sections = [{"heading": str(s.get("title") or ""), "content": "\n".join([*map(str, s.get("bullets") or []), *([str(s["key_fact"])] if s.get("key_fact") else [])])}
                for s in result.get("slides") or []]
    save(Path(str(result.get("filename") or "")).stem, "sections", {"title": result.get("title") or "", "summary": result.get("subtitle") or "", "sections": sections, "table_headers": [], "table_rows": []})


def save_sources(file_id: str, text: str) -> None:
    """What the sources of a document said, to compare its figures with."""
    if _ID_RE.match(file_id) and text.strip():
        (_folder() / f"{file_id}.sources.txt").write_text(text, encoding="utf-8")


def sources_of(file_id: str) -> str:
    path = _folder() / f"{file_id}.sources.txt"
    return path.read_text(encoding="utf-8") if _ID_RE.match(file_id) and path.is_file() else ""


def load(file_id: str) -> dict[str, Any] | None:
    path = _folder() / f"{file_id}.json"
    if not _ID_RE.match(file_id) or not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return None


def last_document(history: str) -> tuple[str, str] | None:
    """(file id, format) when the latest thing the assistant delivered in this conversation is a document."""
    try:
        items = json.loads(history or "[]")
    except (json.JSONDecodeError, TypeError, RecursionError):
        return None
    for item in reversed(items if isinstance(items, list) else []):
        if not isinstance(item, dict) or item.get("role") != "assistant":
            continue
        if item.get("workspace"):
            return None  # a project came after it: the talk is about that now
        if found := _LINK_RE.findall(str(item.get("text") or "")):
            return found[-1]
    return None
