"""A page the model wrote is opened and used in a real browser; what goes wrong is listed in words the model can act on.

This proves that it opens, draws, moves and answers input. It cannot prove that every rule of a game is right.
"""

from __future__ import annotations

import io
import re
import secrets
from pathlib import Path
from typing import Any

from PIL import Image, ImageChops

_START_RE = re.compile(r"başla|başlat|oyna|start|play|giriş|yeni oyun", re.IGNORECASE)
_KEYS = ("ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown", "Space", "Enter")
_GL = ("--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream")
_ON_TOP = "b => { const r = b.getBoundingClientRect(); const e = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2); return !!e && b.contains(e); }"
_VIEW = {"width": 900, "height": 700}
_SUMS = (("7", ("\u00d7", "x", "*"), "8", "56"), ("9", ("-", "\u2212"), "4", "5"))


def _picture(page: Any) -> Image.Image:
    return Image.open(io.BytesIO(page.screenshot())).convert("RGB")


def _changed(first: Image.Image, second: Image.Image) -> int:
    """How many pixels differ noticeably."""
    return sum(ImageChops.difference(first, second).convert("L").point(lambda v: 255 if v > 24 else 0).histogram()[255:])


def _blank(picture: Image.Image) -> bool:
    colours = picture.resize((90, 70)).getcolors(90 * 70) or []
    return bool(colours) and max(count for count, _ in colours) > 0.995 * 90 * 70


def _watch_syntax(page: Any, found: list[int]) -> None:
    channel = page.context.new_cdp_session(page)
    channel.on("Runtime.exceptionThrown", lambda event: found.append(int(event["exceptionDetails"].get("lineNumber", -1)) + 1)
               if "SyntaxError" in str(event["exceptionDetails"].get("exception", {}).get("className", "")) else None)
    channel.send("Runtime.enable")


def _located(error: Any, source: str, syntax: list[int]) -> str:
    """The error with the lines it came from; without them a model rarely finds its own mistake."""
    lines = source.split("\n")
    spots = [int(n) for n in re.findall(r"index\.html[^:\s]*:(\d+):\d+", str(getattr(error, "stack", "") or ""))][:3] or syntax[:1]
    quoted = "; ".join(f"satır {n}: {lines[n - 1].strip()[:90]}" for n in dict.fromkeys(spots) if 0 < n <= len(lines))
    return f"JavaScript hatası: {str(error)[:200]}" + (f" ({quoted})" if quoted else "")


def _press_start(page: Any) -> None:
    """The first start button a person could actually hit; one lying behind a menu is not it."""
    for button in page.locator("button:visible").all()[:20]:
        if _START_RE.search(button.inner_text() or "") and button.evaluate(_ON_TOP) and (spot := button.bounding_box()):
            page.mouse.click(spot["x"] + spot["width"] / 2, spot["y"] + spot["height"] / 2)  # a pulsing button never counts as "stable"
            return


def _use(page: Any, keep: Path | None = None) -> None:
    """Press what a visitor would press: the start button, the keys of a game, the middle of the drawing."""
    for key in _KEYS:  # people press keys before they press start; that must not break anything
        page.keyboard.press(key if key not in ("Space", "Enter") else "Shift")
    _press_start(page)
    _keep_picture(page, keep)  # before the keys can end the game
    for key in _KEYS:
        page.keyboard.press(key)
        page.wait_for_timeout(60)
    canvas = page.locator("canvas:visible")
    box = canvas.first.bounding_box() if canvas.count() else None
    if box:  # a plain mouse click: panels lying over the drawing are normal and not a fault
        page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)


def _calculator(page: Any) -> list[str]:
    def press(*labels: str) -> bool:
        for label in labels:
            button = page.get_by_role("button", name=label, exact=True)
            if button.count():
                button.first.click(timeout=2000)
                return True
        return False

    for left, operator, right, result in _SUMS:
        press("C", "AC", "Temizle")
        if not (press(left) and press(*operator) and press(right) and press("=")):
            return [f"hesap makinesinde {left} {operator[0]} {right} = düğmeleri bulunamadı (düğme yazıları rakam ve işlem işareti olmalı)"]
        page.wait_for_timeout(250)
        shown = " ".join([page.inner_text("body"), *[box.input_value() for box in page.locator("input:visible").all()]])
        if result not in shown:
            return [f"hesap makinesi yanlış: {left} {operator[0]} {right} sonucunda {result} görünmüyor"]
    return []


def _after_use(page: Any, moving: bool, keep: Path | None = None) -> list[str]:
    before = _picture(page)
    _use(page, keep)
    page.wait_for_timeout(700)
    first = _picture(page)
    found = [] if _changed(before, first) > 150 else ["başlat düğmesi, ok tuşları, boşluk ve tıklama ekranda hiçbir şeyi değiştirmiyor"]
    if moving:
        page.wait_for_timeout(900)
        if _changed(first, _picture(page)) < 60:
            found.append("hareket yok: 1 saniye arayla ekran aynı; animasyon döngüsü çalışmıyor ya da oyun hemen duruyor")
    if _blank(first):
        found.append("kullanımdan sonra ekran bomboş kalıyor")
    return found


def _keep_picture(page: Any, keep: Path | None) -> None:
    """What a person sees while using it; the model looks at this in its own review."""
    if keep:
        page.wait_for_timeout(1200)  # long enough for things that appear after the start
        page.screenshot(path=str(keep))


def _dead_buttons(page: Any, url: str) -> list[str]:
    """Visible buttons that change neither the page nor anything else when a person presses them."""
    dead: list[str] = []
    for index in range(min(page.locator("button:visible").count(), 10)):
        page.goto(url, timeout=20000)
        page.wait_for_timeout(300)
        button = page.locator("button:visible").nth(index)
        if not button.count() or not button.evaluate(_ON_TOP) or button.evaluate("b => b.type === 'submit' && !!b.form"):
            continue
        label, before = button.inner_text().strip()[:30], (page.content(), _picture(page))
        box = button.bounding_box()
        page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        page.wait_for_timeout(500)
        if page.content() == before[0] and _changed(before[1], _picture(page)) < 400:
            dead.append(label or f"{index + 1}. düğme")
    return [f"tıklanınca hiçbir şey yapmayan düğmeler: {', '.join(dead[:6])}"] if dead else []


_FILL = {"number": "3", "date": "2026-12-16", "time": "10:30", "email": "deneme@ornek.com", "tel": "05551234567", "password": "Sifre12345", "url": "https://ornek.com"}
_SKIP = ("checkbox", "radio", "submit", "button", "hidden", "file", "reset")


def _filled(form: Any) -> bool:
    """Every box of the form given a value a person would type; False when the form still cannot be sent (an empty list to pick from)."""
    for box in form.locator("input:visible, textarea:visible, select:visible").all():
        kind = (box.get_attribute("type") or box.evaluate("e => e.tagName")).lower()
        if kind == "select":
            if box.locator("option").count() > 1:
                box.select_option(index=1)
        elif kind not in _SKIP:
            box.fill(_FILL.get(kind, f"Deneme {secrets.token_hex(3)}"))
    return bool(form.evaluate("f => f.checkValidity()"))


def _sent(page: Any, form: Any) -> str:
    """"" when the filled form reaches the API and is accepted, else what happened."""
    calls: list[Any] = []
    page.on("response", lambda r: calls.append(r) if "/api/" in r.url and r.request.method in ("POST", "PUT", "PATCH") else None)
    before = page.url
    button = form.locator("button[type=submit]:visible, input[type=submit]:visible, button:not([type]):visible")
    button.first.click() if button.count() else form.evaluate("f => f.requestSubmit()")
    page.wait_for_timeout(1500)
    if calls:
        bad = next((r for r in calls if r.status >= 400), None)
        return f"form gönderildi ama API {bad.status} döndü: {bad.text()[:160]}" if bad else ""
    if page.url != before:
        return "form gönderilince sayfa yeniden yüklendi, veri API'ye gitmedi (submit dinleyicisi kaybolmuş: formu içeren öğeye innerHTML yazılmamalı, liste ayrı bir öğeye çizilmeli)"
    return "form gönderilince API'ye hiç istek gitmedi"


def _forms(page: Any, url: str) -> list[str]:
    """Each form that adds or changes a record is filled and sent like a person would."""
    found: list[str] = []
    for index in range(min(page.locator("form").count(), 3)):
        page.goto(url, timeout=20000)
        page.wait_for_timeout(800)
        form = page.locator("form").nth(index)
        if form.locator("input:visible, textarea:visible, select:visible").count() < 2 or not _filled(form):
            continue
        if said := _sent(page, form):
            found.append(said)
    return found


def _by_kind(page: Any, url: str, kind: str, keep: Path | None) -> list[str]:
    if kind == "calculator":
        return _calculator(page)
    if kind in ("game", "scene", "board"):
        return _after_use(page, kind != "board", keep)
    if kind == "app":
        return _forms(page, url) + _dead_buttons(page, url)
    if kind == "animation":
        first = _picture(page)
        page.wait_for_timeout(900)
        if _changed(first, _picture(page)) < 60:
            return ["animasyon yok: 1 saniye arayla ekran aynı"]
    return []


def problems(url: str, kind: str, keep: Path | None = None) -> list[str] | None:
    """What is wrong with the page; None when no browser could be used."""
    try:
        from playwright.sync_api import Error as PlaywrightError
        from playwright.sync_api import sync_playwright
    except ImportError:
        return None
    said: list[str] = []
    thrown: list[Any] = []
    source = ""
    syntax: list[int] = []
    try:
        with sync_playwright() as driver:
            browser = driver.chromium.launch(args=list(_GL))
            page = browser.new_page(viewport=_VIEW)
            page.on("pageerror", lambda error: thrown.append(error))
            page.on("dialog", lambda dialog: dialog.accept())
            _watch_syntax(page, syntax)
            page.on("console", lambda m: said.append(f"konsol hatası: {m.text[:200]}") if m.type == "error" and "favicon" not in m.text else None)
            page.on("requestfailed", lambda r: said.append(f"yüklenemeyen dosya: {r.url[-80:]}") if "ABORTED" not in (r.failure or "") else None)
            response = page.goto(url, timeout=20000)
            source = response.text() if response else ""
            page.wait_for_timeout(1000)
            if _blank(_picture(page)):
                said.append("sayfa açılınca ekran bomboş")
            if page.evaluate("document.documentElement.scrollWidth > innerWidth + 4"):
                said.append("sayfa yatayda taşıyor")
            said += _by_kind(page, url, kind, keep)
            _keep_picture(page, None if kind in ("game", "scene", "board") else keep)  # games were pictured right after start
            page.set_viewport_size({"width": 360, "height": 700})
            page.wait_for_timeout(400)
            if page.evaluate("document.documentElement.scrollWidth > innerWidth + 8"):
                said.append("360 piksel telefon genişliğinde sayfa yatayda taşıyor")
            browser.close()
    except PlaywrightError as exc:
        said.append(f"sayfa kullanılamadı (yanıt vermiyor ya da düğme tıklanamıyor): {str(exc).splitlines()[0][:160]}")
    once = {str(error): _located(error, source, syntax) for error in reversed(thrown)}
    return list(dict.fromkeys([*reversed(once.values()), *said]))[:8]
