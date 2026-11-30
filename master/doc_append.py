"""Adding a part to an uploaded Word file: the file is opened and appended to, so nothing in it is rewritten."""

from __future__ import annotations

import io
import re
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

import doc_revise

_WANTS_RE = re.compile(r"(?:bölüm\w*|başlı[kğ]\w*|paragraf\w*|özet\w*|sonuç\w*|kaynakça|ek)\b[^.?!]{0,60}\bekle|\bekle\w*[^.?!]{0,40}(?:bölüm|başlık|paragraf)", re.IGNORECASE)
_REWRITE_RE = re.compile(r"yeniden yaz|baştan yaz|özetle(?:\b|yip)|çevir", re.IGNORECASE)


def wanted(prompt: str, filename: str) -> bool:
    return filename.lower().endswith(".docx") and bool(_WANTS_RE.search(prompt)) and not _REWRITE_RE.search(prompt)


def appended(raw: bytes, heading: str, text: str) -> tuple[bytes, int]:
    """(the file with the part added at its end, how many paragraphs it had before)."""
    from docx import Document

    document = Document(io.BytesIO(raw))
    before = len(document.paragraphs)
    styles = {s.name for s in document.styles}
    title = document.add_paragraph(heading)
    if "Heading 1" in styles:
        title.style = document.styles["Heading 1"]
    else:
        title.runs[0].bold = True
    for chunk in (c.strip() for c in re.split(r"\n\s*\n|\n(?=[-*] )", text) if c.strip()):
        paragraph = document.add_paragraph(chunk[2:] if chunk.startswith(("- ", "* ")) else " ".join(chunk.split()))
        if chunk.startswith(("- ", "* ")) and "List Bullet" in styles:
            paragraph.style = document.styles["List Bullet"]
    out = io.BytesIO()
    document.save(out)
    return out.getvalue(), before


async def stream(prompt: str, raw: bytes) -> AsyncIterator[Any]:
    from docx import Document

    import multimodal_studio as mms

    yield "Dosyan açılıyor; var olan metne dokunmadan yeni bölüm ekleniyor...\n\n"
    heading = "Kaynakça" if re.search(r"kaynakça", prompt, re.IGNORECASE) else doc_revise._heading_wanted(prompt)
    context = "\n".join(p.text for p in Document(io.BytesIO(raw)).paragraphs)[:5000]
    if heading == "Kaynakça":
        text = "[Kaynakları buraya ekleyin; kaynak uydurmuyorum.]"
    else:
        text = await doc_revise._ask(f"\"{heading}\" başlıklı yeni bölümü yaz. İstek: {prompt}\n\nBelgenin içeriği:\n{context}", "")
    if not text:
        yield "**Hiçbir şey değiştirmedim:** yeni bölümün metni üretilemedi. Tekrar dener misin?"
        return
    data, before = appended(raw, heading, text)
    name = f"doc-{datetime.now(UTC).strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}.docx"
    (mms.media_dir() / name).write_bytes(data)
    url = f"/api/assistant/media/{name}"
    yield {"type": "artifact", "kind": "document", "format": "docx", "url": url}
    yield f"## \"{heading}\" bölümü eklendi\nDosyandaki {before} paragrafa dokunulmadı; yeni bölüm sona eklendi.\n\n- **İndir:** [Güncellenmiş belge (.docx)]({url})\n"
