"""A change to a logo keeps the logo: same name, emblem and layout; only the colour or the lettering changes.

Without this a request to make the lettering bigger produced a different design on a different subject.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import poster_palettes

_ANOTHER_RE = re.compile(r"farklı|farkli|başka|baska|alternatif|beğenmedim|begenmedim|yeni (?:bir )?logo|sıfırdan", re.IGNORECASE)
_COLOUR_RE = re.compile(r"turkuaz|mavi|lacivert|yeşil|kırmızı|turuncu|mor|pembe|sarı|altın|gümüş|siyah|beyaz|gri|bordo|kahve\w*|renk", re.IGNORECASE)
_TEXT_RE = re.compile(r"yazı\w*|isim\w*|marka adı|harf\w*|metin\w*", re.IGNORECASE)
_ID_RE = re.compile(r"/api/assistant/media/(img-gen-[\w-]+)\.(?:png|svg)")


def _path(file_id: str) -> Path:
    import multimodal_studio as mms

    folder = mms.media_dir() / "specs"
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f"{file_id}.json"


def save(file_id: str, spec: dict[str, Any]) -> None:
    _path(file_id).write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")


def revision(prompt: str, history: list[dict[str, Any]] | None, palettes: list[str]) -> dict[str, Any] | None:
    """The previous logo's design with the requested change, or None when this is not a change to a logo."""
    if _ANOTHER_RE.search(prompt):
        return None
    said = next((str(m.get("text") or "") for m in reversed(history or []) if m.get("role") == "assistant"), "")
    found = _ID_RE.findall(said)
    if not found or not _path(found[-1]).is_file():
        return None
    spec = json.loads(_path(found[-1]).read_text(encoding="utf-8"))
    if _COLOUR_RE.search(prompt):
        spec["palette"] = poster_palettes.pick(prompt, 0, palettes)
    if _TEXT_RE.search(prompt):
        scale = float(spec.get("text_scale") or 1.0)
        if re.search(r"büyü|iri|kalın", prompt, re.IGNORECASE):
            spec["text_scale"] = round(min(scale * 1.25, 1.6), 2)
        elif re.search(r"küçü|ince", prompt, re.IGNORECASE):
            spec["text_scale"] = round(max(scale * 0.8, 0.6), 2)
    return spec


def scaled(svg: str, spec: dict[str, Any]) -> str:
    """The lettering made bigger or smaller; the emblem is untouched."""
    scale = float(spec.get("text_scale") or 1.0)
    if scale == 1.0:
        return svg
    return re.sub(r'(<text\b[^>]*?font-size=")(\d+(?:\.\d+)?)(")', lambda m: f"{m[1]}{float(m[2]) * scale:.0f}{m[3]}", svg)
