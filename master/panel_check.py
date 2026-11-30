"""Opens one screen of a generated app in a real browser: errors, emptiness and buttons that do nothing."""

from __future__ import annotations

import json
import logging
import subprocess
import sys
from pathlib import Path
from typing import Any

from prompt_loader import load_prompt

_log = logging.getLogger(__name__)
ERROR = "hata: "  # an error of the page itself: such a screen is broken, not merely incomplete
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
                page.on("console", lambda m: errors.append(m.text[:200]) if m.type == "error" and "Failed to load resource" not in m.text else None)  # a missing picture is not a code error
                page.on("dialog", lambda d: d.accept())
                page.goto((ws_dir / "index.html").resolve().as_uri())
                page.wait_for_timeout(500)
                found = act(page, errors)
                return list(dict.fromkeys([*(ERROR + e for e in errors), *found]))[:6]
            finally:
                browser.close()
    except Error as exc:
        _log.warning("tarayıcı denetimi yapılamadı: %s", exc)
        return []


def records(ws_dir: Path) -> dict[str, Any]:
    """{list name: first record} of App.data ({} when it cannot be read)."""
    seen = _isolated(ws_dir, -3)
    try:
        return dict(json.loads(seen[0])) if seen else {}
    except ValueError:
        return {}


def data(ws_dir: Path) -> list[str]:
    return _isolated(ws_dir, -1)


def _isolated(ws_dir: Path, index: int, wanted: dict[str, int] | None = None) -> list[str]:
    try:
        done = subprocess.run([sys.executable, "-X", "utf8", __file__, str(ws_dir), str(index), json.dumps(wanted or {})],  # noqa: S603, RUF100  # own interpreter, own file
                              capture_output=True, text=True, encoding="utf-8", timeout=_LIMIT_S, check=True)
        return list(json.loads(done.stdout.strip().split("\n")[-1]))
    except subprocess.TimeoutExpired:
        return [_FROZEN]
    except (subprocess.CalledProcessError, OSError, ValueError, IndexError) as exc:
        _log.warning("ekran denetimi yapılamadı: %s", exc)
        return []


def _dead(page: Any) -> list[str]:
    from playwright.sync_api import Error

    dead: list[str] = []
    downloads: list[object] = []
    page.on("download", lambda item: downloads.append(item))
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
            before = len(downloads)
            button.click(timeout=1200)
            page.wait_for_timeout(250)
            if page.evaluate("() => { window.__o.disconnect(); return window.__n }") == 0 and len(downloads) == before:
                dead.append(label)
            page.evaluate("() => document.querySelectorAll('.modal').forEach(m => m.remove())")
        except Error:
            continue  # an earlier press redrew the screen
    return dead


def _forms(page: Any, errors: list[str]) -> list[str]:
    """Fill in and send the screen's forms the way a user would: a page that only opens has proven nothing about them."""
    from playwright.sync_api import Error

    found: list[str] = []
    for index in range(2):
        forms = page.locator("section:not([hidden]) form:visible")
        if index >= forms.count():
            break
        known = len(errors)
        try:
            result = forms.nth(index).evaluate(_FILL)
        except Error:
            continue  # an earlier submit redrew the screen
        if raised := errors[known:]:
            found.append(f"form gönderilince hata çıkıyor: {raised[0][:160]}")
            del errors[known:]
        elif result["saves"] and not result["changed"] and result["refused"]:
            found.append(f"form kaydetmiyor: örnek değerleri \"{result['refused'][:80]}\" diyerek reddetti; geçerli değerlerle kaydettiğinden emin ol")
        elif result["saves"] and not result["changed"]:
            found.append("form kaydetmiyor: alanlar doldurulup gönderildi, ne veri ne ekran değişti; gönderilen değerleri db'deki listeye ekle")
    return found


def screen(ws_dir: Path, index: int, wanted: dict[str, int] | None = None) -> list[str]:
    return _isolated(ws_dir, index, wanted)


_COUNT = """() => { const s = document.querySelector('section:not([hidden])'); return {
  tablo: s.querySelectorAll('table').length, satir: Math.max(0, ...[...s.querySelectorAll('tbody')].map(b => [...b.rows].filter(r => !(r.cells.length === 1 && r.cells[0].colSpan > 1)).length)),
  grafik: s.querySelectorAll('canvas, svg').length, form: s.querySelectorAll('form, input:not([type=search]), select').length,
  arama: s.querySelectorAll('input[type=search], input[placeholder*="Ara"]').length, dugme: s.querySelectorAll('button').length,
  kaydirici: s.querySelectorAll('input[type=range]').length, anahtar: s.querySelectorAll('input[type=checkbox]').length,
  ilerleme: s.querySelectorAll('.progress, progress').length, koltuk: s.querySelectorAll('.seat').length, takvim: s.querySelectorAll('.calendar').length, kart: s.querySelectorAll('.card, .stat, .tile').length } }"""
_NAMES = {"tablo": "tablo (ui.table)", "satir": "tablo satırı", "grafik": "grafik (ui.chart)", "form": "form alanı (ui.form)", "arama": "arama kutusu",
          "dugme": "düğme", "kaydirici": "kaydırıcı (ui.slider)", "anahtar": "aç/kapat anahtarı (ui.toggle)", "ilerleme": "ilerleme çubuğu (ui.progress)", "kart": "kart", "koltuk": "koltuk (ui.seats)", "takvim": "takvim (ui.calendar)"}


_LISTS = "() => Object.fromEntries(Object.entries(window.App.data).filter(([, v]) => Array.isArray(v) && typeof v[0] === 'object').map(([k, v]) => [k, v.length]))"
_MIN_RECORDS = 8


_FIRST = "() => Object.fromEntries(Object.entries(window.App.data).filter(([, v]) => Array.isArray(v) && v.length && typeof v[0] === 'object').map(([k, v]) => [k, v[0]]))"
_SCHEMA = """() => Object.entries(window.App.data).map(([key, v]) => {
  if (Array.isArray(v) && v.length && typeof v[0] === 'object') return `db.${key}: ${v.length} kayıt; alanlar: ${Object.keys(v[0]).join(', ')}; örnek: ${JSON.stringify(v[0]).slice(0, 200)}`;
  return `db.${key} = ${JSON.stringify(v).slice(0, 160)}`;
}).join(String.fromCharCode(10))"""


def schema(ws_dir: Path) -> str:
    """The data's real names and fields: given to the model so that it does not have to guess them."""
    return "\n".join(_isolated(ws_dir, -2))


_FILL = load_prompt("panel_fill.js.txt")
_LOOK = load_prompt("panel_look.js.txt")  # what only the drawn page can tell: code or HTML as text, empty parts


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


def look(ws_dir: Path, index: int) -> tuple[dict[str, int], str]:
    """(what is countable on the screen, what is visible on it): to tell whether a change really changed anything."""
    seen = _isolated(ws_dir, index, {"__look__": 1})
    try:
        return (dict(json.loads(seen[0])), str(seen[1])) if len(seen) == 2 else ({}, "")
    except ValueError:
        return {}, ""


def _visible(ws_dir: Path, index: int) -> list[str]:
    def act(page: Any, errors: list[str]) -> list[str]:
        page.locator("header nav button").nth(index).click()
        page.wait_for_timeout(600)
        section = page.locator("section:not([hidden])")
        errors.clear()
        return [json.dumps(page.evaluate(_COUNT)), section.inner_text() + str(section.evaluate("s => s.querySelectorAll('*').length"))]

    return _visit(ws_dir, act)


def _inspect(ws_dir: Path, index: int, wanted: dict[str, int] | None = None) -> list[str]:
    if wanted and wanted.get("__look__"):
        return _visible(ws_dir, index)
    if index == -3:
        return _visit(ws_dir, lambda page, _errors: [json.dumps(page.evaluate(_FIRST))])
    if index == -2:
        return _visit(ws_dir, lambda page, _errors: page.evaluate(_SCHEMA).split("\n"))
    if index < 0:
        return _visit(ws_dir, lambda page, _errors: short_lists(page.evaluate(_LISTS)))

    def act(page: Any, errors: list[str]) -> list[str]:
        page.locator("header nav button").nth(index).click()
        page.wait_for_timeout(600)
        text = page.locator("section:not([hidden])").inner_text()
        counts = page.evaluate(_COUNT)
        found = missing(counts, wanted or {})
        if (wanted or {}).get("satir") and counts.get("tablo") and not counts.get("satir"):
            found.insert(0, "tablo boş açılıyor: süzgeç ilk açılışta her şeyi eliyor; süzgeç boşken ya da 'Tümü' iken bütün kayıtları ver")
        if len(text.strip()) < _MIN_TEXT and not page.locator("section:not([hidden]) canvas").count():
            found.append("ekran neredeyse boş")
        found += page.evaluate(_LOOK)
        if "[object " in text or "undefined" in text or "NaN" in text:
            found.append("ekranda 'undefined', 'NaN' ya da '[object ...]' yazıyor: veri alan adları yanlış")
        if dead := _dead(page):
            found.append(f"basınca hiçbir şey yapmayan düğmeler: {', '.join(dead[:5])}")
        found += _forms(page, errors)
        return found

    others = tuple(f"{ERROR}ekran {n}:" for n in range(12) if n != index)  # the first screen is drawn on load: its error is its own
    return [p for p in _visit(ws_dir, act) if not p.startswith(others)]


if __name__ == "__main__":
    sys.stdout.write(json.dumps(_inspect(Path(sys.argv[1]), int(sys.argv[2]), json.loads(sys.argv[3])), ensure_ascii=False) + chr(10))
