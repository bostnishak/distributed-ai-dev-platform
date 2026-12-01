"""A reminder app (water first of all): count towards a daily goal and be reminded every so often.

The model used to build a page with no timer at all. In the Android package the reminders arrive while the app is
closed; in a browser only while the page is open, and the page says which of the two it is.
"""

from __future__ import annotations

import re
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

from prompt_loader import load_prompt

_WATER_RE = re.compile(r"\bsu\s+(?:içme\w*|içtiğ\w*|takip|hatırlat\w*)|water\s+(?:reminder|tracker|drink)", re.IGNORECASE)
_REMINDER_RE = re.compile(r"hatırlatıcı|hatırlatan|hatırlatma\s+uygulama|reminder app", re.IGNORECASE)
_ELSE_RE = re.compile(r"servis|\bapi\b|backend|randevu|takvim|ekranlar\s*:|sayfalar\s*:|ödeme|fatura|python", re.IGNORECASE)
# what each kind of reminder is called and says
_WATER = ("Su Hatırlatıcı", "bardak", "Bir bardak içtim", "Su içme zamanı.")
_ANY = ("Hatırlatıcı", "kez", "Yaptım", "Hatırlatma zamanı.")
_FILES = (("index.html", "reminder.html.txt"), ("app.js", "reminder.js.txt"), ("styles.css", "reminder.css.txt"))


def wants(prompt: str) -> bool:
    return len(prompt) <= 400 and bool(_WATER_RE.search(prompt) or _REMINDER_RE.search(prompt)) and not _ELSE_RE.search(prompt)


def files(prompt: str) -> dict[str, str]:
    title, unit, add, message = _WATER if _WATER_RE.search(prompt) or re.search(r"\bsu\b", prompt, re.IGNORECASE) else _ANY
    marks = {"__TITLE__": title, "__UNIT__": unit, "__ADD__": add, "__MESSAGE__": message}
    made = {}
    for name, source in _FILES:
        text = load_prompt(source)
        for mark, value in marks.items():
            text = text.replace(mark, value)
        made[name] = text + "\n"
    return made


async def stream_generate(prompt: str) -> AsyncIterator[dict[str, Any]]:
    import done_gate
    import workspace_builder as wb

    made = files(prompt)
    title = made["index.html"].split("<title>")[1].split("</title>")[0]
    ws_id = wb.make_workspace_id(title)
    ws_dir = wb.safe_workspace_dir(ws_id)
    ws_dir.mkdir(parents=True, exist_ok=True)
    now = datetime.now(UTC).isoformat()
    meta = {"id": ws_id, "name": title, "project_type": "web", "description": prompt[:180], "entry_point": "index.html",
            "requested_dirs": [], "model": "platform-sablonu", "prompt": prompt, "created_at": now, "updated_at": now}
    wb.save_workspace_meta(ws_dir, meta)
    yield {"type": "plan", "workspace": meta, "files": [{"path": name, "purpose": "uygulama"} for name in made]}
    for name, text in made.items():
        (ws_dir / name).write_text(text, encoding="utf-8")
    wb.create_snapshot(ws_dir, "İlk oluşturma")
    meta["versions"] = wb.list_snapshots(ws_dir)
    wb.save_workspace_meta(ws_dir, meta)
    warnings = ["Not: uygulamayı model yazmadı; platformun sınanmış hatırlatıcısı kondu: günlük hedef, sayaç, 7 günlük geçmiş, ayarlanabilir aralıkla hatırlatma. "
                "Tarayıcıda hatırlatma yalnız sayfa açıkken gelir; Android paketinde uygulama kapalıyken de gelir."]
    yield await done_gate.apply(ws_dir, {"type": "done", "workspace": meta, "tree": wb.build_file_tree(ws_dir), "warnings": warnings})
