"""Whether the pages work together: a record saved from one page's form shows on the app's pages, and deleting it there removes it.

Each form is filled with a value no app could make up, sent, and every page is opened to find that value; then the first
page showing it gets its delete button pressed for that row, and the value must be gone after a reload. Forms whose lists
to pick from are still empty (a lesson needs a teacher first) are tried again after the others.
"""

from __future__ import annotations

import json
import re
import secrets
import sys
from typing import Any

_FILL = {"number": "7", "date": "2026-12-16", "time": "10:30", "email": "akis@ornek.com", "tel": "05551234567", "password": "Sifre12345", "url": "https://ornek.com"}
_SKIP = ("checkbox", "radio", "submit", "button", "hidden", "file", "reset")
_WAIT_MS = 1500
_EMPTY = re.compile(r"\b(undefined|NaN|null)\b|\[object Object\]")
_ROW = "tr:has-text('{0}'), li:has-text('{0}'), .card:has-text('{0}'), div.item:has-text('{0}'), :is(div, article, section):has(button):has-text('{0}')"  # .last: the innermost


def _fill(form: Any, token: str) -> bool:
    """The form's boxes filled, the text ones with the token; False when it still cannot be sent."""
    texts = 0
    for box in form.locator("input:visible, textarea:visible, select:visible").all():
        kind = (box.get_attribute("type") or box.evaluate("e => e.tagName")).lower()
        if kind == "select":
            if box.locator("option").count() > 1:
                box.select_option(index=box.locator("option").count() - 1)
        elif kind in ("text", "textarea", "search"):
            box.fill(f"{token}{texts or ''}")
            texts += 1
        elif kind not in _SKIP:
            box.fill(_FILL.get(kind, f"{token}x"))
    return texts > 0 and bool(form.evaluate("f => f.checkValidity()"))


def _send(page: Any, address: str, token: str) -> str | None:
    """None: nothing to send yet; '' when the API took it; else what went wrong."""
    page.goto(address, timeout=20000)
    page.wait_for_timeout(_WAIT_MS)
    forms = [f for f in page.locator("form").all() if f.locator("input:visible, textarea:visible, select:visible").count() >= 2]
    if not forms or not _fill(forms[0], token):
        return None
    calls: list[Any] = []
    opened: list[Any] = []
    noted = lambda r: calls.append(r) if r.request.resource_type in ("fetch", "xhr") and r.request.method in ("POST", "PUT", "PATCH") else opened.append(r) if r.request.resource_type == "document" else None  # noqa: E731
    page.on("response", noted)
    button = forms[0].locator("button[type=submit]:visible, input[type=submit]:visible, button:not([type]):visible")
    button.first.click() if button.count() else forms[0].evaluate("f => f.requestSubmit()")
    page.wait_for_timeout(_WAIT_MS)
    page.remove_listener("response", noted)
    bad = next((r for r in calls if r.status >= 400), None)
    if calls and not bad and (lost := next((r for r in opened if r.status >= 400), None)):
        return f"kayıttan sonra gidilen sayfa yok ({lost.status}: {lost.url.rsplit('/', 1)[-1]})"
    return "" if calls and not bad else (f"API {bad.status}" if bad else "API'ye istek gitmedi")


def _shown_on(page: Any, url: str, pages: list[str], token: str) -> tuple[list[str], list[str]]:
    """The pages showing the token, and 'page: row' lines where the record's row shows empty fields (undefined, null)."""
    seen, empty = [], []
    for name in pages:
        page.goto(f"{url}/ui/{name}", timeout=20000)
        page.wait_for_timeout(_WAIT_MS)
        if token in page.inner_text("body"):
            seen.append(name)
            row = page.locator(_ROW.format(token)).last
            text = " ".join(row.inner_text().split())[:160] if row.count() else ""
            if _EMPTY.search(text):
                empty.append(f"{name}: kaydın satırı '{text}'")
    return seen, empty


_NOT_ACTIONS = re.compile(r"(?i)sil|kaldır|iptal|düzenle|güncelle|kapat|vazgeç|delete|edit|remove|cancel")


def _acted(page: Any, url: str, name: str, token: str) -> list[str]:
    """Each other button on the record's row (Özetle, Onayla...) pressed once: the API calls it makes must succeed."""
    page.goto(f"{url}/ui/{name}", timeout=20000)
    page.wait_for_timeout(_WAIT_MS)
    row = page.locator(_ROW.format(token)).last
    if not row.count():
        return []
    labels = [label for label in (" ".join(b.inner_text().split()) for b in row.locator("button:visible").all()) if label and not _NOT_ACTIONS.search(label)]
    out = []
    for label in labels[:3]:
        calls: list[Any] = []
        shown: list[str] = []
        noted = lambda r, calls=calls: calls.append(r) if r.request.resource_type in ("fetch", "xhr") and r.request.method != "OPTIONS" else None  # noqa: E731
        told = lambda dialog, shown=shown: shown.append(dialog.message)  # noqa: E731
        page.on("response", noted)
        page.on("dialog", told)
        before = page.inner_text("body")
        row.locator("button:visible", has_text=label).first.click()
        asked: list[Any] = []
        sent = lambda r, asked=asked: asked.append(r) if r.resource_type in ("fetch", "xhr") else None  # noqa: E731
        page.on("request", sent)
        for _wait in range(80):  # a model behind the button may take a while
            page.wait_for_timeout(1500)
            if calls:
                break
        page.remove_listener("request", sent)
        page.wait_for_timeout(_WAIT_MS)  # the answer is drawn after it arrives
        page.remove_listener("response", noted)
        page.remove_listener("dialog", told)
        if bad := next((r for r in calls if r.status >= 400), None):
            out.append(f"{name}: kayıttaki '{label}' düğmesi API'den {bad.status} aldı ({bad.request.method} {bad.url.split('/', 3)[-1]})")
        elif asked and not calls:
            out.append(f"{name}: kayıttaki '{label}' düğmesinin isteği 2 dakikada yanıt almadı")
        elif calls and not shown and page.inner_text("body") == before and "/ui/" in page.url:
            out.append(f"{name}: kayıttaki '{label}' düğmesi API'yi çağırıyor ama dönen sonuç sayfada hiç gösterilmiyor; yanıtı kaydın yanında ya da bir kutuda göster")
        page.goto(f"{url}/ui/{name}", timeout=20000)
        page.wait_for_timeout(_WAIT_MS)
        row = page.locator(_ROW.format(token)).last
        if not row.count():
            break
    return out


def _deleted(page: Any, url: str, name: str, token: str) -> str:
    """'' when the row's delete button removes the record (gone after a reload), 'yok' when this page has no such button."""
    page.goto(f"{url}/ui/{name}", timeout=20000)
    page.wait_for_timeout(_WAIT_MS)
    row = page.locator(_ROW.format(token)).last
    button = row.locator("button:has-text('Sil'), button:has-text('sil'), button:has-text('İptal'), button:has-text('Kaldır')")
    if not row.count() or not button.count():
        return "yok"
    errors: list[str] = []
    caught = lambda error: errors.append(str(error))  # noqa: E731
    page.on("pageerror", caught)
    button.first.click()
    page.wait_for_timeout(_WAIT_MS)
    page.remove_listener("pageerror", caught)
    page.reload()
    page.wait_for_timeout(_WAIT_MS)
    why = f" (tıklayınca JavaScript hatası: {str(errors[0])[:160]})" if errors else ""
    return f"{name}: Sil düğmesine basıldı ama kayıt ('{token}') sayfa yenilenince hâlâ duruyor{why}" if token in page.inner_text("body") else ""


def problems(url: str, pages: list[str]) -> list[str]:
    """'page.html: what is wrong' lines."""
    from playwright.sync_api import Error as PlaywrightError
    from playwright.sync_api import sync_playwright

    found: list[str] = []
    with sync_playwright() as driver:
        browser = driver.chromium.launch()
        page = browser.new_page(viewport={"width": 1200, "height": 900})
        page.on("dialog", lambda dialog: dialog.accept())
        waiting = list(pages)
        for _pass in range(2):  # forms that need records of another page first get a second turn
            later = []
            for name in waiting:
                token = f"Akis{secrets.token_hex(3)}"
                try:
                    sent = _send(page, f"{url}/ui/{name}", token)
                    if sent is None:
                        later.append(name)
                        continue
                    if sent.startswith("kayıttan sonra"):  # saved, but it sends the user to a page that is not there
                        found.append(f"{name}: {sent}")
                    elif sent:
                        found.append(f"{name}: form gönderildi ama kaydedilmedi ({sent})")
                        continue
                    seen, empty = _shown_on(page, url, pages, token)
                    if empty:
                        found.append(f"{name}: formdan kaydedilen kayıtta bazı alanlar boş geliyor (undefined/null); formun gönderdiği alan adları arka ucun beklediği ve listenin okuduğu adlarla aynı olmalı. {empty[0]}")
                    if not seen:
                        found.append(f"{name}: formdan kaydedilen veri ('{token}') hiçbir sayfada görünmüyor; liste sayfası kayıtları API'den çekip göstermiyor ya da başka alanı gösteriyor")
                    else:
                        found += _acted(page, url, seen[0], token)
                        said = next((s for s in (_deleted(page, url, name_seen, token) for name_seen in seen) if s != "yok"), "")
                        if said:
                            found.append(said)
                except PlaywrightError as exc:
                    found.append(f"{name}: sayfa kullanılamadı: {str(exc).splitlines()[0][:120]}")
            waiting = later
        browser.close()
    return found


if __name__ == "__main__":
    sys.stdout.write("\n" + json.dumps(problems(sys.argv[1], sys.argv[2:]), ensure_ascii=False) + "\n")
