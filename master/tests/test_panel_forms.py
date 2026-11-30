"""Forms of generated apps refuse what cannot be true, whatever the screen's own code checks."""

import json

import pytest

from prompt_loader import load_prompt

pytestmark = pytest.mark.integration

_PAGE = """<!doctype html><meta charset="utf-8"><body><header><nav><button type="button">Kayıt</button></nav><button type="button" id="reset">Sıfırla</button></header>
<main><section hidden></section></main><script src="js/ui.js"></script><script src="js/data.js"></script><script src="js/screen0.js"></script></body>"""
_SCREEN = """App.screen(0, (root, ui) => {
  ui.state.kayitlar = ui.state.kayitlar || [];
  root.append(ui.form([{name: 'ad', label: 'Ad'}, {name: 'telefon', label: 'Telefon'}, {name: 'fiyat', label: 'Fiyat', type: 'number'}, {name: 'tarih', label: 'Tarih', type: 'date'}],
    'Ekle', values => { ui.state.kayitlar.push(values); }));
  root.append(ui.h('p', {id: 'sayi'}, String(ui.state.kayitlar.length)));
});"""


@pytest.mark.parametrize(("field", "value", "said"), [
    ("fiyat", "-5", "eksi olamaz"), ("tarih", "1900-01-01", "1920 ile 2100"), ("telefon", "abc", "geçerli bir telefon"), ("ad", "<img src=x onerror=1>", "HTML etiketi"), ("ad", "   ", "boş olamaz"),
])
def test_an_impossible_value_is_not_saved(tmp_path, field, value, said):
    sync_api = pytest.importorskip("playwright.sync_api")
    (tmp_path / "js").mkdir()
    (tmp_path / "index.html").write_text(_PAGE, encoding="utf-8")
    (tmp_path / "js" / "ui.js").write_text(load_prompt("panel_ui.js.txt"), encoding="utf-8")
    (tmp_path / "js" / "data.js").write_text("App.data = " + json.dumps({}) + ";", encoding="utf-8")
    (tmp_path / "js" / "screen0.js").write_text(_SCREEN, encoding="utf-8")
    good = {"ad": "Ece", "telefon": "0532 000 00 00", "fiyat": "10", "tarih": "2026-01-15"}
    with sync_api.sync_playwright() as driver:
        browser = driver.chromium.launch()
        page = browser.new_page()
        page.goto((tmp_path / "index.html").resolve().as_uri())
        page.locator("nav button").first.click()
        for name, text in {**good, field: value}.items():
            page.locator(f"input[name={name}]").fill(text)
        page.get_by_role("button", name="Ekle").click()
        assert said in page.locator("main section:visible").inner_text() and page.inner_text("#sayi") == "0"
        for name, text in good.items():
            page.locator(f"input[name={name}]").fill(text)
        page.get_by_role("button", name="Ekle").click()
        page.wait_for_timeout(300)
        assert page.inner_text("#sayi") == "1"
        browser.close()
