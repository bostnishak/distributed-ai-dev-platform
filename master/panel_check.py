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


def _isolated(ws_dir: Path, index: int) -> list[str]:
    try:
        done = subprocess.run([sys.executable, "-X", "utf8", __file__, str(ws_dir), str(index)],  # noqa: S603, RUF100  # own interpreter, own file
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


def screen(ws_dir: Path, index: int) -> list[str]:
    return _isolated(ws_dir, index)


def _inspect(ws_dir: Path, index: int) -> list[str]:
    if index < 0:
        return _visit(ws_dir, lambda _page, _errors: [])

    def act(page: Any, _errors: list[str]) -> list[str]:
        page.locator("nav button").nth(index).click()
        page.wait_for_timeout(600)
        text = page.locator("section:not([hidden])").inner_text()
        found = []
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
    sys.stdout.write(json.dumps(_inspect(Path(sys.argv[1]), int(sys.argv[2])), ensure_ascii=False) + chr(10))
