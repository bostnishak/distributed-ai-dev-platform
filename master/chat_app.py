"""A real-time chat between two browsers: a small tested server and page, started and tried before it is handed over.

The model used to build a one-browser page with invented message counts, because a chat needs a server it never wrote.
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from prompt_loader import load_prompt

_WANTS_RE = re.compile(r"(?:gerçek zamanlı|canlı)\s+(?:\w+\s+){0,2}?(?:sohbet|mesajlaşma|chat)|(?:sohbet|mesajlaşma|chat)\s+(?:uygulama|oda|site|app)\w*|mesajlaşabil\w*|real[- ]?time chat|chat app", re.IGNORECASE)
_ELSE_RE = re.compile(r"\bbot\b|chatbot|yapay zeka|android|\bios\b|\bapi\b|backend|arka uç|python değil|java\b|react|\bgo\b", re.IGNORECASE)
_FILES = (("server.py", "chat_server.py.txt"), ("static/index.html", "chat_page.html.txt"), ("static/app.js", "chat_page.js.txt"), ("static/styles.css", "chat_page.css.txt"))


def wants(prompt: str) -> bool:
    return len(prompt) <= 600 and bool(_WANTS_RE.search(prompt)) and not _ELSE_RE.search(prompt)


def write_files(ws_dir: Path, title: str) -> None:
    (ws_dir / "static").mkdir(parents=True, exist_ok=True)
    for path, source in _FILES:
        (ws_dir / path).write_text(load_prompt(source).replace("__TITLE__", title) + "\n", encoding="utf-8")


def two_clients(url: str) -> str:
    """"" when one browser's message reaches another through the running server, else what went wrong."""
    try:
        with httpx.Client(base_url=url, timeout=30) as first, httpx.Client(base_url=url, timeout=30) as second:
            before = second.get("/api/messages", params={"after": 0, "name": "deneme-b", "now": 1}).json()["messages"]
            last = before[-1]["id"] if before else 0
            sent = first.post("/api/messages", json={"name": "deneme-a", "text": "teslim denemesi"})
            if sent.status_code != 201:
                return f"mesaj gönderilemedi ({sent.status_code})"
            got = second.get("/api/messages", params={"after": last, "name": "deneme-b"}).json()["messages"]
            return "" if any(m["text"] == "teslim denemesi" for m in got) else "gönderilen mesaj ikinci istemciye ulaşmadı"
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        return f"sunucuya ulaşılamadı: {exc}"


def _try_it(ws_dir: Path, meta: dict[str, Any]) -> tuple[str, str]:
    """(delivery state, what to tell) after starting the chat and passing a message between two clients."""
    import project_run

    try:
        url = project_run.start(ws_dir, meta)["url"]
    except (OSError, ValueError) as exc:
        return "INCOMPLETE", f"Teslim durumu: DENENEMEDİ (çalıştığını söyleyemem): {str(exc)[:200]}"
    try:
        problem = two_clients(url)
    finally:
        project_run.stop(ws_dir.name)
        (ws_dir / ".data" / "chat.db").unlink(missing_ok=True)  # the trial messages are not the user's
    if problem:
        return "INCOMPLETE", f"Teslim durumu: ÇALIŞMIYOR: {problem}"
    return "COMPLETED", "Teslim durumu: DENENDİ. Sunucu açıldı ve bir istemcinin yazdığı mesaj diğerine ulaştı."


async def stream_generate(prompt: str) -> AsyncIterator[dict[str, Any]]:
    import workspace_builder as wb

    title = "Sohbet Odası"
    ws_id = wb.make_workspace_id(title)
    ws_dir = wb.safe_workspace_dir(ws_id)
    ws_dir.mkdir(parents=True, exist_ok=True)
    now = datetime.now(UTC).isoformat()
    meta = {"id": ws_id, "name": title, "project_type": "web", "description": prompt[:180], "entry_point": "server.py", "web_database": True,
            "requested_dirs": ["static"], "model": "platform-sablonu", "prompt": prompt, "created_at": now, "updated_at": now}
    wb.save_workspace_meta(ws_dir, meta)
    yield {"type": "plan", "workspace": meta, "files": [{"path": path, "purpose": "sohbet"} for path, _ in _FILES]}
    write_files(ws_dir, title)
    wb.create_snapshot(ws_dir, "İlk oluşturma")
    meta["versions"] = wb.list_snapshots(ws_dir)
    wb.save_workspace_meta(ws_dir, meta)
    yield {"type": "status", "message": "Sunucu başlatılıyor ve iki istemci arasında mesaj deneniyor..."}
    state, verdict = await asyncio.to_thread(_try_it, ws_dir, meta)
    warnings = [verdict,
                "Not: sohbeti model yazmadı; platformun sınanmış sohbet sunucusu kondu: gerçek zamanlı mesajlar, çevrimiçi listesi, ad değiştirme, SQLite'ta geçmiş. Giriş/parola yok; herkes istediği adı kullanır.",
                "Çalıştırmak için `projeyi çalıştır` yaz ve adresi iki ayrı tarayıcıda aç. Başka cihazdan için `ağa aç` yaz."]
    yield {"type": "done", "workspace": meta, "tree": wb.build_file_tree(ws_dir), "warnings": warnings, "delivery": state}
