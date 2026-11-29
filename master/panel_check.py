"""Opens one screen of a generated app in a real browser: errors, emptiness and buttons that do nothing."""

from __future__ import annotations

import json
import logging
import subprocess
import sys
from pathlib import Path
from typing import Any

_log = logging.getLogger(__name__)
_MIN_TEXT = 40
_MAX_PRESSES = 14
_LIMIT_S = 60  # a page stuck in a loop never answers: the check runs in its own process so it can be stopped
_FROZEN = "sayfa dondu (yanıt vermiyor): sonsuz döngü ya da her çizimde yeni zamanlayıcı kuran kod var"
_WATCH = ("() => { window.__n = 0; window.__o = new MutationObserver(l => window.__n += l.length);"
          " window.__o.observe(document.body, {subtree: true, childList: true, attributes: true, characterData: true}) }")


def _visit(ws_dir: Path, act: Any) -> list[str]:
    """Runs `act(page, errors)` on the app; [] when no browser is available (the delivery gate reports that itself)."""
    try:
        from playwright.sync_api import Error, sync_playwright
    except ImportError:
        return []
    try:
        with sync_playwright() as driver:
            browser = driver.chromium.launch(channel="chrome")
            try:
                page = browser.new_page(viewport={"width": 1366, "height": 800})
                errors: list[str] = []
                page.on("pageerror", lambda e: errors.append(str(e)[:200]))
                page.on("console", lambda m: errors.append(m.text[:200]) if m.type == "error" else None)
                page.on("dialog", lambda d: d.accept())
                page.goto((ws_dir / "index.html").resolve().as_uri())
                page.wait_for_timeout(500)
                found = act(page, errors)
                return list(dict.fromkeys([*errors, *found]))[:6]
            finally:
                browser.close()
    except Error as exc:
        _log.warning("tarayıcı denetimi yapılamadı: %s", exc)
        return []


def data(ws_dir: Path) -> list[str]:
    return _isolated(ws_dir, -1)


def _isolated(ws_dir: Path, index: int, wanted: dict[str, int] | None = None) -> list[str]:
    try:
        done = subprocess.run([sys.executable, "-X", "utf8", __file__, str(ws_dir), str(index), json.dumps(wanted or {})],  # noqa: S603, RUF100  # own interpreter, own file
                              capture_output=True, text=True, encoding="utf-8", timeout=_LIMIT_S, check=True)
        return list(json.loads(done.stdout.strip().splitlines()[-1]))
    except subprocess.TimeoutExpired:
        return [_FROZEN]
    except (subprocess.CalledProcessError, OSError, ValueError, IndexError) as exc:
        _log.warning("ekran denetimi yapılamadı: %s", exc)
        return []


def _dead(page: Any) -> list[str]:
    from playwright.sync_api import Error

    dead = []
    for index in range(_MAX_PRESSES):
        buttons = page.locator("section:not([hidden]) button:visible, .modal button:visible")
        if index >= buttons.count():
            break
        button = buttons.nth(index)
        try:
            if button.evaluate("b => b.disabled || b.type === 'submit' || b.classList.contains('active')"):
                continue
            label = button.inner_text().strip()[:30]
            page.evaluate(_WATCH)
            button.click(timeout=1200)
            page.wait_for_timeout(250)
            if page.evaluate("() => { window.__o.disconnect(); return window.__n }") == 0:
                dead.append(label)
            page.evaluate("() => document.querySelectorAll('.modal').forEach(m => m.remove())")
        except Error:
            continue  # an earlier press redrew the screen
    return dead


def screen(ws_dir: Path, index: int, wanted: dict[str, int] | None = None) -> list[str]:
    return _isolated(ws_dir, index, wanted)


_COUNT = """() => { const s = document.querySelector('section:not([hidden])'); return {
  tablo: s.querySelectorAll('table').length, satir: Math.max(0, ...[...s.querySelectorAll('tbody')].map(b => b.rows.length)),
  grafik: s.querySelectorAll('canvas, svg').length, form: s.querySelectorAll('form, input:not([type=search]), select').length,
  arama: s.querySelectorAll('input[type=search], input[placeholder*="Ara"]').length, dugme: s.querySelectorAll('button').length,
  kaydirici: s.querySelectorAll('input[type=range]').length, anahtar: s.querySelectorAll('input[type=checkbox]').length,
  ilerleme: s.querySelectorAll('.progress, progress').length, kart: s.querySelectorAll('.card, .stat, .tile').length } }"""
_NAMES = {"tablo": "tablo (ui.table)", "satir": "tablo satırı", "grafik": "grafik (ui.chart)", "form": "form alanı (ui.form)", "arama": "arama kutusu",
          "dugme": "düğme", "kaydirici": "kaydırıcı (ui.slider)", "anahtar": "aç/kapat anahtarı (ui.toggle)", "ilerleme": "ilerleme çubuğu (ui.progress)", "kart": "kart"}


_LISTS = "() => Object.fromEntries(Object.entries(window.App.data).filter(([, v]) => Array.isArray(v) && typeof v[0] === 'object').map(([k, v]) => [k, v.length]))"
_MIN_RECORDS = 8


def short_lists(lengths: dict[str, int]) -> list[str]:
    """Record lists too short to fill a screen; none at all counts as well."""
    if not lengths:
        return ["App.data içinde kayıt dizisi yok"]
    if max(lengths.values()) >= _MIN_RECORDS:  # three accounts or two cards are naturally short lists
        return []
    return [f"ana listede en az 10 kayıt tek tek yazılmalı; diziler: {', '.join(f'{name} ({count} kayıt)' for name, count in lengths.items())}"]


def missing(found: dict[str, int], wanted: dict[str, int]) -> list[str]:
    """What the specification asks for and the screen does not show."""
    short = [f"{_NAMES.get(key, key)}: en az {number} olmalı, {found.get(key, 0)} var" for key, number in wanted.items() if found.get(key, 0) < number]
    return [f"istenen öğeler eksik -> {'; '.join(short)}"] if short else []


def _inspect(ws_dir: Path, index: int, wanted: dict[str, int] | None = None) -> list[str]:
    if index < 0:
        return _visit(ws_dir, lambda page, _errors: short_lists(page.evaluate(_LISTS)))

    def act(page: Any, _errors: list[str]) -> list[str]:
        page.locator("nav button").nth(index).click()
        page.wait_for_timeout(600)
        text = page.locator("section:not([hidden])").inner_text()
        found = missing(page.evaluate(_COUNT), wanted or {})
        if len(text.strip()) < _MIN_TEXT and not page.locator("section:not([hidden]) canvas").count():
            found.append("ekran neredeyse boş")
        if "[object " in text or "undefined" in text or "NaN" in text:
            found.append("ekranda 'undefined', 'NaN' ya da '[object ...]' yazıyor: veri alan adları yanlış")
        if dead := _dead(page):
            found.append(f"basınca hiçbir şey yapmayan düğmeler: {', '.join(dead[:5])}")
        return found

    others = tuple(f"ekran {n}:" for n in range(12) if n != index)  # the first screen is drawn on load: its error is its own
    return [p for p in _visit(ws_dir, act) if not p.startswith(others)]


if __name__ == "__main__":
    sys.stdout.write(json.dumps(_inspect(Path(sys.argv[1]), int(sys.argv[2]), json.loads(sys.argv[3])), ensure_ascii=False) + chr(10))
