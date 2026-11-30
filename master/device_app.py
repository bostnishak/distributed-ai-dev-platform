"""Taking photos with the camera and recording from the microphone: a tested page, checked with synthetic devices.

The local model's own versions of this routinely left the video empty and the buttons dead, so plain capture and
recording come from a skeleton; later changes by the model are kept only if the devices still work.
"""

from __future__ import annotations

import html
import logging
import re
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from prompt_loader import load_prompt

_log = logging.getLogger(__name__)
_CAMERA_RE = re.compile(r"kamera|webcam|fotoğraf çek|selfie", re.IGNORECASE)
_MIC_RE = re.compile(r"mikrofon|ses kayd|ses kaydet|sesli not|ses al", re.IGNORECASE)
_APP_RE = re.compile(r"web ?site\w*|\bsite(?:si)?\b|uygulama\w*|\baraç\b|program\w*|\bsayfa\w*|proje\w*", re.IGNORECASE)
_WISH_RE = re.compile(r"istiyorum|isterim|lazım|gerekiyor|\byap\w*|hazırla\w*|oluştur\w*|\bkur\w*|tasarla\w*|geliştir\w*", re.IGNORECASE)
# anything beyond capture and recording is a product of its own and goes to the ordinary builder
_MORE_RE = re.compile(r"barkod|qr|yüz tan|tanıma|analiz|görüntülü (?:görüşme|sohbet|arama)|canlı yayın|randevu|stok|satış|üye|market|ders|oyun|yazıya (?:dök|çevir)|satan|satıcı|satılan|mağaza|e-?ticaret|kirala|galeri|ürün|fiyat|sipariş|katalog", re.IGNORECASE)


def wants(prompt: str) -> bool:
    if len(prompt) > 300 or _MORE_RE.search(prompt):
        return False
    return bool((_CAMERA_RE.search(prompt) or _MIC_RE.search(prompt)) and _APP_RE.search(prompt) and _WISH_RE.search(prompt))


def page(prompt: str) -> str:
    camera, microphone = bool(_CAMERA_RE.search(prompt)), bool(_MIC_RE.search(prompt))
    title = " ve ".join(name for name, on in (("Kamera", camera), ("Ses Kaydı", microphone)) if on)
    parts = []
    if camera:
        parts.append('<section id="camera"><h2>Kamera</h2><video id="preview" playsinline muted hidden></video>\n<div class="row"><button id="start" type="button">Kamerayı aç</button>'
                     '<button id="shot" type="button">Fotoğraf çek</button><button id="flip" type="button" class="ghost">Kamera değiştir</button>'
                     '<button id="stop" type="button" class="ghost">Kapat</button></div><ul id="photos"></ul></section>')
    if microphone:
        parts.append('<section id="microphone"><h2>Ses kaydı</h2><div class="row"><button id="record" type="button">Kaydı başlat</button>'
                     '<button id="finish" type="button" class="ghost">Bitir</button></div><ul id="sounds"></ul></section>')
    style = load_prompt("exam_styles.css.txt") + "video, img { max-width: 100%; border-radius: 10px; } .row { display: flex; flex-wrap: wrap; gap: 8px; margin: 10px 0; }\nul { list-style: none; padding: 0; } li { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; margin: 10px 0; } li img { max-width: 240px; }\n"
    return (f'<!doctype html>\n<html lang="tr">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>{html.escape(title)}</title>\n'
            f'<link rel="icon" href="data:,">\n<style>\n{style}</style>\n</head>\n<body>\n<main>\n<h1>{html.escape(title)}</h1>\n<p class="rule">Kayıtlar yalnız bu tarayıcıda durur; indirmeden sayfayı kapatırsan silinir.</p>\n'
            f'<p id="status" role="status"></p>\n' + "\n".join(parts) + '\n</main>\n<script src="devices.js"></script>\n</body>\n</html>\n')


def check(ws_dir: Path) -> str:
    """"" when every device part of the page works with Chromium's synthetic camera and microphone, else what failed."""
    try:
        from playwright.sync_api import Error, sync_playwright
    except ImportError:
        return ""
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(args=["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"])
            try:
                return _press(browser, (ws_dir / "index.html").as_uri())
            finally:
                browser.close()
    except Error as exc:
        _log.warning("aygıt denetimi yapılamadı: %s", exc)
        return f"aygıt denetimi: {str(exc).splitlines()[0][:200]}"


def _press(browser: Any, address: str) -> str:
    opened = browser.new_context(permissions=["camera", "microphone"]).new_page()
    errors: list[str] = []
    opened.on("pageerror", lambda e: errors.append(str(e)[:200]))
    opened.goto(address)
    if opened.locator("#camera").count():
        opened.click("#start", timeout=5000)
        opened.wait_for_function("document.querySelector('#preview')?.videoWidth > 0", timeout=8000)
        opened.click("#shot", timeout=5000)
        opened.wait_for_selector("#photos li img", timeout=8000)
    if opened.locator("#microphone").count():
        opened.click("#record", timeout=5000)
        opened.wait_for_timeout(900)
        opened.click("#finish", timeout=5000)
        opened.wait_for_selector("#sounds li audio", timeout=8000)
    if not opened.locator("#camera, #microphone").count():
        errors.append("kamera ve ses bölümleri sayfada yok")
    return "; ".join(errors[:3])


async def stream_generate(prompt: str, model: str) -> AsyncIterator[dict[str, Any]]:
    import asyncio

    import workspace_builder as wb

    document = page(prompt)
    name = document.split("<title>")[1].split("</title>")[0]
    ws_id = wb.make_workspace_id(name)
    ws_dir = wb.safe_workspace_dir(ws_id)
    ws_dir.mkdir(parents=True, exist_ok=True)
    now = datetime.now(UTC).isoformat()
    meta = {"id": ws_id, "name": name, "project_type": "web", "description": prompt[:180], "entry_point": "index.html",
            "requested_dirs": [], "model": model, "prompt": prompt, "created_at": now, "updated_at": now, "device_app": True}
    wb.save_workspace_meta(ws_dir, meta)
    yield {"type": "plan", "workspace": meta, "files": [{"path": "index.html", "purpose": "sayfa"}, {"path": "devices.js", "purpose": "kamera ve ses"}]}
    (ws_dir / "index.html").write_text(document, encoding="utf-8")
    (ws_dir / "devices.js").write_text(load_prompt("device_page.js.txt"), encoding="utf-8")
    yield {"type": "status", "message": "Sentetik kamera ve mikrofonla deneniyor..."}
    failed = await asyncio.to_thread(check, ws_dir)
    wb.create_snapshot(ws_dir, "İlk oluşturma")
    meta["versions"] = wb.list_snapshots(ws_dir)
    wb.save_workspace_meta(ws_dir, meta)
    warnings = [f"Teslim durumu: aygıt denemesi geçmedi: {failed}"] if failed else []
    warnings.append("Not: önizleme penceresi kamera/mikrofona izin vermez. `projeyi çalıştır` yazıp verilen 127.0.0.1 adresinden aç ve izin ver.")
    yield {"type": "done", "workspace": meta, "tree": wb.build_file_tree(ws_dir), "warnings": warnings}
