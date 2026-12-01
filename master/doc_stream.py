"""A new document from the chat: build the file, check it opens, say what is in it and what is not backed by anything."""

from __future__ import annotations

import json
import re

import httpx
from fastapi.responses import StreamingResponse

import doc_store
import figure_context
import office_verify
import reply_labels
from document_chart import chart_series

FIGURES_NOTE = "> **Not:** şu rakamlar ne isteğinde ne de bulunan kaynak metinlerinde geçiyor, yerel model yazdı: {}. Kullanmadan önce kontrol et ya da verileri kendin yazıp yeniden iste."
CONTEXT_NOTE = "> **Not:** şu rakamlar kaynaklarda geçiyor ama başka bir şeyden söz eden cümlelerde: {}. Yanlış yere yazılmış olabilir; kaynağından doğrula."
# a share, a money amount or a large count stated as fact
_FIGURE_RE = re.compile(r"%\s?\d+(?:[.,]\d+)?|\d+(?:[.,]\d+)?\s?%|\b\d+(?:[.,]\d+)?\s*(?:milyon|milyar|trilyon|million|billion)\b", re.IGNORECASE)


_COUNTS_RE = re.compile(r"%|pay[ıi]?\b|oran|adet|satış|milyon|milyar|bin\b|tutar|gelir", re.IGNORECASE)


def unbacked_figures(prompt: str, file_id: str) -> list[str]:
    """Figures in the document that the user did not write."""
    record = doc_store.load(file_id)
    if not record:
        return []
    said = {re.sub(r"\D", "", f) for f in re.findall(r"\d+(?:[.,]\d+)?", prompt)}
    tables = [b for b in record["spec"].get("blocks") or [] if b.get("type") == "table" and any(_COUNTS_RE.search(str(h)) for h in b.get("headers") or [])]
    tabled = [str(cell) for b in tables for row in b.get("rows") or [] for cell in row[1:] if re.fullmatch(r"[\d.,]+", str(cell))]
    found = {re.sub(r"\D", "", f) for f in re.findall(r"\d+(?:[.,]\d+)?", doc_store.sources_of(file_id))}
    return [f for f in dict.fromkeys([*_FIGURE_RE.findall(json.dumps(record["spec"], ensure_ascii=False)), *tabled]) if re.sub(r"\D", "", f) not in said | found]


def misplaced_figures(file_id: str) -> list[str]:
    record, sources = doc_store.load(file_id), doc_store.sources_of(file_id)
    return figure_context.doubtful(record["spec"], sources) if record and sources else []


def build(prompt: str, doc_fmt: str, context_text: str = "") -> StreamingResponse:
    import assistant_stream_fastpaths as fp
    import document_factory as df

    async def _gen():
        try:
            res = await office_verify.verified(df.generate_document_deliverable(prompt, doc_fmt, context_text=context_text), doc_fmt)
            lb = reply_labels.labels(prompt)
            md = [
                f"## {res['title']} ({doc_fmt.upper()} {lb['file_ready']})", res.get("summary") or "", "",
                f"- **{lb['download']}:** [{res['title']} (.{doc_fmt} {lb['get']})]({res['url']})", "",
            ]
            headers, rows = res.get("table_headers") or [], res.get("table_rows") or []
            if headers and rows:
                md.extend([
                    "| " + " | ".join(str(h) for h in headers) + " |",
                    "|" + "|".join("---" for _ in headers) + "|",
                    *("| " + " | ".join(str(c) for c in r[: len(headers)]) + " |" for r in rows[:15]),
                ])
            if doc_fmt in ("docx", "pdf") and re.search(r"(grafik|chart|diyagram)", prompt, re.I) and chart_series([str(h) for h in headers], rows) is None:
                md.extend(["", f"> **{lb['note']}:** {lb['chart_note']}"])
            if not context_text and (loose := unbacked_figures(prompt, res.get("file_id", ""))):
                md.extend(["", FIGURES_NOTE.format(", ".join(loose[:8]))])
            if odd := misplaced_figures(res.get("file_id", "")):
                md.extend(["", CONTEXT_NOTE.format(", ".join(odd[:8]))])
            yield fp.sse_event({"type": "artifact", "kind": "document", "format": doc_fmt, "url": res["url"]})
            yield fp.sse_event({"type": "token", "content": "\n".join(md)})
            yield fp.sse_event({"type": "done", "model": res["model"], "task_type": "dokuman"})
        except (httpx.HTTPError, OSError, ValueError, TypeError, KeyError, RuntimeError, ImportError) as exc:
            yield fp.sse_event({"type": "error", "content": str(exc)})

    return StreamingResponse(_gen(), media_type="text/event-stream")
