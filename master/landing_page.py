"""A one-page presentation site: the platform builds the page, the model only writes the words.

A local coder model spent eight minutes on such a page and handed over one that looked for elements it never made.
Prices, opening hours, address and phone are shown only when the user wrote them; otherwise they are left to fill in.
"""

from __future__ import annotations

import html
import re
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

import json_repair
from prompt_loader import load_prompt

_WANTS_RE = re.compile(r"(?:tanıtım|açılış|karşılama)\s+(?:site|sayfa)\w*|tek\s+sayfalık\s+(?:\w+\s+){0,3}?(?:site|sayfa)\w*|\blanding\s+page\b", re.IGNORECASE)
_ELSE_RE = re.compile(r"\bapi\b|servis|python|sunucu|veri ?tabanı|ekranlar\s*:|sayfalar\s*:|react|vue|angular|ödeme|sepet|giriş", re.IGNORECASE)
_BLANK = "[doldurun]"
_ASK = ('Yalnız JSON döndür: {"name": "işletme adı", "tagline": "tek cümle", "about": "2-3 cümle", "section": "ürün/hizmet bölümünün adı (ör. Menü)", '
        '"items": [{"category": "kategori", "name": "ad", "description": "kısa açıklama"}]}. 6-9 öğe, 2-4 kategori. Fiyat, saat, adres, telefon, ödül, yıl ya da sayı yazma.')


def wants(prompt: str) -> bool:
    return len(prompt) <= 400 and bool(_WANTS_RE.search(prompt)) and not _ELSE_RE.search(prompt)


def _clean(value: Any, limit: int, fallback: str = "") -> str:
    return html.escape(" ".join(str(value or "").split())[:limit] or fallback)


def facts_of(prompt: str) -> dict[str, str]:
    """Contact details and hours, only as the user wrote them."""
    phone = re.search(r"(\+?\d[\d\s()-]{9,16}\d)", prompt)
    email = re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", prompt)
    hours = re.search(r"(\d{1,2}[.:]\d{2}\s*[-\u2013]\s*\d{1,2}[.:]\d{2})", prompt)
    address = re.search(r"adres\w*\s*[:=]\s*([^.;\n]{5,80})", prompt, re.IGNORECASE)
    return {"phone": phone.group(1) if phone else _BLANK, "email": email.group(0) if email else _BLANK,
            "hours": hours.group(1) if hours else _BLANK, "address": address.group(1).strip() if address else _BLANK}


def page(data: dict[str, Any], prompt: str) -> str:
    facts = {key: html.escape(value) for key, value in facts_of(prompt).items()}
    name = _clean(data.get("name"), 60, "İşletmeniz")
    section = _clean(data.get("section"), 30, "Menü" if re.search(r"menü|kahve|restoran|lokanta|pastane", prompt, re.IGNORECASE) else "Hizmetler")
    items = [i for i in data.get("items") or [] if isinstance(i, dict) and str(i.get("name") or "").strip()][:12]
    items = items or [{"category": "Genel", "name": _BLANK, "description": "Ürün ya da hizmetinizi yazın."}]
    categories = list(dict.fromkeys(_clean(i.get("category"), 30, "Genel") for i in items))
    filters = '<button type="button" class="active" data-filter="">Tümü</button>' + "".join(f'<button type="button" data-filter="{c}">{c}</button>' for c in categories)
    cards = "".join(f'<article class="card" data-category="{_clean(i.get("category"), 30, "Genel")}"><h3>{_clean(i.get("name"), 50)}</h3><p>{_clean(i.get("description"), 140)}</p>'
                    f"<strong>Fiyat: {_BLANK}</strong></article>" for i in items)
    days = "".join(f"<tr><th>{day}</th><td>{facts['hours']}</td></tr>" for day in ("Hafta içi", "Cumartesi", "Pazar"))
    return (f'<!doctype html>\n<html lang="tr">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>{name}</title>\n'
            '<link rel="icon" href="data:,">\n<link rel="stylesheet" href="styles.css">\n</head>\n<body>\n'
            f'<header><strong>{name}</strong><button type="button" id="menu-toggle" aria-expanded="false" aria-controls="nav">Bölümler</button>'
            f'<nav id="nav"><a href="#about">Hakkımızda</a><a href="#items">{section}</a><a href="#hours">Saatler</a><a href="#contact">İletişim</a></nav></header>\n<main>\n'
            f'<section class="hero"><h1>{name}</h1><p>{_clean(data.get("tagline"), 140)}</p><a class="button" href="#items">{section} bölümüne bak</a></section>\n'
            f'<section id="about"><h2>Hakkımızda</h2><p>{_clean(data.get("about"), 500, _BLANK)}</p></section>\n'
            f'<section id="items"><h2>{section}</h2><div class="filters">{filters}</div><div class="grid">{cards}</div></section>\n'
            f'<section id="hours"><h2>Çalışma saatleri</h2><table><tbody>{days}</tbody></table></section>\n'
            f'<section id="contact"><h2>İletişim</h2><p>Adres: {facts["address"]}<br>Telefon: {facts["phone"]}<br>E-posta: {facts["email"]}</p>'
            '<form id="contact-form" novalidate><label>Ad<input name="name" autocomplete="name"></label><label>E-posta<input name="email" type="email" autocomplete="email"></label>'
            '<label>Mesaj<textarea name="message" rows="4"></textarea></label><button type="submit">Gönder</button><p id="form-status" role="status"></p></form></section>\n'
            f'</main>\n<footer>{name}</footer>\n<script src="app.js"></script>\n</body>\n</html>\n')


async def stream_generate(prompt: str, model: str) -> AsyncIterator[dict[str, Any]]:
    import done_gate
    import workspace_builder as wb

    yield {"type": "status", "message": "Sayfanın metinleri yazılıyor..."}
    data = json_repair.loads_top(await wb._ollama_generate(model, _ASK, prompt, num_predict=900, temperature=0.3)) or {}
    title = " ".join(str(data.get("name") or "Tanıtım Sitesi").split())[:50]
    ws_id = wb.make_workspace_id(title)
    ws_dir = wb.safe_workspace_dir(ws_id)
    ws_dir.mkdir(parents=True, exist_ok=True)
    now = datetime.now(UTC).isoformat()
    meta = {"id": ws_id, "name": title, "project_type": "web", "description": prompt[:180], "entry_point": "index.html",
            "requested_dirs": [], "model": model, "prompt": prompt, "created_at": now, "updated_at": now}
    wb.save_workspace_meta(ws_dir, meta)
    yield {"type": "plan", "workspace": meta, "files": [{"path": "index.html", "purpose": "sayfa"}, {"path": "styles.css", "purpose": "görünüm"}, {"path": "app.js", "purpose": "menü ve form"}]}
    (ws_dir / "index.html").write_text(page(data, prompt), encoding="utf-8")
    (ws_dir / "styles.css").write_text(load_prompt("landing.css.txt") + "\n", encoding="utf-8")
    (ws_dir / "app.js").write_text(load_prompt("landing.js.txt") + "\n", encoding="utf-8")
    wb.create_snapshot(ws_dir, "İlk oluşturma")
    meta["versions"] = wb.list_snapshots(ws_dir)
    wb.save_workspace_meta(ws_dir, meta)
    warnings = ["Not: sayfanın yapısını platform kurdu, metinleri model yazdı: bölümler, kategori süzgeci, telefon görünümü ve doğrulamalı iletişim formu. Form henüz bir sunucuya göndermez.",
                f"Eksik: fiyatlar ve yazmadığın saat, adres, telefon bilgileri uydurulmadı; sayfada {_BLANK} yazan yerleri doldur."]
    yield await done_gate.apply(ws_dir, {"type": "done", "workspace": meta, "tree": wb.build_file_tree(ws_dir), "warnings": warnings})
